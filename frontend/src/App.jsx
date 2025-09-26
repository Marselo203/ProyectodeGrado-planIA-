import React, { useEffect, useState } from 'react'
import { apiFetch } from './api'

export default function App() {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    apiFetch('/api/ping/')
      .then(setData)
      .catch((e) => setError(e.message))
  }, [])

  return (
    <main style={{ fontFamily: 'system-ui, sans-serif', padding: 24 }}>
      <h1>React + Django + Postgres</h1>
      <p>API: <code>/api/ping/</code></p>
      {data && <pre>{JSON.stringify(data, null, 2)}</pre>}
      {error && <p style={{color:'crimson'}}>Error: {error}</p>}
    </main>
  )
}
