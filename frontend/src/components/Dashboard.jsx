import React, { useState, useEffect } from 'react';
import { useAuth } from '../App';

const Dashboard = () => {
  const { user, logout } = useAuth();
  const [userPermissions, setUserPermissions] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const fetchUserProfile = async () => {
      try {
        const response = await fetch('http://localhost:8000/api/profile/', {
          credentials: 'include',
        });
        
        if (response.ok) {
          const data = await response.json();
          setUserPermissions(data.permissions || []);
        }
      } catch (error) {
        console.error('Error obteniendo perfil:', error);
      } finally {
        setLoading(false);
      }
    };

    fetchUserProfile();
  }, []);

  const handleLogout = () => {
    logout();
  };

  if (loading) {
    return <div>Cargando perfil...</div>;
  }

  return (
    <div className="dashboard">
      <header className="dashboard-header">
        <h1>Panel de Control</h1>
        <div className="user-info">
          <span>Bienvenido, <strong>{user.username}</strong></span>
          <button onClick={handleLogout} className="logout-button">
            Cerrar Sesión
          </button>
        </div>
      </header>

      <div className="dashboard-content">
        <div className="user-card">
          <h2>Información del Usuario</h2>
          <div className="user-details">
            <p><strong>Usuario:</strong> {user.username}</p>
            <p><strong>Email:</strong> {user.email || 'No especificado'}</p>
            <p><strong>Staff:</strong> {user.is_staff ? 'Sí' : 'No'}</p>
            <p><strong>Superusuario:</strong> {user.is_superuser ? 'Sí' : 'No'}</p>
          </div>
        </div>

        <div className="permissions-card">
          <h2>Permisos del Usuario</h2>
          <div className="permissions-list">
            {userPermissions.length > 0 ? (
              <ul>
                {userPermissions.map((permission, index) => (
                  <li key={index}>{permission}</li>
                ))}
              </ul>
            ) : (
              <p>No se encontraron permisos específicos</p>
            )}
          </div>
        </div>

        <div className="actions-card">
          <h2>Acciones Disponibles</h2>
          <div className="action-buttons">
            {user.is_staff && (
              <a 
                href="http://localhost:8000/admin/" 
                target="_blank" 
                rel="noopener noreferrer"
                className="admin-button"
              >
                Ir al Admin de Django
              </a>
            )}
            
            {userPermissions.includes('auth.add_user') && (
              <button className="action-button">
                Crear Usuario
              </button>
            )}
            
            {userPermissions.includes('auth.change_user') && (
              <button className="action-button">
                Gestionar Usuarios
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};

export default Dashboard;