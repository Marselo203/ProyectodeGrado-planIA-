import { useState, useEffect } from "react"
import { useSearchParams, useNavigate } from "react-router-dom"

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

const CheckIcon = () => (
    <svg className="req-icon req-met" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" strokeWidth={2.5} stroke="currentColor">
      <path strokeLinecap="round" strokeLinejoin="round" d="M4.5 12.75l6 6 9-13.5" />
    </svg>
)
  
const XIcon = () => (
    <svg className="req-icon req-unmet" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" strokeWidth={2.5} stroke="currentColor">
      <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
    </svg>
)

export default function ResetPasswordForm({ onSubmit, loading, logo, errorMessage, successMessage }) {
    const [searchParams] = useSearchParams()
    const navigate = useNavigate()
    const [uid, setUid] = useState("")
    const [token, setToken] = useState("")
    
    useEffect(() => {
        const uidParam = searchParams.get('uid')
        const tokenParam = searchParams.get('token')
        if (uidParam && tokenParam) {
            setUid(uidParam)
            setToken(tokenParam)
        }
    }, [searchParams])

    const [password, setPassword] = useState("")
    const [confirmPassword, setConfirmPassword] = useState("")
    const [localError, setLocalError] = useState(null)
    const [showPassword, setShowPassword] = useState(false)
    const [showConfirmPassword, setShowConfirmPassword] = useState(false)

    const reqs = {
        length: password.length >= 8,
        upper: /[A-Z]/.test(password),
        lower: /[a-z]/.test(password),
        number: /[0-9]/.test(password),
        special: /[^A-Za-z0-9]/.test(password)
    }

    const validCount = Object.values(reqs).filter(Boolean).length
    let strengthText = ""
    let activeClass = ""
    if (password.length > 0) {
        if (validCount <= 2) { strengthText = "Débil"; activeClass = "1" }
        else if (validCount === 3) { strengthText = "Regular"; activeClass = "2" }
        else if (validCount === 4) { strengthText = "Buena"; activeClass = "3" }
        else if (validCount === 5) { strengthText = "Fuerte"; activeClass = "4" }
    }

    const allValid = validCount === 5

    function handleSubmit(e) {
        e.preventDefault()
        setLocalError(null)

        if (!uid || !token) {
            setLocalError("Faltan parámetros de recuperación en el enlace")
            return
        }

        if (!allValid) {
            setLocalError("La contraseña no cumple con los requisitos mínimos de seguridad")
            return
        }

        if (password !== confirmPassword) {
            setLocalError("Las contraseñas no coinciden")
            return
        }

        onSubmit({ uid, token, new_password: password })
    }

    return (
        <div className="auth-page" style={{ padding: "40px 0" }}>
            <div className="grid-bg" />
            <form className="login-card" onSubmit={handleSubmit} style={{ width: "min(92vw, 600px)" }} noValidate>
                {logo && <img src={logo} alt="Logo" className="logo" />}

                <h1 className="login-title">Restablecer Contraseña</h1>

                {successMessage && (
                  <div className="alert success" role="alert">
                    <svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
                    </svg>
                    {successMessage}
                  </div>
                )}

                {(errorMessage || localError) && (
                    <div className="alert error" role="alert">
                      <svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                        <path strokeLinecap="round" strokeLinejoin="round" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                      </svg>
                      {errorMessage || localError}
                    </div>
                )}

                {!uid || !token ? (
                    <div className="alert error" style={{ marginTop: 16 }}>
                        Enlace de recuperación inválido. Verifica que hayas copiado el enlace correcto desde tu correo.
                    </div>
                ) : !successMessage && (
                    <>
                        <div className="field" style={{ marginTop: (errorMessage || localError) ? 8 : 16 }}>
                            <label htmlFor="password">Nueva Contraseña</label>
                            <div className="password-wrapper">
                                <input
                                    id="password"
                                    type={showPassword ? "text" : "password"}
                                    placeholder="••••••••"
                                    value={password}
                                    onChange={(e) => setPassword(e.target.value)}
                                    autoComplete="new-password"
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
                        </div>

                        {password.length > 0 && (
                            <div className="strength-container">
                                <div className="strength-bars">
                                    <div className={`strength-bar ${validCount >= 1 ? `active-${activeClass}` : ""}`}></div>
                                    <div className={`strength-bar ${validCount >= 3 ? `active-${activeClass}` : ""}`}></div>
                                    <div className={`strength-bar ${validCount >= 4 ? `active-${activeClass}` : ""}`}></div>
                                    <div className={`strength-bar ${validCount >= 5 ? `active-${activeClass}` : ""}`}></div>
                                </div>
                                <div className="strength-text">{strengthText}</div>
                            </div>
                        )}

                        <ul className="password-reqs">
                            <li>{reqs.length ? <CheckIcon/> : <XIcon/>} Más de 8 caracteres</li>
                            <li>{reqs.upper ? <CheckIcon/> : <XIcon/>} Letra mayúscula</li>
                            <li>{reqs.lower ? <CheckIcon/> : <XIcon/>} Letra minúscula</li>
                            <li>{reqs.number ? <CheckIcon/> : <XIcon/>} Un número</li>
                            <li>{reqs.special ? <CheckIcon/> : <XIcon/>} Carácter especial</li>
                        </ul>

                        <div className="field" style={{ marginTop: 12 }}>
                            <label htmlFor="confirmPassword">Confirmar Nueva Contraseña</label>
                            <div className="password-wrapper">
                                <input
                                    id="confirmPassword"
                                    type={showConfirmPassword ? "text" : "password"}
                                    placeholder="••••••••"
                                    value={confirmPassword}
                                    onChange={(e) => setConfirmPassword(e.target.value)}
                                    autoComplete="new-password"
                                    required
                                />
                                <button 
                                    type="button" 
                                    className="eye-btn" 
                                    onClick={() => setShowConfirmPassword(!showConfirmPassword)}
                                    aria-label={showConfirmPassword ? "Ocultar contraseña" : "Mostrar contraseña"}
                                >
                                    {showConfirmPassword ? <EyeSlashIcon /> : <EyeIcon />}
                                </button>
                            </div>
                        </div>

                        <div className="actions">
                            <button className="btn-primary" type="submit" disabled={loading || !allValid}>
                                {loading ? "Guardando..." : "Restablecer contraseña"}
                            </button>
                        </div>
                    </>
                )}

                <div className="helper" style={{ marginTop: successMessage ? 20 : 16 }}>
                    <a href="#" onClick={(e) => { e.preventDefault(); navigate("/"); }}>
                        Ir al inicio de sesión
                    </a>
                </div>
            </form>
        </div>
    )
}
