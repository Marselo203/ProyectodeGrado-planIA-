
const BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
// src/api.js


export async function analyzePlan(file, planName = "") {
  const form = new FormData();
  form.append("image", file);
  if (planName) form.append("plan_name", planName);

  const res = await fetch(`${BASE}/api/plans/analyze/`, {
    method: "POST",
    body: form,
  });

  if (!res.ok) {
    const msg = await res.text();
    throw new Error(msg || "Error en análisis");
  }
  return res.json();
}
