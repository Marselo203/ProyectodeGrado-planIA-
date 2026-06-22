//frontend/src/api/auth.js
import { getCookie } from "./cookies"

// SIEMPRE credenciales incluidas para que viajen las cookies.
// Importante: extraemos headers ANTES del spread para que el Content-Type
// por defecto (application/json) no se pierda cuando el llamador no lo define.
const baseFetch = (url, opts = {}) => {
  const { headers, ...rest } = opts
  return fetch(url, {
    credentials: "include",
    headers: { "Content-Type": "application/json", ...(headers || {}) },
    ...rest
  })
}

export async function getCsrf() {
  // fija cookie csrftoken
  const res = await baseFetch("/api/csrf-token/", { method: "GET" })
  if (!res.ok) {
    const msg = await safeJson(res)
    throw new Error(msg?.detail || `CSRF status ${res.status}`)
  }
  return true
}

export async function login(username, password) {
  const csrftoken = getCookie("csrftoken")
  if (!csrftoken) throw new Error("No se encontró csrftoken. Llama primero a getCsrf().")

  // 1) Intento con JSON (lo esperado por DRF)
  let res = await baseFetch("/api/login/", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": csrftoken,
    },
    body: JSON.stringify({ username, password }),
  })

  // 2) Si el servidor responde 415 (unsupported media type), reintenta como form-urlencoded
  if (res.status === 415) {
    const formBody = new URLSearchParams({ username, password }).toString()
    res = await baseFetch("/api/login/", {
      method: "POST",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
        "X-CSRFToken": csrftoken,
      },
      body: formBody,
    })
  }

  const data = await safeJson(res)
  if (!res.ok) throw new Error(data?.detail || `Error ${res.status}`)
  return data
}

export async function register(userData) {
  const csrftoken = getCookie("csrftoken")
  if (!csrftoken) throw new Error("No se encontró csrftoken. Llama primero a getCsrf().")

  const res = await baseFetch("/api/register/", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": csrftoken,
    },
    body: JSON.stringify(userData),
  })

  const data = await safeJson(res)
  if (!res.ok) throw new Error(data?.detail || `Error ${res.status}`)
  return data
}

export async function currentUser() {
  const res = await baseFetch("/api/current_user/", { method: "GET" })
  const data = await safeJson(res)
  if (!res.ok) throw new Error(data?.detail || `Status ${res.status}`)
  return data
}

export async function logout() {
  const csrf = getCookie("csrftoken")
  if (!csrf) throw new Error("No se encontró csrftoken para logout.")
  const res = await baseFetch("/api/logout/", {
    method: "POST",
    headers: { "X-CSRFToken": csrf }
  })
  const data = await safeJson(res)
  if (!res.ok) throw new Error(data?.detail || `Status ${res.status}`)
  return data
}

export async function changePassword(oldPassword, newPassword) {
  const csrf = getCookie("csrftoken")
  if (!csrf) throw new Error("No se encontró csrftoken.")

  const res = await baseFetch("/api/change-password/", {
    method: "POST",
    headers: { "X-CSRFToken": csrf },
    body: JSON.stringify({ old_password: oldPassword, new_password: newPassword })
  })

  const data = await safeJson(res)
  if (!res.ok) throw new Error(data?.detail || `Error ${res.status}`)
  return data
}

export async function requestPasswordReset(email) {
  const csrftoken = getCookie("csrftoken")
  if (!csrftoken) throw new Error("No se encontró csrftoken. Llama primero a getCsrf().")

  const res = await baseFetch("/api/password-reset/", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": csrftoken,
    },
    body: JSON.stringify({ email }),
  })

  const data = await safeJson(res)
  if (!res.ok) throw new Error(data?.detail || `Error ${res.status}`)
  return data
}

export async function confirmPasswordReset(uid, token, new_password) {
  const csrftoken = getCookie("csrftoken")
  if (!csrftoken) throw new Error("No se encontró csrftoken. Llama primero a getCsrf().")

  const res = await baseFetch("/api/password-reset/confirm/", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": csrftoken,
    },
    body: JSON.stringify({ uid, token, new_password }),
  })

  const data = await safeJson(res)
  if (!res.ok) throw new Error(data?.detail || `Error ${res.status}`)
  return data
}

async function safeJson(res) {
  try { return await res.json() } catch { return null }
}
