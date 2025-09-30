// src/App.js
import React, { useState, useEffect } from 'react';
import { BrowserRouter as Router, Routes, Route, Link, Navigate } from 'react-router-dom';
import Login from './components/Login';
import Dashboard from './components/Dashboard'; // Un componente de ejemplo
import api from './utils/axiosConfig'; // Importa la instancia configurada de axios

// Componente para rutas protegidas
const PrivateRoute = ({ children }) => {
  const isAuthenticated = localStorage.getItem('accessToken');
  return isAuthenticated ? children : <Navigate to="/login" />;
};

const App = () => {
  const [user, setUser] = useState(null);

  const fetchUser = async () => {
    const accessToken = localStorage.getItem('accessToken');
    if (accessToken) {
      try {
        const response = await api.get('me/'); // Endpoint de Django para obtener el usuario actual
        setUser(response.data);
      } catch (error) {
        console.error('Error al obtener el usuario:', error);
        localStorage.clear(); // Limpiar tokens si hay un error
        setUser(null);
      }
    }
  };

  useEffect(() => {
    fetchUser();
  }, []);

  const handleLogout = () => {
    localStorage.clear();
    setUser(null);
    window.location.href = '/login'; // Redirigir al login
  };

  return (
    <Router>
      <nav>
        <Link to="/">Home</Link> | <Link to="/dashboard">Dashboard</Link> |
        {user ? (
          <>
            <span>Bienvenido, {user.username}</span>
            <button onClick={handleLogout}>Cerrar Sesión</button>
          </>
        ) : (
          <Link to="/login">Login</Link>
        )}
      </nav>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route
          path="/dashboard"
          element={
            <PrivateRoute>
              <Dashboard />
            </PrivateRoute>
          }
        />
        <Route path="/" element={<h1>Página de Inicio (Pública)</h1>} />
      </Routes>
    </Router>
  );
};

export default App;