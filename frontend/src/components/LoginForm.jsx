import { useState } from "react"

// Íconos SVG simples
const EyeIcon = () => (
  <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" strokeWidth={1.5} stroke="currentColor">
    <path strokeLinecap="round" strokeLinejoin="round" d="M2.036 12.322a1.012 1.012 0 0 1 0-.639C3.423 7.51 7.36 4.5 12 4.5c4.638 0 8.573 3.007 9.963 7.178.07.207.07.431 0 .639C20.577 16.49 16.64 19.5 12 19.5c-4.638 0-8.573-3.007-9.963-7.178Z" />
    <path strokeLinecap="round" strokeLinejoin="round" d="M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z" />
  </svg>
)

const EyeSlashIcon = () => (
  <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" strokeWidth={1.5} stroke="currentColor">
    <path strokeLinecap="round" strokeLinejoin="round" d="M3.98 8.223A10.477 10.477 0 0 0 1.934 12C3.226 16.338 7.244 19.5 12 19.5c.993 0 1.953-.138 2.863-.395M6.228 6.228A10.45 10.45 0 0 1 12 4.5c4.756 0 8.773 3.162 10.065 7.498a10.523 10.523 0 0 1-4.293 5.774M6.228 6.228 3 3m3.228 3.228 3.65 3.65m7.894 7.894L21 21m-3.228-3.228-3.65-3.65m0 0a3 3 0 1 0-4.243-4.243m4.242 4.242L9.88 9.88" />
  </svg>
)

const WarnIcon = () => (
  <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
    <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m9-.75a9 9 0 11-18 0 9 9 0 0118 0zm-9 3.75h.008v.008H12v-.008z" />
  </svg>
)

// Mensaje de error debajo de un campo
const FieldError = ({ msg }) => (
  msg ? <div className="field-error"><WarnIcon /> {msg}</div> : null
)

export default function LoginForm({ onSubmit, onRegisterClick, onForgotPasswordClick, loading, logo, errorMessage, successMessage }) {
  const [username, setUsername] = useState("")
  const [password, setPassword] = useState("")
  const [showPassword, setShowPassword] = useState(false)
  const [errors, setErrors] = useState({})

  function validate() {
    const next = {}
    const user = username.trim()

    if (!user) {
      next.username = "Ingresa tu usuario o correo"
    } else if (user.length < 3) {
      next.username = "Debe tener al menos 3 caracteres"
    } else if (/\s/.test(user)) {
      next.username = "No debe contener espacios"
    }

    if (!password) {
      next.password = "Ingresa tu contraseña"
    }

    setErrors(next)
    return Object.keys(next).length === 0
  }

  function handleSubmit(e) {
    e.preventDefault()
    if (!validate()) return
    onSubmit({ username: username.trim(), password })
  }

  return (
    <div className="auth-page">
      <div className="grid-bg" />
      <form className="login-card" onSubmit={handleSubmit} noValidate>
        {logo && <img src={logo} alt="Logo" className="logo" />}

        <h1 className="login-title">Iniciar Sesión</h1>

        {successMessage && (
          <div className="alert success" role="alert">
            <svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            {successMessage}
          </div>
        )}

        {errorMessage && (
          <div className="alert error" role="alert">
            <svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            {errorMessage}
          </div>
        )}

        <div className="field" style={{ marginTop: errorMessage || successMessage ? 12 : 24 }}>
          <label htmlFor="username">Usuario o correo</label>
          <input
            id="username"
            type="text"
            placeholder="tu usuario o tucorreo@dominio.com"
            value={username}
            onChange={(e) => { setUsername(e.target.value); if (errors.username) setErrors((p) => ({ ...p, username: undefined })) }}
            autoComplete="username"
            aria-invalid={!!errors.username}
            className={errors.username ? "input-invalid" : ""}
            required
          />
          <FieldError msg={errors.username} />
        </div>

        <div className="field" style={{ marginTop: 12 }}>
          <label htmlFor="password">Contraseña</label>
          <div className="password-wrapper">
            <input
              id="password"
              type={showPassword ? "text" : "password"}
              placeholder="••••••••"
              value={password}
              onChange={(e) => { setPassword(e.target.value); if (errors.password) setErrors((p) => ({ ...p, password: undefined })) }}
              autoComplete="current-password"
              aria-invalid={!!errors.password}
              className={errors.password ? "input-invalid" : ""}
              required
            />
            <button
              type="button"
              className="eye-btn"
              onClick={() => setShowPassword(!showPassword)}
              aria-label={showPassword ? "Ocultar contraseña" : "Mostrar contraseña"}
            >
              {showPassword ? <EyeSlashIcon /> : <EyeIcon />}
            </button>
          </div>
          <FieldError msg={errors.password} />
        </div>

        {onForgotPasswordClick && (
          <a href="#" className="pwd-link" onClick={(e) => { e.preventDefault(); onForgotPasswordClick(); }}>
            ¿Olvidaste tu contraseña?
          </a>
        )}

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
