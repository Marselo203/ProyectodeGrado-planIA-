//frontend/src/App.jsx
import { useEffect, useState } from "react";
import { Routes, Route, useLocation, useNavigate } from "react-router-dom";
import { getCsrf, login, currentUser, logout, register, requestPasswordReset, confirmPasswordReset } from "./api/auth";
import LoginForm from "./components/LoginForm";
import RegisterForm from "./components/RegisterForm";
import ForgotPasswordForm from "./components/ForgotPasswordForm";
import ResetPasswordForm from "./components/ResetPasswordForm";
import NotFound from "./components/NotFound";
import ProjectLauncher from "./pages/ProjectLauncher";
import Workspace from "./pages/Workspace";
import EditorPage from "./pages/EditorPage";
import logo from "./assets/logo.png";

export default function App() {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [success, setSuccess] = useState(null);
  const [isRegistering, setIsRegistering] = useState(false);
  const [isForgot, setIsForgot] = useState(false);
  
  const location = useLocation();
  const navigate = useNavigate();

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
    setError(null); setSuccess(null); setLoading(true);
    try { await getCsrf(); const me = await login(username, password); setUser(me); }
    catch (e) { setError(e.message || "Error al iniciar sesión"); }
    finally { setLoading(false); }
  }

  async function handleLogout() {
    setError(null); setSuccess(null); setLoading(true);
    try {
      await logout();
      navigate("/");  // navegar antes de limpiar el usuario para evitar el flash de 404
      setUser(null);
    }
    catch (e) { setError(e.message || "No se pudo cerrar sesión"); }
    finally { setLoading(false); }
  }

  async function handleRegister(userData) {
    setError(null); setSuccess(null); setLoading(true);
    try { await getCsrf(); const me = await register(userData); setUser(me); }
    catch (e) { setError(e.message || "Error al registrarse"); }
    finally { setLoading(false); }
  }

  async function handleForgotPassword(email) {
    setError(null); setSuccess(null); setLoading(true);
    try { 
      await getCsrf(); 
      await requestPasswordReset(email); 
      setSuccess("Si el correo está registrado, recibirás un enlace de recuperación. (Revisa la terminal backend en modo dev)"); 
    }
    catch (e) { setError(e.message || "Error al solicitar recuperación"); }
    finally { setLoading(false); }
  }

  async function handleResetPassword({ uid, token, new_password }) {
    setError(null); setSuccess(null); setLoading(true);
    try { 
      await getCsrf(); 
      await confirmPasswordReset(uid, token, new_password); 
      setSuccess("Contraseña restablecida exitosamente. Ya puedes iniciar sesión con tu nueva contraseña."); 
    }
    catch (e) { setError(e.message || "Error al restablecer contraseña o el enlace expiró"); }
    finally { setLoading(false); }
  }

  // Handle unauthenticated routes first
  if (!user) {
    if (location.pathname.startsWith('/reset-password')) {
      return <ResetPasswordForm
        onSubmit={handleResetPassword}
        loading={loading}
        logo={logo}
        errorMessage={error}
        successMessage={success}
      />;
    }

    // URL desconocida estando sin sesión → página 404
    if (location.pathname !== '/') {
      return <NotFound logo={logo} />;
    }

    if (isForgot) {
      return <ForgotPasswordForm 
        onSubmit={handleForgotPassword} 
        onBackToLogin={() => {setIsForgot(false); setError(null); setSuccess(null);}} 
        loading={loading} 
        logo={logo} 
        errorMessage={error} 
        successMessage={success} 
      />;
    }

    if (isRegistering) {
      return <RegisterForm 
        onSubmit={handleRegister} 
        onLoginClick={() => {setIsRegistering(false); setError(null); setSuccess(null);}} 
        loading={loading} 
        logo={logo} 
        errorMessage={error} 
      />;
    }

    return <LoginForm 
      onSubmit={handleLogin} 
      onRegisterClick={() => {setIsRegistering(true); setError(null); setSuccess(null);}} 
      onForgotPasswordClick={() => {setIsForgot(true); setError(null); setSuccess(null);}}
      loading={loading} 
      logo={logo} 
      errorMessage={error} 
      successMessage={success}
    />;
  }

  return (
    <Routes>
      <Route path="/" element={<ProjectLauncher user={user} onLogout={handleLogout} logo={logo} />} />
      <Route path="/workspace" element={<Workspace user={user} onLogout={handleLogout} logo={logo} />} />
      <Route path="/projects/:projectId/editor" element={<EditorPage user={user} onLogout={handleLogout} logo={logo} />} />
      <Route path="/editor" element={<EditorPage user={user} onLogout={handleLogout} logo={logo} />} />
      <Route path="*" element={<NotFound logo={logo} />} />
    </Routes>
  );
}
