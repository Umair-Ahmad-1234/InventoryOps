// Set VITE_API_URL in frontend/.env for local development. In the Docker/Nginx setup, same-origin /api is proxied to the backend.
export const API_BASE_URL = import.meta.env.VITE_API_URL || (window.location.hostname === 'localhost' && window.location.port === '5173' ? 'http://localhost:8000/api' : '/api');
