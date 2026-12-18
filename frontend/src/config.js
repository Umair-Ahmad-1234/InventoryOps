// Set VITE_API_URL in frontend/.env to override the API origin. By default, same-origin /api is proxied by Nginx (Docker) or Vite dev server.
export const API_BASE_URL = import.meta.env.VITE_API_URL || '/api';
