// Página genérica de error / estado, siguiendo la paleta y estilo de la app.
// Se usa para 404 (página no encontrada) y para errores de servidor/inesperados.
export default function ErrorPage({
  code = "Error",
  title = "Algo salió mal",
  message = "Ocurrió un problema inesperado. Intenta nuevamente más tarde.",
  primaryLabel = "Volver al inicio",
  onPrimary,
  secondaryLabel,
  onSecondary,
  logo,
}) {
  function goHome() {
    if (onPrimary) return onPrimary()
    window.location.href = "/"
  }

  return (
    <div className="auth-page">
      <div className="grid-bg" />
      <div className="login-card error-card">
        {logo && <img src={logo} alt="Logo" className="logo" />}

        <div className="error-code">{code}</div>
        <h1 className="login-title error-title">{title}</h1>
        <p className="error-text">{message}</p>

        <div className="error-actions">
          <button className="btn-primary" type="button" onClick={goHome}>
            {primaryLabel}
          </button>
          {secondaryLabel && (
            <button className="btn-ghost" type="button" onClick={onSecondary}>
              {secondaryLabel}
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
