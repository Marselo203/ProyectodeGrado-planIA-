//fronend/src/api/assets.js
import { baseFetch, safeJson, getCookie } from "./base"

import axios from "../utils/axiosConfig";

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
export async function uploadSvg(file, project_id) {
  const fd = new FormData();
  fd.append("file", file);
  if (project_id) fd.append("project_id", project_id);
  fd.append("kind", "svg");
  const { data } = await axios.post("/api/assets/", fd, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data; // {id, path, kind, project_id}
}