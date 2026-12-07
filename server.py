#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Servidor web de Inventario Multiuso (frontend + API del INE).

Sirve la aplicación estática desde la raíz del proyecto y expone:

  GET /api/health                        → estado del servicio
  GET /api/ine/ipc                       → últimos datos del INE (caché de 1 h)
  GET /api/ine/ipc?refresh=1             → actualiza (caché de 24 h del scraper)
  GET /api/ine/ipc?refresh=1&forzar=1    → fuerza la descarga de los xlsx

En producción (Render) el puerto se toma de la variable PORT.
Solo usa la librería estándar de Python.
"""
import json
import os
import sys
import threading
import time
import urllib.parse
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
ARCHIVO_JSON = os.path.join(BASE, 'datos', 'ine_ipc.json')
TTL_API = 3600          # caché normal: 1 hora
MIN_REFRESH = 60        # mínimo entre refrescos forzados (protege al INE)
PUERTO = int(os.environ.get('PORT', '8000'))
HOST = os.environ.get('HOST', '0.0.0.0')
ALLOW_ORIGIN = os.environ.get('ALLOW_ORIGIN', '*')

_lock = threading.Lock()
_memo = {'datos': None, 'ts': 0.0, 'ultimo_intento': 0.0}


def _leer_json_local():
    if not os.path.exists(ARCHIVO_JSON):
        return None
    try:
        with open(ARCHIVO_JSON, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return None


def datos_ine(refrescar=False, forzar=False):
    """Devuelve los datos del INE. Nunca lanza una excepción hacia el cliente."""
    with _lock:
        ahora = time.time()

        # Caché en memoria para no leer el disco en cada visita.
        if not refrescar and _memo['datos'] and (ahora - _memo['ts'] < TTL_API):
            return _memo['datos']

        local = _leer_json_local()

        # Sin refresco explícito, se sirve el JSON incluido en el despliegue.
        if not refrescar and local is not None:
            _memo.update({'datos': local, 'ts': ahora})
            return local

        # Evita que varios clics seguidos golpeen al INE.
        if refrescar and _memo['datos'] and (ahora - _memo['ultimo_intento'] < MIN_REFRESH):
            aviso = dict(_memo['datos'])
            aviso['aviso'] = ('Refresco omitido: esperá al menos %d segundos entre '
                              'actualizaciones.' % MIN_REFRESH)
            return aviso

        _memo['ultimo_intento'] = ahora
        try:
            import scraper
            # Por defecto respeta la caché de 24 h del scraper; ?forzar=1
            # obliga a descargar los xlsx de nuevo.
            datos = scraper.construir_datos(forzar=forzar)
            if not datos.get('productos'):
                raise RuntimeError('respuesta incompleta del INE')
            scraper.guardar(datos)
            _memo.update({'datos': datos, 'ts': ahora})
            return datos
        except Exception as e:
            # Si el INE falla, se muestra lo último guardado (nunca se rompe la app).
            if local is not None:
                local = dict(local)
                local['aviso'] = ('No se pudo actualizar en vivo (%s); se muestran '
                                  'los últimos datos guardados.' % e)
                _memo.update({'datos': local, 'ts': ahora})
                return local
            return {'error': 'No hay datos del INE disponibles (%s).' % e,
                    'ejecutar': 'python3 scraper.py'}


class Manejador(SimpleHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=BASE, **kwargs)

    def end_headers(self):
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'SAMEORIGIN')
        self.send_header('Referrer-Policy', 'no-referrer')
        super().end_headers()

    def list_directory(self, path):
        # No exponer listados de carpetas.
        self.send_error(404)
        return None

    def _cors(self):
        self.send_header('Access-Control-Allow-Origin', ALLOW_ORIGIN)
        self.send_header('Access-Control-Allow-Methods', 'GET, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def _json(self, datos, estado=200):
        cuerpo = json.dumps(datos, ensure_ascii=False).encode('utf-8')
        self.send_response(estado)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(cuerpo)))
        self.send_header('Cache-Control', 'no-store')
        self._cors()
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_OPTIONS(self):
        if self.path.startswith('/api/'):
            self.send_response(204)
            self._cors()
            self.send_header('Content-Length', '0')
            self.end_headers()
        else:
            self.send_error(405)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        # No servir archivos ocultos (.git, .env, etc.) ni la caché del scraper.
        if any(p.startswith('.') for p in parsed.path.split('/') if p) \
                or parsed.path.startswith('/datos/_cache/'):
            self.send_error(404)
            return
        if parsed.path == '/api/ine/ipc':
            q = urllib.parse.parse_qs(parsed.query)
            refrescar = q.get('refresh', ['0'])[0] in ('1', 'true', 'si', 'sí')
            forzar = q.get('forzar', ['0'])[0] in ('1', 'true', 'si', 'sí')
            self._json(datos_ine(refrescar=refrescar, forzar=forzar))
            return
        if parsed.path == '/api/health':
            local = _leer_json_local() or {}
            self._json({
                'ok': True,
                'servicio': 'inventario-multiuso',
                'ultimo_periodo': local.get('ultimo_periodo'),
                'fecha_descarga': local.get('fecha_descarga'),
                'cache_segundos': TTL_API,
            })
            return
        super().do_GET()

    def log_message(self, fmt, *args):
        try:
            mensaje = fmt % args
        except Exception:
            mensaje = str(fmt)
        if '/api/' in mensaje or 'code 5' in mensaje:
            print('[%s] %s' % (datetime.now().strftime('%H:%M:%S'), mensaje))


def main():
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass

    servidor = None
    puerto = PUERTO
    for intento in range(12):
        try:
            servidor = ThreadingHTTPServer((HOST, puerto), Manejador)
            break
        except OSError:
            if os.environ.get('PORT'):
                print('❌ No se pudo abrir el puerto %d.' % puerto, file=sys.stderr)
                return 1
            puerto += 1
    if servidor is None:
        print('❌ No hay puertos libres.', file=sys.stderr)
        return 1

    print('🛒 Inventario Multiuso')
    print('   Escuchando en http://%s:%d' % ('localhost' if HOST == '0.0.0.0' else HOST, puerto))
    print('   API INE:  /api/ine/ipc  ·  refresco:  /api/ine/ipc?refresh=1')
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print('\n👋 Servidor detenido.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
