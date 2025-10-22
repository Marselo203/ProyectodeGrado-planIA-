import React, { useState, useEffect, createContext, useContext } from 'react';
import Login from './components/Login';
import Dashboard from './components/Dashboard';
import './App.css';

// Contexto de autenticación
export const AuthContext = createContext();

export const useAuth = () => {
  return useContext(AuthContext);
};

function App() {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [csrfToken, setCsrfToken] = useState('');

  // Obtener token CSRF al cargar la aplicación
  useEffect(() => {
    const fetchCsrfToken = async () => {
      try {
        const response = await fetch('http://localhost:8000/api/csrf-token/', {
          credentials: 'include',
        });
        const data = await response.json();
        setCsrfToken(data.csrfToken);
      } catch (error) {
        console.error('Error obteniendo CSRF token:', error);
      }
    };

    fetchCsrfToken();
  }, []);

  // Verificar autenticación al cargar
  useEffect(() => {
    const checkAuthentication = async () => {
      try {
        const response = await fetch('http://localhost:8000/api/check-auth/', {
          credentials: 'include',
          headers: {
            'X-CSRFToken': csrfToken,
          },
        });
        
        if (response.ok) {
          const data = await response.json();
          if (data.isAuthenticated) {
            setUser(data.user);
          }
        }
      } catch (error) {
        console.error('Error verificando autenticación:', error);
      } finally {
        setLoading(false);
      }
    };

    if (csrfToken) {
      checkAuthentication();
    }
  }, [csrfToken]);

  const login = async (username, password) => {
    try {
      const response = await fetch('http://localhost:8000/api/login/', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrfToken,
        },
        credentials: 'include',
        body: JSON.stringify({ username, password }),
      });

      const data = await response.json();

      if (data.success) {
        setUser(data.user);
        return { success: true };
      } else {
        return { success: false, error: data.error };
      }
    } catch (error) {
      return { success: false, error: 'Error de conexión' };
    }
  };

  const logout = async () => {
    try {
      await fetch('http://localhost:8000/api/logout/', {
        method: 'POST',
        headers: {
          'X-CSRFToken': csrfToken,
        },
        credentials: 'include',
      });
    } catch (error) {
      console.error('Error durante logout:', error);
    } finally {
      setUser(null);
    }
  };

  const authValue = {
    user,
    login,
    logout,
    csrfToken,
  };

  if (loading) {
    return (
      <div className="loading">
        <div>Cargando...</div>
      </div>
    );
  }

  return (
    <AuthContext.Provider value={authValue}>
      <div className="app">
        {user ? <Dashboard /> : <Login />}
      </div>
    </AuthContext.Provider>
  );
}

export default App;