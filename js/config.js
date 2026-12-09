/* Configuración de despliegue.
 *
 * - Render o local: el frontend y el backend comparten origen. apiBase queda
 *   vacío y la app usa /api/ine/ipc del mismo dominio.
 * - GitHub Pages: el frontend es estático y la API vive en Render. Se detecta
 *   el dominio .github.io y se usa BACKEND_RENDER; el backend permite CORS.
 * - Si cambiás la URL del servicio de Render, actualizá BACKEND_RENDER.
 */
(function () {
  var BACKEND_RENDER = 'https://inventario-multiuso.onrender.com';
  var esGitHubPages = /\.github\.io$/i.test(window.location.hostname);
  window.MU_CONFIG = {
    apiBase: esGitHubPages ? BACKEND_RENDER : ''
  };
})();
