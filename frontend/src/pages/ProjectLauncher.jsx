// frontend/src/pages/ProjectLauncher.jsx
// Pantalla mostrada tras iniciar sesión: elige entre abrir un proyecto
// existente o crear uno nuevo (por parámetros o a partir de imágenes).
import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import { listProjects, createProject } from "../api/projects";
import { importPlanImage } from "../api/generation";
import AppHeader from "../components/AppHeader";
import GenerationForm from "./GenerationForm";

import "./workspace.css";
import "./launcher.css";

export default function ProjectLauncher({ user, onLogout, logo }) {
  const navigate = useNavigate();

  // home | open | createChoice | generate | fromImage
  const [view, setView] = useState("home");

  // Selección de proyecto ("Abrir proyecto")
  const [openProjects, setOpenProjects] = useState([]);
  const [openLoading, setOpenLoading] = useState(false);
  const [openError, setOpenError] = useState(null);
  const [search, setSearch] = useState("");

  // Carga la lista de proyectos al entrar a la vista "open"
  useEffect(() => {
    if (view !== "open") return;
    let cancelled = false;
    (async () => {
      setOpenLoading(true);
      setOpenError(null);
      try {
        const data = await listProjects();
        if (!cancelled) setOpenProjects(Array.isArray(data) ? data : []);
      } catch (err) {
        if (!cancelled) setOpenError(err.message || "No se pudieron cargar los proyectos.");
      } finally {
        if (!cancelled) setOpenLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, [view]);

  const filteredProjects = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return openProjects;
    return openProjects.filter(
      (p) =>
        (p.name || "").toLowerCase().includes(q) ||
        (p.client || "").toLowerCase().includes(q)
    );
  }, [openProjects, search]);

  function openProject(projectId) {
    navigate("/workspace", { state: { selectProjectId: projectId } });
  }

  // Formulario "crear a partir de imagen"
  const [name, setName] = useState("");
  const [client, setClient] = useState("");
  const [floors, setFloors] = useState(1);
  const [images, setImages] = useState([null]); // un slot por piso
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState("");
  const [error, setError] = useState(null);

  // Ajusta la cantidad de slots de imagen al cambiar los pisos
  function changeFloors(n) {
    const f = Math.min(3, Math.max(1, n));
    setFloors(f);
    setImages((prev) => {
      const next = prev.slice(0, f);
      while (next.length < f) next.push(null);
      return next;
    });
  }

  function setImageAt(idx, file) {
    setImages((prev) => {
      const next = [...prev];
      next[idx] = file || null;
      return next;
    });
  }

  const allImagesReady = useMemo(
    () => images.length === floors && images.every((f) => f && f.type === "image/png"),
    [images, floors]
  );

  const canSubmit = name.trim().length >= 3 && allImagesReady && !busy;

  async function handleCreateFromImages(e) {
    e.preventDefault();
    setError(null);

    if (name.trim().length < 3) {
      setError("El nombre del proyecto debe tener al menos 3 caracteres.");
      return;
    }
    if (!allImagesReady) {
      setError(`Debes subir una imagen PNG por cada piso (${floors}).`);
      return;
    }

    setBusy(true);
    try {
      setProgress("Creando proyecto…");
      const project = await createProject({
        name: name.trim(),
        client: client.trim(),
        floors,
      });

      // Inferencia del modelo: una vectorización por imagen (un piso cada una)
      for (let i = 0; i < floors; i++) {
        setProgress(`Procesando piso ${i + 1} de ${floors}…`);
        const data = await importPlanImage({ project_id: project.id, file: images[i] });
        if (!data?.ok) {
          throw new Error(data?.error || `Falló la vectorización del piso ${i + 1}.`);
        }
      }

      setProgress("¡Listo! Abriendo proyecto…");
      navigate("/workspace", { state: { selectProjectId: project.id } });
    } catch (err) {
      setError(err?.response?.data?.error || err.message || "No se pudo crear el proyecto.");
      setBusy(false);
      setProgress("");
    }
  }

  return (
    <div className="launcher">
      <div className="grid-bg" />

      <AppHeader
        user={user}
        onLogout={onLogout}
        logo={logo}
        subtitle="Genera, abre y administra tus proyectos"
        actions={
          view !== "home" ? (
            <button
              className="ws-pill"
              type="button"
              onClick={() => { setView("home"); setError(null); }}
              disabled={busy}
              title="Volver al menú principal"
            >
              🏠 Menú
            </button>
          ) : null
        }
      />

      <main className="launcher-main">
        {view === "home" && (
          <div className="launcher-panel">
            <h1 className="launcher-title">¡Hola, {user?.username}! 👋</h1>
            <p className="launcher-subtitle">¿Qué deseas hacer hoy?</p>

            <div className="launcher-cards">
              <button
                type="button"
                className="launcher-card"
                onClick={() => { setView("open"); setSearch(""); }}
              >
                <div className="launcher-card-icon">📂</div>
                <div className="launcher-card-title">Abrir proyecto</div>
                <div className="launcher-card-desc">
                  Elige un proyecto existente de tu lista para ver y editar sus planos.
                </div>
              </button>

              <button
                type="button"
                className="launcher-card primary"
                onClick={() => { setView("createChoice"); setError(null); }}
              >
                <div className="launcher-card-icon">✨</div>
                <div className="launcher-card-title">Crear proyecto</div>
                <div className="launcher-card-desc">
                  Genera un plano nuevo con IA o a partir de imágenes.
                </div>
              </button>
            </div>
          </div>
        )}

        {view === "open" && (
          <div className="launcher-panel launcher-panel--wide">
            <button className="launcher-back" onClick={() => setView("home")}>← Volver</button>
            <h1 className="launcher-title">Abrir proyecto</h1>
            <p className="launcher-subtitle">Selecciona un proyecto para abrirlo en el espacio de trabajo.</p>

            {openProjects.length > 0 && (
              <input
                className="launcher-search"
                type="text"
                placeholder="🔍 Buscar por nombre o cliente…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            )}

            {openLoading ? (
              <div className="launcher-state">Cargando proyectos…</div>
            ) : openError ? (
              <div className="launcher-alert err">⚠️ {openError}</div>
            ) : openProjects.length === 0 ? (
              <div className="launcher-state">
                <div className="launcher-state-icon">📭</div>
                <p>Aún no tienes proyectos.</p>
                <button className="launcher-btn" type="button" onClick={() => setView("createChoice")}>
                  ✨ Crear mi primer proyecto
                </button>
              </div>
            ) : filteredProjects.length === 0 ? (
              <div className="launcher-state">No hay proyectos que coincidan con “{search}”.</div>
            ) : (
              <div className="launcher-proj-list">
                {filteredProjects.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    className="launcher-proj"
                    onClick={() => openProject(p.id)}
                    title={`Abrir ${p.name}`}
                  >
                    <span className="launcher-proj-avatar">
                      {(p.name || "P").charAt(0).toUpperCase()}
                    </span>
                    <span className="launcher-proj-info">
                      <span className="launcher-proj-name">{p.name}</span>
                      <span className="launcher-proj-meta">
                        {p.client ? `👤 ${p.client}` : "Sin cliente"}
                        {p.floors ? ` · 🏢 ${p.floors} piso${p.floors > 1 ? "s" : ""}` : ""}
                      </span>
                    </span>
                    <span className="launcher-proj-arrow">→</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {view === "createChoice" && (
          <div className="launcher-panel">
            <button className="launcher-back" onClick={() => setView("home")}>← Volver</button>
            <h1 className="launcher-title">Crear proyecto</h1>
            <p className="launcher-subtitle">Elige cómo quieres crear el plano.</p>

            <div className="launcher-cards">
              <button
                type="button"
                className="launcher-card"
                onClick={() => { setView("generate"); setError(null); }}
              >
                <div className="launcher-card-icon">🚀</div>
                <div className="launcher-card-title">Generar plano</div>
                <div className="launcher-card-desc">
                  Configura parámetros (área, pisos, habitaciones, entrada) y deja que la IA genere el plano. En 3 pisos se genera una vez y se replica.
                </div>
              </button>

              <button
                type="button"
                className="launcher-card primary"
                onClick={() => { setView("fromImage"); setError(null); }}
              >
                <div className="launcher-card-icon">🖼️</div>
                <div className="launcher-card-title">Crear a partir de imagen</div>
                <div className="launcher-card-desc">
                  Sube una imagen por piso y el modelo la vectoriza a un plano editable.
                </div>
              </button>
            </div>
          </div>
        )}

        {view === "generate" && (
          <div className="launcher-panel launcher-panel--wide">
            <button className="launcher-back" onClick={() => setView("createChoice")}>← Volver</button>
            <h1 className="launcher-title">Generar plano</h1>
            <p className="launcher-subtitle">
              Completa los parámetros. La IA generará el plano y luego te llevará al espacio de trabajo para verlo y editarlo.
            </p>
            <GenerationForm
              onCancel={() => setView("createChoice")}
              onDone={(projectId) => navigate("/workspace", { state: { selectProjectId: projectId } })}
            />
          </div>
        )}

        {view === "fromImage" && (
          <div className="launcher-panel">
            <button className="launcher-back" onClick={() => setView("createChoice")} disabled={busy}>← Volver</button>
            <h1 className="launcher-title">Crear a partir de imagen</h1>
            <p className="launcher-subtitle">
              Completa los datos y sube una imagen PNG por cada piso.
            </p>

            {error && <div className="launcher-alert err">⚠️ {error}</div>}

            <form className="launcher-form" onSubmit={handleCreateFromImages}>
              <div className="launcher-field">
                <label>Nombre del proyecto *</label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Ej: Casa Familia Pérez"
                  disabled={busy}
                  required
                />
              </div>

              <div className="launcher-field">
                <label>Cliente (opcional)</label>
                <input
                  type="text"
                  value={client}
                  onChange={(e) => setClient(e.target.value)}
                  placeholder="Ej: Juan Pérez"
                  disabled={busy}
                />
              </div>

              <div className="launcher-field">
                <label>Pisos (hasta 3)</label>
                <select
                  value={floors}
                  onChange={(e) => changeFloors(parseInt(e.target.value, 10))}
                  disabled={busy}
                >
                  <option value={1}>1 piso</option>
                  <option value={2}>2 pisos</option>
                  <option value={3}>3 pisos</option>
                </select>
              </div>

              <div className="launcher-uploads">
                <div className="launcher-uploads-title">
                  Imágenes por piso ({floors} {floors > 1 ? "imágenes" : "imagen"})
                </div>
                {Array.from({ length: floors }).map((_, idx) => {
                  const f = images[idx];
                  const ok = f && f.type === "image/png";
                  return (
                    <div key={idx} className={`launcher-upload ${ok ? "ready" : ""}`}>
                      <span className="launcher-upload-label">🏢 Piso {idx + 1}</span>
                      <input
                        type="file"
                        accept="image/png"
                        disabled={busy}
                        onChange={(e) => setImageAt(idx, e.target.files?.[0] || null)}
                      />
                      <span className="launcher-upload-status">
                        {f
                          ? ok
                            ? `✅ ${f.name}`
                            : "⚠️ Debe ser PNG"
                          : "Sin archivo"}
                      </span>
                    </div>
                  );
                })}
              </div>

              <div className="launcher-actions">
                <button
                  type="button"
                  className="launcher-btn ghost"
                  onClick={() => setView("createChoice")}
                  disabled={busy}
                >
                  Cancelar
                </button>
                <button type="submit" className="launcher-btn" disabled={!canSubmit}>
                  {busy ? "Procesando…" : "Crear proyecto"}
                </button>
              </div>
            </form>
          </div>
        )}
      </main>

      {/* Overlay de carga (misma pantalla de generación que el Workspace) */}
      {busy && (
        <div className="overlay">
          <div className="ws-loader">
            <div className="ws-loader-box"></div>
            <div className="ws-loader-line"></div>
          </div>
          <div className="msg">{progress || "Procesando…"}</div>
        </div>
      )}
    </div>
  );
}
