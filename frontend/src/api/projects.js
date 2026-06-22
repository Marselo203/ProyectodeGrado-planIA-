//frontend/src/api/projects.js
import { baseFetch, safeJson, getCookie } from "./base"

export async function listProjects() {
  const res = await baseFetch("/api/projects/")
  const data = await safeJson(res)
  if (!res.ok) throw new Error(data?.detail || `No se pudieron cargar proyectos (${res.status})`)
  return data   // [{id,name,client,created_at}, ...]
}

export async function createProject({ name, client, floors }) {
  const csrftoken = await getCookie("csrftoken")
  const res = await baseFetch("/api/projects/", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRFToken": csrftoken },
    body: JSON.stringify({ name, client, floors }),
  })
  const data = await safeJson(res)
  if (!res.ok) throw new Error(data?.detail || "No se pudo crear el proyecto")
  return data
}
