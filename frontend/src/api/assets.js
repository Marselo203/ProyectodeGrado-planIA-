//fronend/src/api/assets.js
import { baseFetch, safeJson, getCookie } from "./base"

export async function uploadDistributionPng({ file, project_id }) {
  const csrftoken = await getCookie("csrftoken")
  const form = new FormData()
  form.append("file", file)
  form.append("project_id", project_id)
  form.append("kind", "image")

  const res = await baseFetch("/api/assets/", {
    method: "POST",
    headers: { "X-CSRFToken": csrftoken }, // NO pongas Content-Type manual con FormData
    body: form,
  })
  const data = await safeJson(res)
  if (!res.ok) throw new Error(data?.detail || "No se pudo subir la distribución")
  return data
}
// Guarda el SVG editado. Si se pasa asset_id, SOBREESCRIBE ese plano
// (el que se está editando); si no, crea uno nuevo en el proyecto.
export async function saveSvg({ svg, project_id, asset_id }) {
  const csrftoken = await getCookie("csrftoken")
  const res = await baseFetch("/api/assets/svg/", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRFToken": csrftoken },
    body: JSON.stringify({ svg, project_id, asset_id: asset_id || null }),
  });
  const data = await safeJson(res);
  if (!res.ok) throw new Error(data?.detail || "No se pudo guardar el SVG");
  return data; // {id, path, kind, project_id, updated}
}