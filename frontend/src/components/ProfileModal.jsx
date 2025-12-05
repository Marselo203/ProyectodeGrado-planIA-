import { useState } from "react"

export default function ProfileModal({ user, onClose, onChangePassword }) {
    const [oldPassword, setOldPassword] = useState("")
    const [newPassword, setNewPassword] = useState("")
    const [confirmPassword, setConfirmPassword] = useState("")
    const [error, setError] = useState(null)
    const [success, setSuccess] = useState(null)
    const [loading, setLoading] = useState(false)

    async function handleSubmit(e) {
        e.preventDefault()
        setError(null)
        setSuccess(null)

        if (newPassword !== confirmPassword) {
            setError("Las contraseñas nuevas no coinciden")
            return
        }

        if (newPassword.length < 6) {
            setError("La nueva contraseña debe tener al menos 6 caracteres")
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
                            <input
                                type="password"
                                value={oldPassword}
                                onChange={(e) => setOldPassword(e.target.value)}
                                required
                            />
                        </div>

                        <div className="field">
                            <label>Nueva Contraseña</label>
                            <input
                                type="password"
                                value={newPassword}
                                onChange={(e) => setNewPassword(e.target.value)}
                                required
                            />
                        </div>

                        <div className="field">
                            <label>Confirmar Nueva Contraseña</label>
                            <input
                                type="password"
                                value={confirmPassword}
                                onChange={(e) => setConfirmPassword(e.target.value)}
                                required
                            />
                        </div>

                        <div className="actions">
                            <button type="button" className="btn-secondary" onClick={onClose}>
                                Cancelar
                            </button>
                            <button type="submit" className="btn-primary" disabled={loading}>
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
        .field input {
          width: 100%; padding: 8px 10px; border: 1px solid #d1d5db; border-radius: 6px; font-size: 14px;
          box-sizing: border-box;
        }
        .actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 20px; }
        .btn-primary {
          background: #0a6f73; color: white; border: none; padding: 8px 16px; border-radius: 6px; cursor: pointer; font-weight: 500;
        }
        .btn-primary:disabled { opacity: 0.7; cursor: not-allowed; }
        .btn-secondary {
          background: white; border: 1px solid #d1d5db; color: #374151; padding: 8px 16px; border-radius: 6px; cursor: pointer;
        }
        .alert { padding: 10px; border-radius: 6px; font-size: 13px; margin-bottom: 12px; }
        .alert.err { background: #fee2e2; color: #991b1b; }
        .alert.ok { background: #dcfce7; color: #166534; }
      `}</style>
        </div>
    )
}
