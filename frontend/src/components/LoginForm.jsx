//frontend/src/components/LoginForm.jsx
import { useState } from "react"

export default function LoginForm({ onSubmit, onRegisterClick, loading, logo, errorMessage }) {
  const [username, setUsername] = useState("")
  const [password, setPassword] = useState("")

  function handleSubmit(e) {
    e.preventDefault()
    onSubmit({ username, password })
  }

  return (
    <div className="auth-page">
      <div className="grid-bg" />
      <form className="login-card" onSubmit={handleSubmit}>
        {logo && <img src={logo} alt="Logo" className="logo" />}

        <h1 className="login-title">Iniciar Sesión</h1>

        {/* 🔔 Alerta ahora dentro de la tarjeta */}
        {errorMessage && (
          <div className="alert" role="alert">
            {errorMessage}
          </div>
        )}

        <div className="field">
          <label htmlFor="email">Correo</label>
          <input
            id="email"
            type="text"
            placeholder="tucorreo@dominio.com"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="username"
            required
          />
        </div>

        <div className="field" style={{ marginTop: 12 }}>
          <label htmlFor="password">Contraseña</label>
          <input
            id="password"
            type="password"
            placeholder="••••••••"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
          />
        </div>

        <div className="helper">
          ¿No tienes cuenta? <a href="#" onClick={(e) => { e.preventDefault(); onRegisterClick(); }}>Créala aquí</a>
        </div>

        <div className="actions">
          <button className="btn-primary" type="submit" disabled={loading}>
            {loading ? "Ingresando..." : "Siguiente"}
          </button>
        </div>
      </form>
    </div>
  )
}
