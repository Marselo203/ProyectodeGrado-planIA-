// src/api/config.js
const FALLBACK_DEV = "http://localhost:8000"; // <- puerto del backend en tu máquina

// Normaliza y prioriza VITE_API_URL si la defines en .env
export const API_URL = (import.meta.env.VITE_API_URL || FALLBACK_DEV).replace(/\/+$/, "");

// (Opcional) si además usas estos endpoints:
export const LOGIN_URL = `${API_URL}/api/usuarios/login/`;
export const PERFIL_URL = `${API_URL}/api/usuarios/perfil/`;
