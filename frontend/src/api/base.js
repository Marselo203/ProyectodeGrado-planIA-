//frontend/src/api/base.js
export const baseFetch = (url, opts = {}) =>
  fetch(url, {
    credentials: "include",
    headers: { Accept: "application/json", ...(opts.headers || {}) },
    ...opts,
  })

export async function getCookie(name) {
  const value = `; ${document.cookie}`
  const parts = value.split(`; ${name}=`)
  if (parts.length === 2) return parts.pop().split(";").shift()
  return null
}

export async function safeJson(res) { try { return await res.json() } catch { return null } }
