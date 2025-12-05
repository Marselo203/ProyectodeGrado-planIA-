//frontend/src/App.jsx
import { useEffect, useState } from "react";
import { Routes, Route, Navigate } from "react-router-dom";
import { getCsrf, login, currentUser, logout, register } from "./api/auth";
import LoginForm from "./components/LoginForm";
import RegisterForm from "./components/RegisterForm";
import Workspace from "./pages/Workspace";
import EditorPage from "./pages/EditorPage";   // <-- NUEVO
import logo from "./assets/logo.png";

export default function App() {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [isRegistering, setIsRegistering] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        await getCsrf();
        const me = await currentUser();
        setUser(me);
      } catch { }
    })();
  }, []);

  async function handleLogin({ username, password }) {
    setError(null); setLoading(true);
    try { await getCsrf(); const me = await login(username, password); setUser(me); }
    catch (e) { setError(e.message || "Error al iniciar sesión"); }
    finally { setLoading(false); }
  }

  async function handleLogout() {
    setError(null); setLoading(true);
    try { await logout(); setUser(null); }
    catch (e) { setError(e.message || "No se pudo cerrar sesión"); }
    finally { setLoading(false); }
  }

  async function handleRegister(userData) {
    setError(null); setLoading(true);
    try { await getCsrf(); const me = await register(userData); setUser(me); }
    catch (e) { setError(e.message || "Error al registrarse"); }
    finally { setLoading(false); }
  }

  if (!user) {
    if (isRegistering) {
      return <RegisterForm onSubmit={handleRegister} onLoginClick={() => setIsRegistering(false)} loading={loading} logo={logo} errorMessage={error} />;
    }
    return <LoginForm onSubmit={handleLogin} onRegisterClick={() => setIsRegistering(true)} loading={loading} logo={logo} errorMessage={error} />;
  }

  return (
    <Routes>
      <Route path="/" element={<Workspace user={user} onLogout={handleLogout} logo={logo} />} />
      <Route path="/projects/:projectId/editor" element={<EditorPage />} />
      {/* opcional: acceso genérico */}
      <Route path="/editor" element={<EditorPage />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
