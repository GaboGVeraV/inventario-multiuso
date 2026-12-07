/* Configuración de despliegue.
 *
 * - Si el frontend y el backend se sirven juntos (Render, VPS, local),
 *   dejar apiBase vacío: la app usa /api/ine/ipc del mismo origen.
 * - Si el frontend está en GitHub Pages y el backend en otro dominio,
 *   poner aquí la URL del backend, por ejemplo:
 *     apiBase: 'https://inventario-multiuso.onrender.com'
 *   El backend permite CORS para este uso.
 */
window.MU_CONFIG = {
  apiBase: ''
};
