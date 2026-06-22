import { useState } from "react"

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

const WarnIcon = () => (
    <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m9-.75a9 9 0 11-18 0 9 9 0 0118 0zm-9 3.75h.008v.008H12v-.008z" />
    </svg>
)

export default function ForgotPasswordForm({ onSubmit, onBackToLogin, loading, logo, errorMessage, successMessage }) {
    const [email, setEmail] = useState("")
    const [fieldError, setFieldError] = useState(null)

    function handleSubmit(e) {
        e.preventDefault()
        const mail = email.trim()
        if (!mail) {
            setFieldError("Ingresa tu correo electrónico")
            return
        }
        if (!EMAIL_RE.test(mail)) {
            setFieldError("Correo electrónico no válido")
            return
        }
        setFieldError(null)
        onSubmit(mail)
    }

    return (
        <div className="auth-page">
            <div className="grid-bg" />
            <form className="login-card" onSubmit={handleSubmit} noValidate>
                {logo && <img src={logo} alt="Logo" className="logo" />}

                <h1 className="login-title">Recuperar Contraseña</h1>
                
                <p style={{ color: "var(--muted)", fontSize: 14, marginBottom: 16 }}>
                    Ingresa tu correo electrónico y te enviaremos un enlace para restablecer tu contraseña.
                </p>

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

                {!successMessage && (
                    <div className="field" style={{ marginTop: errorMessage ? 8 : 16 }}>
                        <label htmlFor="email">Correo</label>
                        <input
                            id="email"
                            type="email"
                            placeholder="tucorreo@dominio.com"
                            value={email}
                            onChange={(e) => { setEmail(e.target.value); if (fieldError) setFieldError(null) }}
                            autoComplete="email"
                            aria-invalid={!!fieldError}
                            className={fieldError ? "input-invalid" : ""}
                            required
                        />
                        {fieldError && <div className="field-error"><WarnIcon /> {fieldError}</div>}
                    </div>
                )}

                <div className="helper" style={{ marginTop: 20 }}>
                    <a href="#" onClick={(e) => { e.preventDefault(); onBackToLogin(); }}>
                        Volver al inicio de sesión
                    </a>
                </div>

                {!successMessage && (
                    <div className="actions">
                        <button className="btn-primary" type="submit" disabled={loading}>
                            {loading ? "Enviando..." : "Enviar enlace"}
                        </button>
                    </div>
                )}
            </form>
        </div>
    )
}
