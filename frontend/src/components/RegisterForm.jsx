import { useState } from "react"

export default function RegisterForm({ onSubmit, onLoginClick, loading, logo, errorMessage }) {
    const [username, setUsername] = useState("")
    const [email, setEmail] = useState("")
    const [password, setPassword] = useState("")
    const [confirmPassword, setConfirmPassword] = useState("")
    const [localError, setLocalError] = useState(null)

    function handleSubmit(e) {
        e.preventDefault()
        setLocalError(null)

        if (password !== confirmPassword) {
            setLocalError("Las contraseñas no coinciden")
            return
        }

        onSubmit({ username, email, password })
    }

    return (
        <div className="auth-page">
            <div className="grid-bg" />
            <form className="login-card" onSubmit={handleSubmit}>
                {logo && <img src={logo} alt="Logo" className="logo" />}

                <h1 className="login-title">Crear Cuenta</h1>

                {(errorMessage || localError) && (
                    <div className="alert" role="alert">
                        {errorMessage || localError}
                    </div>
                )}

                <div className="field">
                    <label htmlFor="username">Usuario</label>
                    <input
                        id="username"
                        type="text"
                        placeholder="Nombre de usuario"
                        value={username}
                        onChange={(e) => setUsername(e.target.value)}
                        autoComplete="username"
                        required
                    />
                </div>

                <div className="field" style={{ marginTop: 12 }}>
                    <label htmlFor="email">Correo</label>
                    <input
                        id="email"
                        type="email"
                        placeholder="tucorreo@dominio.com"
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        autoComplete="email"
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
                        autoComplete="new-password"
                        required
                    />
                </div>

                <div className="field" style={{ marginTop: 12 }}>
                    <label htmlFor="confirmPassword">Confirmar Contraseña</label>
                    <input
                        id="confirmPassword"
                        type="password"
                        placeholder="••••••••"
                        value={confirmPassword}
                        onChange={(e) => setConfirmPassword(e.target.value)}
                        autoComplete="new-password"
                        required
                    />
                </div>

                <div className="helper">
                    ¿Ya tienes cuenta? <a href="#" onClick={(e) => { e.preventDefault(); onLoginClick(); }}>Inicia sesión</a>
                </div>

                <div className="actions">
                    <button className="btn-primary" type="submit" disabled={loading}>
                        {loading ? "Creando..." : "Registrarse"}
                    </button>
                </div>
            </form>
        </div>
    )
}
