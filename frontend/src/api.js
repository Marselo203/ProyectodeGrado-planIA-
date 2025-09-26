export const apiFetch = async (path) => {
  const base = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
  const res = await fetch(`${base}${path}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}
