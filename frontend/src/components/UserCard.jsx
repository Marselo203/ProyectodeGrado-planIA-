//frontend/src/components/UserCard.jsx
export default function UserCard({ user, onLogout, loading }) {
  return (
    <div style={styles.card}>
      <h2>Usuario actual</h2>
      <div><b>ID:</b> {user.id}</div>
      <div><b>Username:</b> {user.username}</div>
      <div><b>Email:</b> {user.email || "—"}</div>
      <div><b>Nombre:</b> {user.first_name || "—"} {user.last_name || ""}</div>
      <div style={{marginTop: 14}}>
        <button onClick={onLogout} disabled={loading} style={styles.button}>
          {loading ? "Cerrando..." : "Cerrar sesión"}
        </button>
      </div>
    </div>
  )
}

const styles = {
  card: { border: "1px solid #e5e7eb", borderRadius: 12, padding: 16, width: 320 },
  button: { padding: "10px 12px", borderRadius: 8, border: "none", cursor: "pointer", background: "#2b5748", color: "#fff", fontWeight: 600 }
}
