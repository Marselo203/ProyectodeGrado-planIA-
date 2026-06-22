// frontend/src/components/AppHeader.jsx
// Header consistente para toda la interfaz. Incluye la marca/logo, un espacio
// para botones contextuales (que cambian según la ventana) y el menú de
// usuario con la pestaña de configuración (perfil y contraseña).
import { useState } from "react";
import ProfileModal from "./ProfileModal";
import { changePassword } from "../api/auth";
import "./app-header.css";

export default function AppHeader({
  user,
  onLogout,
  logo,
  title = "PlanIA Studio",
  subtitle,
  actions = null,
}) {
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [showProfileModal, setShowProfileModal] = useState(false);

  return (
    <>
      <header className="ws-header">
        <div className="ws-header-left">
          {logo && (
            <span className="ws-logo-badge">
              <img src={logo} alt="PlanIA" className="ws-logo" />
            </span>
          )}
          <div className="ws-header-title">
            <h1>{title}</h1>
            {subtitle && <p>{subtitle}</p>}
          </div>
        </div>

        <div className="ws-header-right">
          {actions}

          <div className={`ws-user-menu ${userMenuOpen ? "open" : ""}`}>
            <button
              className="ws-user-btn"
              onClick={() => setUserMenuOpen((o) => !o)}
              onBlur={() => setTimeout(() => setUserMenuOpen(false), 200)}
              title="Tu cuenta y configuración"
            >
              <span className="ws-user-avatar">
                {(user?.username || "U").charAt(0).toUpperCase()}
              </span>
              <span className="ws-user-name">{user?.username}</span>
            </button>
            <div className="ws-user-dd">
              <div className="ws-user-dd-header">
                <div className="ws-user-dd-name">{user?.username}</div>
                <div className="ws-user-dd-email">{user?.email || "Sin email registrado"}</div>
                <div className="ws-user-dd-role">🏗️ Arquitecto</div>
              </div>
              <button
                className="ws-user-item"
                onClick={() => { setShowProfileModal(true); setUserMenuOpen(false); }}
              >
                ⚙️ Perfil y contraseña
              </button>
              <button className="ws-user-item danger" onClick={onLogout}>
                🚪 Cerrar sesión
              </button>
            </div>
          </div>
        </div>
      </header>

      {showProfileModal && (
        <ProfileModal
          user={user}
          onClose={() => setShowProfileModal(false)}
          onChangePassword={changePassword}
        />
      )}
    </>
  );
}
