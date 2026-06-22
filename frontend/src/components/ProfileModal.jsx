import { useState } from "react"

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

export default function ProfileModal({ user, onClose, onChangePassword }) {
    const [oldPassword, setOldPassword] = useState("")
    const [newPassword, setNewPassword] = useState("")
    const [confirmPassword, setConfirmPassword] = useState("")
    const [error, setError] = useState(null)
    const [success, setSuccess] = useState(null)
    const [loading, setLoading] = useState(false)

    // Visibilidad de cada campo de contraseña
    const [showOld, setShowOld] = useState(false)
    const [showNew, setShowNew] = useState(false)
    const [showConfirm, setShowConfirm] = useState(false)

    // Requisitos de contraseña (misma política que el registro y el backend)
    const reqs = {
        length: newPassword.length >= 8,
        upper: /[A-Z]/.test(newPassword),
        lower: /[a-z]/.test(newPassword),
        number: /[0-9]/.test(newPassword),
        special: /[^A-Za-z0-9]/.test(newPassword),
    }
    const allValid = Object.values(reqs).every(Boolean)
    const mismatch = confirmPassword.length > 0 && newPassword !== confirmPassword

    async function handleSubmit(e) {
        e.preventDefault()
        setError(null)
        setSuccess(null)

        if (!allValid) {
            setError("La nueva contraseña no cumple con los requisitos de seguridad")
            return
        }

        if (newPassword !== confirmPassword) {
            setError("Las contraseñas nuevas no coinciden")
            return
        }

        if (oldPassword === newPassword) {
            setError("La nueva contraseña debe ser diferente a la actual")
            return
        }

        setLoading(true)
        try {
            await onChangePassword(oldPassword, newPassword)
            setSuccess("Contraseña actualizada correctamente")
            setOldPassword("")
            setNewPassword("")
            setConfirmPassword("")
        } catch (err) {
            setError(err.message || "Error al cambiar la contraseña")
        } finally {
            setLoading(false)
        }
    }

    return (
        <div className="modal-overlay">
            <div className="modal-content">
                <div className="modal-header">
                    <h3>Perfil de Usuario</h3>
                    <button className="close-btn" onClick={onClose}>×</button>
                </div>

                <div className="modal-body">
                    <div className="user-info">
                        <div className="info-row">
                            <span className="label">Usuario:</span>
                            <span className="value">{user.username}</span>
                        </div>
                        <div className="info-row">
                            <span className="label">Email:</span>
                            <span className="value">{user.email || "No registrado"}</span>
                        </div>
                    </div>

                    <hr className="divider" />

                    <h4>Cambiar Contraseña</h4>

                    {error && <div className="alert err">{error}</div>}
                    {success && <div className="alert ok">{success}</div>}

                    <form onSubmit={handleSubmit}>
                        <div className="field">
                            <label>Contraseña Actual</label>
                            <div className="pwd-input">
                                <input
                                    type={showOld ? "text" : "password"}
                                    value={oldPassword}
                                    onChange={(e) => setOldPassword(e.target.value)}
                                    required
                                />
                                <button type="button" className="eye" onClick={() => setShowOld(!showOld)}
                                    aria-label={showOld ? "Ocultar contraseña" : "Mostrar contraseña"}>
                                    {showOld ? <EyeSlashIcon /> : <EyeIcon />}
                                </button>
                            </div>
                        </div>

                        <div className="field">
                            <label>Nueva Contraseña</label>
                            <div className="pwd-input">
                                <input
                                    type={showNew ? "text" : "password"}
                                    value={newPassword}
                                    onChange={(e) => setNewPassword(e.target.value)}
                                    required
                                />
                                <button type="button" className="eye" onClick={() => setShowNew(!showNew)}
                                    aria-label={showNew ? "Ocultar contraseña" : "Mostrar contraseña"}>
                                    {showNew ? <EyeSlashIcon /> : <EyeIcon />}
                                </button>
                            </div>
                        </div>

                        {newPassword.length > 0 && (
                            <ul className="pwd-reqs">
                                <li className={reqs.length ? "met" : ""}>{reqs.length ? "✓" : "•"} Al menos 8 caracteres</li>
                                <li className={reqs.upper ? "met" : ""}>{reqs.upper ? "✓" : "•"} Una letra mayúscula</li>
                                <li className={reqs.lower ? "met" : ""}>{reqs.lower ? "✓" : "•"} Una letra minúscula</li>
                                <li className={reqs.number ? "met" : ""}>{reqs.number ? "✓" : "•"} Un número</li>
                                <li className={reqs.special ? "met" : ""}>{reqs.special ? "✓" : "•"} Un carácter especial</li>
                            </ul>
                        )}

                        <div className="field">
                            <label>Confirmar Nueva Contraseña</label>
                            <div className="pwd-input">
                                <input
                                    type={showConfirm ? "text" : "password"}
                                    value={confirmPassword}
                                    onChange={(e) => setConfirmPassword(e.target.value)}
                                    className={mismatch ? "invalid" : ""}
                                    required
                                />
                                <button type="button" className="eye" onClick={() => setShowConfirm(!showConfirm)}
                                    aria-label={showConfirm ? "Ocultar contraseña" : "Mostrar contraseña"}>
                                    {showConfirm ? <EyeSlashIcon /> : <EyeIcon />}
                                </button>
                            </div>
                            {mismatch && <div className="hint-error">Las contraseñas no coinciden</div>}
                        </div>

                        <div className="actions">
                            <button type="button" className="btn-secondary" onClick={onClose}>
                                Cancelar
                            </button>
                            <button type="submit" className="btn-primary" disabled={loading || !allValid || mismatch}>
                                {loading ? "Guardando..." : "Guardar Cambios"}
                            </button>
                        </div>
                    </form>
                </div>
            </div>

            <style>{`
        .modal-overlay {
          position: fixed;
          top: 0; left: 0; right: 0; bottom: 0;
          background: rgba(0,0,0,0.5);
          display: flex;
          align-items: center;
          justify-content: center;
          z-index: 1000;
        }
        .modal-content {
          background: white;
          border-radius: 12px;
          width: 100%;
          max-width: 400px;
          box-shadow: 0 20px 25px -5px rgba(0, 0, 0, 0.1);
          overflow: hidden;
        }
        .modal-header {
          padding: 16px 20px;
          border-bottom: 1px solid #e5e7eb;
          display: flex;
          justify-content: space-between;
          align-items: center;
        }
        .modal-header h3 { margin: 0; font-size: 18px; color: #111827; }
        .close-btn {
          background: none; border: none; font-size: 24px; cursor: pointer; color: #6b7280;
        }
        .modal-body { padding: 20px; }
        .user-info { margin-bottom: 16px; }
        .info-row { display: flex; justify-content: space-between; margin-bottom: 8px; font-size: 14px; }
        .label { color: #6b7280; }
        .value { font-weight: 500; color: #111827; }
        .divider { border: 0; border-top: 1px solid #e5e7eb; margin: 16px 0; }
        h4 { margin: 0 0 12px 0; font-size: 15px; color: #374151; }
        .field { margin-bottom: 12px; }
        .field label { display: block; font-size: 13px; color: #374151; margin-bottom: 4px; }
        .pwd-input { position: relative; display: flex; align-items: center; }
        .pwd-input input {
          width: 100%; padding: 8px 38px 8px 10px; border: 1px solid #d1d5db; border-radius: 6px; font-size: 14px;
          box-sizing: border-box; transition: border-color .15s ease;
        }
        .pwd-input input:focus { outline: none; border-color: #2b5748; }
        .pwd-input input.invalid { border-color: #ef4444; }
        .eye {
          position: absolute; right: 6px; background: transparent; border: none; cursor: pointer;
          color: #6b7280; padding: 4px; display: flex; align-items: center; justify-content: center;
          border-radius: 50%; transition: color .15s ease, background .15s ease;
        }
        .eye:hover { color: #2b5748; background: rgba(0,0,0,0.05); }
        .eye svg { width: 18px; height: 18px; }
        .hint-error { color: #b91c1c; font-size: 12px; margin-top: 4px; }
        .actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 20px; }
        .btn-primary {
          background: #2b5748; color: white; border: none; padding: 8px 16px; border-radius: 6px; cursor: pointer; font-weight: 500;
        }
        .btn-primary:hover:not(:disabled) { background: #273338; }
        .btn-primary:disabled { opacity: 0.7; cursor: not-allowed; }
        .btn-secondary {
          background: white; border: 1px solid #d1d5db; color: #374151; padding: 8px 16px; border-radius: 6px; cursor: pointer;
        }
        .pwd-reqs { list-style: none; padding: 0; margin: -2px 0 12px 0; display: grid; grid-template-columns: 1fr 1fr; gap: 3px; }
        .pwd-reqs li { font-size: 12px; color: #9ca3af; display: flex; align-items: center; gap: 5px; }
        .pwd-reqs li.met { color: #618764; }
        .alert { padding: 10px; border-radius: 6px; font-size: 13px; margin-bottom: 12px; }
        .alert.err { background: #fee2e2; color: #991b1b; }
        .alert.ok { background: #dcfce7; color: #166534; }
      `}</style>
        </div>
    )
}
