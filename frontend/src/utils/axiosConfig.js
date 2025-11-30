// frontend/src/utils/axiosConfig.js
import axios from 'axios';

const api = axios.create({
  baseURL: 'http://localhost:8000/api/', // Ajusta la URL base de tu API de Django
});

// Interceptor para añadir el token de acceso a cada petición
api.interceptors.request.use(
  (config) => {
    const accessToken = localStorage.getItem('accessToken');
    if (accessToken) {
      config.headers.Authorization = `Bearer ${accessToken}`;
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  }
);

// Interceptor para manejar tokens expirados y refrescarlos
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    // Si la respuesta es 401 Unauthorized y no es una petición de refresco de token
    if (error.response.status === 401 && !originalRequest._retry) {
      originalRequest._retry = true; // Marcar la petición para evitar bucles infinitos

      const refreshToken = localStorage.getItem('refreshToken');
      if (refreshToken) {
        try {
          const response = await axios.post('http://localhost:8000/api/token/refresh/', { // Ajusta la URL
            refresh: refreshToken,
          });
          const { access, refresh } = response.data;
          localStorage.setItem('accessToken', access);
          localStorage.setItem('refreshToken', refresh);

          // Actualizar el token en la petición original y reintentarla
          api.defaults.headers.common['Authorization'] = `Bearer ${access}`;
          originalRequest.headers['Authorization'] = `Bearer ${access}`;
          return api(originalRequest);
        } catch (refreshError) {
          console.error('No se pudo refrescar el token:', refreshError);
          // Si el refresco falla, redirigir al login
          localStorage.clear();
          window.location.href = '/login'; // O usar navigate si estás en un componente de React
          return Promise.reject(refreshError);
        }
      } else {
        // No hay refresh token, redirigir al login
        localStorage.clear();
        window.location.href = '/login';
      }
    }
    return Promise.reject(error);
  }
);

export default api;