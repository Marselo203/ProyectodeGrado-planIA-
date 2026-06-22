// frontend/src/pages/Workspace.jsx
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useLocation } from "react-router-dom";

import { listProjects } from "../api/projects";
import AppHeader from "../components/AppHeader";

import "./workspace.css";

function getCsrfToken() {
  const csrfCookie = document.cookie
    .split(";")
    .find((c) => c.trim().startsWith("csrftoken="));
  return csrfCookie ? csrfCookie.split("=")[1] : null;
}

function SidebarProjects({
  projects,
  loading,
  selectedProject,
  onSelectProject,
  onNewProject,
  assets,
  assetsLoading,
  activeAssetId,
  onSelectAsset,
}) {
  return (
    <aside className="ws-sidebar">
      <div className="ws-sidebar-header">
        <div>
          <div className="ws-sidebar-title">
            <span className="ws-sidebar-title-icon">📁</span> Proyectos
          </div>
          <div className="ws-sidebar-subtitle">
            Selecciona un proyecto y un plano.
          </div>
        </div>
        <button
          type="button"
          className="ws-new-btn"
          onClick={onNewProject}
          title="Crear un nuevo proyecto desde la pantalla de inicio"
        >
          ＋ Nuevo
        </button>
      </div>

      <div className="ws-sidebar-section">
        <div className="ws-sidebar-section-title">
          📋 Mis proyectos
          {projects.length > 0 && <span className="ws-count">{projects.length}</span>}
        </div>
        {loading ? (
          <div className="ws-hint">Cargando…</div>
        ) : projects.length === 0 ? (
          <div className="ws-hint">
            Aún no tienes proyectos. Créalos desde 🏠 Inicio.
          </div>
        ) : (
          <div className="ws-list">
            {projects.map((p) => (
              <button
                key={p.id}
                type="button"
                className={`ws-proj ${selectedProject?.id === p.id ? "active" : ""
                  }`}
                onClick={() => onSelectProject(p)}
                title={`Proyecto: ${p.name}${p.client ? ` — Cliente: ${p.client}` : ""}`}
              >
                <span className="ws-proj-avatar">
                  {(p.name || "P").charAt(0).toUpperCase()}
                </span>
                <div className="grow">
                  <div className="name">{p.name}</div>
                  <div className="client">
                    {p.client ? `👤 ${p.client}` : "Sin cliente"}
                    {p.floors ? ` · 🏢 ${p.floors} piso${p.floors > 1 ? "s" : ""}` : ""}
                  </div>
                </div>
                {selectedProject?.id === p.id && <span className="ws-proj-check">✓</span>}
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="ws-sidebar-section ws-sidebar-section--plans">
        <div className="ws-sidebar-section-title">
          🗺️ Planos del proyecto
          {selectedProject && assets.length > 0 && <span className="ws-count">{assets.length}</span>}
        </div>
        {!selectedProject && (
          <div className="ws-hint">
            Selecciona un proyecto para ver sus planos.
          </div>
        )}
        {selectedProject && assetsLoading && (
          <div className="ws-hint">Cargando planos…</div>
        )}
        {selectedProject && !assetsLoading && assets.length === 0 && (
          <div className="ws-hint">
            Este proyecto aún no tiene planos. Crea uno desde la pantalla de inicio.
          </div>
        )}
        {selectedProject && !assetsLoading && assets.length > 0 && (
          <div className="ws-plan-list">
            {assets.map((asset, index) => (
              <button
                key={asset.id}
                type="button"
                className={`ws-plan-item ${activeAssetId === asset.id ? "active" : ""
                  }`}
                onClick={() => onSelectAsset(asset.id)}
                title={asset.metadata?.name || asset.path}
              >
                <div className="ws-plan-main">
                  <span className="ws-plan-kind">
                    {asset.kind === "svg" ? "SVG" : "PNG"}
                  </span>
                  <span className="ws-plan-name">
                    {asset.metadata?.name ||
                      `Plano ${assets.length - index}` ||
                      asset.path}
                  </span>
                </div>
                {asset.created_at && (
                  <div className="ws-plan-meta">
                    📅 {asset.created_at.replace("T", " ").slice(0, 16)}
                  </div>
                )}
              </button>
            ))}
          </div>
        )}
      </div>
    </aside>
  );
}

export default function Workspace({ user, onLogout, logo }) {
  const navigate = useNavigate();
  const location = useLocation();

  // === URL helpers ===========================================================
  const BACKEND_ORIGIN = (
    import.meta.env.VITE_BACKEND_ORIGIN || "http://localhost:8000"
  ).replace(/\/+$/, "");

  const absUrl = (u) => {
    if (!u) return null;
    if (/^https?:\/\//i.test(u)) return u;
    const p = String(u).startsWith("/") ? u : `/${u}`;
    return `${BACKEND_ORIGIN}${p}`;
  };

  const mediaUrlFromPath = (path) => {
    if (!path) return null;
    if (/^https?:\/\//i.test(path)) return path;
    const clean = String(path).replace(/^\/+/, "");
    return absUrl(`/media/${clean}`);
  };

  // Sanitizador rápido de SVG usado en preview/editor
  function sanitizeSvgText(svgText) {
    try {
      const parser = new DOMParser();
      const doc = parser.parseFromString(svgText, "image/svg+xml");
      if (doc.querySelector("parsererror")) return null;

      doc.querySelectorAll("script").forEach((n) => n.remove());
      doc.querySelectorAll("*").forEach((el) => {
        [...el.attributes].forEach((a) => {
          if (/^on/i.test(a.name)) el.removeAttribute(a.name);
        });
      });

      const svg = doc.documentElement;
      svg.setAttribute("width", "100%");
      svg.setAttribute("height", "100%");
      if (!svg.getAttribute("viewBox")) {
        const w = parseFloat(svg.getAttribute("width")) || 1600;
        const h = parseFloat(svg.getAttribute("height")) || 1000;
        svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
      }

      return new XMLSerializer().serializeToString(svg);
    } catch {
      return null;
    }
  }

  // === Estado general ========================================================
  const [projects, setProjects] = useState([]);
  const [projLoading, setProjLoading] = useState(true);
  const [selectedProject, setSelectedProject] = useState(null);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);

  const [msg, setMsg] = useState(null);
  const [genResult, setGenResult] = useState(null);
  const [currentSvg, setCurrentSvg] = useState("");
  const [previewUrl, setPreviewUrl] = useState(null);

  const [assets, setAssets] = useState([]);
  const [assetsLoading, setAssetsLoading] = useState(false);
  const [activeAssetId, setActiveAssetId] = useState("");
  const [exportingDxf, setExportingDxf] = useState(false);

  // === Lienzo: zoom + paneo ==================================================
  const canvasRef = useRef(null);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const dragRef = useRef(null);

  const clampZoom = (z) => Math.min(6, Math.max(0.2, z));
  const resetView = useCallback(() => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  }, []);

  // Reinicia la vista cuando cambia el plano mostrado
  useEffect(() => {
    resetView();
  }, [currentSvg, previewUrl, resetView]);

  // Zoom con rueda (listener no pasivo para poder prevenir el scroll)
  useEffect(() => {
    const el = canvasRef.current;
    if (!el) return;
    const onWheel = (e) => {
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.12 : 0.89;
      setZoom((z) => clampZoom(z * factor));
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [currentSvg, previewUrl]);

  function onCanvasMouseDown(e) {
    dragRef.current = { sx: e.clientX, sy: e.clientY, px: pan.x, py: pan.y };
  }
  function onCanvasMouseMove(e) {
    if (!dragRef.current) return;
    setPan({
      x: dragRef.current.px + (e.clientX - dragRef.current.sx),
      y: dragRef.current.py + (e.clientY - dragRef.current.sy),
    });
  }
  function endDrag() {
    dragRef.current = null;
  }

  // === Cargar proyectos ======================================================
  useEffect(() => {
    (async () => {
      try {
        setProjLoading(true);
        const data = await listProjects();
        setProjects(data || []);
        // Si venimos de "crear proyecto", seleccionamos ese proyecto.
        const wanted = location.state?.selectProjectId;
        const found = wanted && data?.find((p) => p.id === wanted);
        if (found) setSelectedProject(found);
        else if (!selectedProject && data?.length) setSelectedProject(data[0]);
      } catch (e) {
        console.error(e);
      } finally {
        setProjLoading(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // === Cargar assets (solo SVG) =============================================
  async function fetchProjectAssets(projectId) {
    if (!projectId) return;
    setAssetsLoading(true);
    try {
      const resp = await fetch(`/api/assets/list/?project_id=${projectId}`, {
        credentials: "include",
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      const norm = Array.isArray(data) ? data : [];

      const svgAssets = norm.filter((a) => a.kind === "svg");
      svgAssets.sort((a, b) =>
        String(b.created_at || "").localeCompare(String(a.created_at || ""))
      );

      setAssets(svgAssets);

      if (svgAssets.findIndex((x) => x.id === activeAssetId) === -1) {
        setActiveAssetId("");
        setCurrentSvg("");
        setPreviewUrl(null);
      }
    } catch (e) {
      console.error(e);
      setAssets([]);
    } finally {
      setAssetsLoading(false);
    }
  }

  useEffect(() => {
    if (selectedProject?.id) {
      fetchProjectAssets(selectedProject.id);
    } else {
      setAssets([]);
      setCurrentSvg("");
      setPreviewUrl(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedProject?.id]);

  // === Validaciones / flags ==================================================
  const canEdit = !!currentSvg;

  // === Acciones ==============================================================
  function openEditorWithCurrent() {
    if (!selectedProject || !currentSvg) return;
    navigate(`/projects/${selectedProject.id}/editor`, {
      state: {
        initialSvg: currentSvg,
        svgUrl: previewUrl || null,
        planId: genResult?.plan_id || null,
        svgAssetId: genResult?.svg_asset_id || activeAssetId || null,
      },
    });
  }

  // Mostrar un asset SVG en el preview
  async function handleShowAsset(assetId) {
    const asset = assets.find((a) => a.id === assetId);
    if (!asset) return;

    setActiveAssetId(assetId);
    const url = mediaUrlFromPath(asset.path);
    setPreviewUrl(url);
    try {
      const resp = await fetch(url, { credentials: "include" });
      if (resp.ok) {
        const raw = await resp.text();
        const safe = sanitizeSvgText(raw);
        if (safe) {
          setCurrentSvg(safe);
          setGenResult({
            ok: true,
            svg_url: url,
            svg_asset_id: asset.id,
            plan_id: null,
          });
          setMsg({ type: "ok", text: `Plano cargado.` });
        } else throw new Error("El SVG no se pudo sanitizar.");
      } else throw new Error("No se pudo cargar el SVG del servidor.");
    } catch (e) {
      setCurrentSvg("");
      setMsg({ type: "err", text: e.message });
    }
  }

  // Exportar a DXF el plano SVG seleccionado
  async function handleExportDXF() {
    if (!selectedProject) {
      setMsg({ type: "err", text: "Selecciona un proyecto primero." });
      return;
    }
    if (!activeAssetId) {
      setMsg({
        type: "err",
        text: "Selecciona un plano SVG desde la barra lateral para exportar.",
      });
      return;
    }

    const csrfToken = getCsrfToken();
    if (!csrfToken) {
      setMsg({
        type: "err",
        text: "No se encontró el token de seguridad. Refresca la página.",
      });
      return;
    }

    setExportingDxf(true);
    setMsg(null);

    try {
      const resp = await fetch("/api/dxf/export/", {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
        },
        body: JSON.stringify({ asset_id: activeAssetId }),
      });

      if (!resp.ok) {
        let detail = `Error HTTP ${resp.status}`;
        try {
          const dataErr = await resp.json();
          if (dataErr?.error) detail = dataErr.error;
        } catch { }
        throw new Error(detail);
      }

      const contentType = resp.headers.get("content-type") || "";

      if (contentType.includes("application/json")) {
        const data = await resp.json();
        if (!data?.ok || !data?.dxf_url) {
          throw new Error(data?.error || "No se recibió URL de descarga de DXF.");
        }
        const downloadUrl = absUrl(data.dxf_url);
        const a = document.createElement("a");
        a.href = downloadUrl;
        a.download = data.filename || `plano-${activeAssetId}.dxf`;
        document.body.appendChild(a);
        a.click();
        a.remove();
      } else {
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");

        const asset = assets.find((a) => a.id === activeAssetId);
        const baseName =
          asset?.original_name || asset?.filename || `plano-${activeAssetId}`;
        const safeBase = baseName.replace(/\.[^.]+$/, "");

        a.href = url;
        a.download = `${safeBase}.dxf`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
      }

      setMsg({ type: "ok", text: "DXF exportado correctamente." });
    } catch (err) {
      setMsg({
        type: "err",
        text: err.message || "Ocurrió un error al exportar a DXF.",
      });
    } finally {
      setExportingDxf(false);
    }
  }

  // === Render ================================================================
  const transformStyle = {
    transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
  };

  return (
    <div className="ws">
      {/* Header consistente con configuración */}
      <AppHeader
        user={user}
        onLogout={onLogout}
        logo={logo}
        subtitle="Visualiza, edita y exporta tus planos arquitectónicos"
        actions={
          <>
            <button
              className="ws-pill"
              type="button"
              onClick={() => navigate("/")}
              title="Volver a la pantalla de inicio"
            >
              🏠 Inicio
            </button>
            <button
              className="ws-pill"
              type="button"
              onClick={() => setSidebarCollapsed((c) => !c)}
              title={sidebarCollapsed ? "Mostrar panel de proyectos y planos" : "Ocultar panel lateral para más espacio"}
            >
              {sidebarCollapsed ? "📂 Proyectos" : "◀ Ocultar"}
            </button>
          </>
        }
      />

      {/* Body */}
      <div className={`ws-body ${sidebarCollapsed ? "sidebar-collapsed" : ""}`}>
        <SidebarProjects
          projects={projects}
          loading={projLoading}
          selectedProject={selectedProject}
          onSelectProject={setSelectedProject}
          onNewProject={() => navigate("/")}
          assets={assets}
          assetsLoading={assetsLoading}
          activeAssetId={activeAssetId}
          onSelectAsset={handleShowAsset}
        />

        {/* Centro */}
        <section className="ws-center">
          <div className="ws-chat-body">
            {currentSvg || previewUrl ? (
              <div className="result-panel">
                <div className="result-head">
                  <h4>
                    {selectedProject
                      ? `📐 ${selectedProject.name}`
                      : "Vista previa del plano"}
                  </h4>
                  {selectedProject?.client && (
                    <span className="result-tag">
                      👤 {selectedProject.client}
                    </span>
                  )}
                </div>

                <div
                  className={`ws-canvas ${dragRef.current ? "dragging" : ""}`}
                  ref={canvasRef}
                  onMouseDown={onCanvasMouseDown}
                  onMouseMove={onCanvasMouseMove}
                  onMouseUp={endDrag}
                  onMouseLeave={endDrag}
                  onDoubleClick={resetView}
                  title="Arrastra para mover · rueda para zoom · doble clic para reiniciar"
                >
                  {currentSvg ? (
                    <div
                      className="ws-canvas-inner"
                      style={transformStyle}
                      dangerouslySetInnerHTML={{ __html: currentSvg }}
                    />
                  ) : (
                    <div className="ws-canvas-inner" style={transformStyle}>
                      <img src={previewUrl} alt="Plano generado" />
                    </div>
                  )}

                  <div className="ws-zoom-controls">
                    <button
                      type="button"
                      className="ws-zoom-btn"
                      onClick={() => setZoom((z) => clampZoom(z * 0.89))}
                      title="Alejar"
                    >
                      −
                    </button>
                    <span className="ws-zoom-level">{Math.round(zoom * 100)}%</span>
                    <button
                      type="button"
                      className="ws-zoom-btn"
                      onClick={() => setZoom((z) => clampZoom(z * 1.12))}
                      title="Acercar"
                    >
                      +
                    </button>
                    <button
                      type="button"
                      className="ws-zoom-btn"
                      onClick={resetView}
                      title="Reiniciar vista"
                    >
                      ⤢
                    </button>
                  </div>
                </div>

                <div className="actions">
                  {previewUrl &&
                    typeof previewUrl === "string" &&
                    previewUrl.toLowerCase().includes(".svg") && (
                      <a className="btn-outline" href={previewUrl} download>
                        ⬇️ Descargar SVG
                      </a>
                    )}
                  {genResult?.image_url && (
                    <a
                      className="btn-outline"
                      href={genResult.image_url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      🖼️ Ver imagen base
                    </a>
                  )}
                </div>
              </div>
            ) : (
              <div className="ws-empty-state">
                <div className="ws-empty-icon">🏠</div>
                <h3 className="ws-empty-title">Sin plano seleccionado</h3>
                <p className="ws-empty-desc">
                  Selecciona un plano de este proyecto en la barra lateral para visualizarlo,
                  o crea uno nuevo desde la pantalla de inicio.
                </p>
                <ol className="ws-empty-steps">
                  <li><span className="ws-step-num">1</span> Selecciona un proyecto</li>
                  <li><span className="ws-step-num">2</span> Elige un plano de la lista</li>
                  <li><span className="ws-step-num">3</span> Visualízalo (zoom y paneo)</li>
                  <li><span className="ws-step-num">4</span> Edítalo o expórtalo a DXF</li>
                </ol>
              </div>
            )}
          </div>

          {msg && (
            <div className={`ws-alert ${msg.type === "err" ? "err" : "ok"}`}>
              <span className="ws-alert-icon">{msg.type === "err" ? "❌" : "✅"}</span>
              {msg.text}
            </div>
          )}
        </section>
      </div>

      {/* Bottom bar */}
      <footer className="ws-bottom">
        <button
          className="ws-bottom-btn"
          disabled={!canEdit || exportingDxf}
          onClick={openEditorWithCurrent}
          title={
            canEdit
              ? "Abrir editor SVG con el plano actual"
              : "Selecciona un plano SVG para editar"
          }
        >
          <span className="ws-bottom-btn-label">✏️ Editar plano</span>
          <span className="ws-bottom-btn-desc">Abrir editor SVG interactivo</span>
        </button>

        <button
          className="ws-bottom-btn"
          disabled={!selectedProject || !activeAssetId || exportingDxf}
          onClick={handleExportDXF}
          title={
            !selectedProject
              ? "Selecciona un proyecto primero"
              : !activeAssetId
                ? "Selecciona un plano SVG desde la barra lateral"
                : "Exportar el plano seleccionado a DXF"
          }
        >
          <span className="ws-bottom-btn-label">{exportingDxf ? "⏳ Exportando…" : "⬇️ Exportar DXF"}</span>
          <span className="ws-bottom-btn-desc">Descargar para AutoCAD</span>
        </button>
      </footer>

      {exportingDxf && (
        <div className="overlay">
          <div className="ws-loader">
            <div className="ws-loader-box"></div>
            <div className="ws-loader-line"></div>
          </div>
          <div className="msg">Exportando modelo DXF…</div>
        </div>
      )}
    </div>
  );
}
