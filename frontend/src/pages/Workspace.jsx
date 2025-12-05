// frontend/src/pages/Workspace.jsx
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { listProjects, createProject } from "../api/projects";
import { uploadDistributionPng } from "../api/assets";
import { requestPlanGeneration } from "../api/generation";
import { changePassword } from "../api/auth";
import ProfileModal from "../components/ProfileModal";

import "./workspace.css";

// Catálogo de habitaciones (mapeadas al dataset original)
const ROOM_CONFIG = [
  { key: "cocina", label: "Cocina", code: 29, basic: true }, // Kitchen
  { key: "bano", label: "Baño", code: 6, basic: true }, // Bath
  { key: "dormitorio", label: "Dormitorio", code: 7, basic: true }, // Bedroom
  { key: "sala", label: "Sala / Living", code: 31 }, // LivingRoom
  { key: "patio", label: "Patio / Exterior", code: 40 }, // Outdoor
];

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
  createForm,
  setCreateForm,
  onCreateProject,
  creating,
  assets,
  assetsLoading,
  activeAssetId,
  onSelectAsset,
}) {
  return (
    <aside className="ws-sidebar">
      <div className="ws-sidebar-header">
        <div>
          <div className="ws-sidebar-title">Proyectos</div>
          <div className="ws-sidebar-subtitle">
            Administra tus proyectos y planos generados.
          </div>
        </div>
      </div>

      <form className="ws-create" onSubmit={onCreateProject}>
        <input
          className="ws-input"
          placeholder="Nombre del proyecto"
          value={createForm.name}
          onChange={(e) =>
            setCreateForm((p) => ({ ...p, name: e.target.value }))
          }
          required
        />
        <input
          className="ws-input"
          placeholder="Cliente (opcional)"
          value={createForm.client}
          onChange={(e) =>
            setCreateForm((p) => ({ ...p, client: e.target.value }))
          }
        />
        <button className="ws-primary" type="submit" disabled={creating}>
          {creating ? "Creando..." : "+ Nuevo proyecto"}
        </button>
      </form>

      <div className="ws-sidebar-section">
        <div className="ws-sidebar-section-title">Lista de proyectos</div>
        {loading ? (
          <div className="ws-hint">Cargando…</div>
        ) : projects.length === 0 ? (
          <div className="ws-hint">Aún no tienes proyectos.</div>
        ) : (
          <div className="ws-list">
            {projects.map((p) => (
              <button
                key={p.id}
                type="button"
                className={`ws-proj ${selectedProject?.id === p.id ? "active" : ""
                  }`}
                onClick={() => onSelectProject(p)}
              >
                <span className="dot" />
                <div className="grow">
                  <div className="name">{p.name}</div>
                  {p.client && <div className="client">{p.client}</div>}
                </div>
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="ws-sidebar-section ws-sidebar-section--plans">
        <div className="ws-sidebar-section-title">Planos SVG del proyecto</div>
        {!selectedProject && (
          <div className="ws-hint">
            Selecciona un proyecto para ver sus planos generados.
          </div>
        )}
        {selectedProject && assetsLoading && (
          <div className="ws-hint">Cargando planos…</div>
        )}
        {selectedProject && !assetsLoading && assets.length === 0 && (
          <div className="ws-hint">
            Aún no hay planos SVG para este proyecto.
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
                    {asset.created_at.replace("T", " ").slice(0, 16)}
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
  const importFileRef = useRef(null);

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
  const [creating, setCreating] = useState(false);
  const [createForm, setCreateForm] = useState({ name: "", client: "" });
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [showProfileModal, setShowProfileModal] = useState(false);

  // Parámetros de generación
  const [m2, setM2] = useState("100");
  const [floors, setFloors] = useState("1");
  const [distributionFile, setDistributionFile] = useState(null);
  const [distributionPreview, setDistributionPreview] = useState(null);
  const [extraInstructions, setExtraInstructions] = useState("");

  // Entrada principal (12 puntos)
  const [entranceIndex, setEntranceIndex] = useState(null);

  // Habitaciones parametrizadas
  const [rooms, setRooms] = useState(() => {
    const initial = {};
    ROOM_CONFIG.forEach((cfg) => {
      initial[cfg.key] = cfg.basic ? 1 : 0; // básicas empiezan en 1
    });
    return initial;
  });
  const [roomWarning, setRoomWarning] = useState("");

  // Generación / resultados
  const [submitting, setSubmitting] = useState(false);
  const [msg, setMsg] = useState(null);
  const [genResult, setGenResult] = useState(null);
  const [currentSvg, setCurrentSvg] = useState("");
  const [previewUrl, setPreviewUrl] = useState(null);
  const [isImporting, setIsImporting] = useState(false);

  const [assets, setAssets] = useState([]);
  const [assetsLoading, setAssetsLoading] = useState(false);
  const [activeAssetId, setActiveAssetId] = useState("");
  const [exportingDxf, setExportingDxf] = useState(false);

  // === Cargar proyectos ======================================================
  useEffect(() => {
    (async () => {
      try {
        setProjLoading(true);
        const data = await listProjects();
        setProjects(data || []);
        if (!selectedProject && data?.length) setSelectedProject(data[0]);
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
  }, [selectedProject?.id]);

  // === Auto-visualizar resultado de generación ===============================
  useEffect(() => {
    (async () => {
      if (!genResult?.ok) return;

      const svgUrl = genResult?.svg_url ? absUrl(genResult.svg_url) : null;
      const imgUrl = genResult?.image_url ? absUrl(genResult.image_url) : null;

      if (svgUrl) {
        setPreviewUrl(svgUrl);
        try {
          const resp = await fetch(svgUrl, { credentials: "include" });
          if (resp.ok) {
            const raw = await resp.text();
            const safe = sanitizeSvgText(raw);
            if (safe) {
              setCurrentSvg(safe);
            }
          }
        } catch (e) {
          console.warn("No se pudo leer el SVG:", e);
        }
      } else if (imgUrl) {
        setCurrentSvg("");
        setPreviewUrl(imgUrl);
      }
    })();
  }, [genResult?.ok, genResult?.svg_url, genResult?.image_url]);

  // === Validaciones ==========================================================
  const size = useMemo(() => parseFloat(m2), [m2]);
  const floorsInt = useMemo(() => parseInt(floors, 10), [floors]);
  const m2Invalid = Number.isNaN(size) || size < 30 || size > 250;
  const floorsInvalid = Number.isNaN(floorsInt) || floorsInt < 1 || floorsInt > 2;

  const canGenerate = useMemo(() => {
    return (
      selectedProject &&
      !m2Invalid &&
      !floorsInvalid &&
      distributionFile &&
      distributionFile.type === "image/png" &&
      !!entranceIndex
    );
  }, [selectedProject, m2Invalid, floorsInt, distributionFile, entranceIndex]);

  const canEdit = !!currentSvg;

  // === Acciones ==============================================================

  async function handleCreateProject(e) {
    e.preventDefault();
    if (!createForm.name.trim()) return;
    try {
      setCreating(true);
      const p = await createProject({
        name: createForm.name.trim(),
        client: createForm.client.trim(),
      });
      setProjects((arr) => [p, ...arr]);
      setSelectedProject(p);
      setCreateForm({ name: "", client: "" });
      setMsg({ type: "ok", text: "Proyecto creado." });
    } catch (e) {
      setMsg({ type: "err", text: e.message });
    } finally {
      setCreating(false);
    }
  }

  function handleRoomChange(key, delta) {
    setRooms((prev) => {
      const cfg = ROOM_CONFIG.find((r) => r.key === key);
      if (!cfg) return prev;

      const next = { ...prev };
      const current = next[key] ?? 0;
      let value = current + delta;

      if (value < 0) value = 0;
      if (value > 10) value = 10; // límite razonable

      next[key] = value;

      if (cfg.basic && value === 0) {
        setRoomWarning(
          `Advertencia: dejar en 0 la ${cfg.label.toLowerCase()} es poco habitual para un plano.`
        );
      } else if (cfg.basic && value >= 1) {
        const allBasicsOk = ROOM_CONFIG.filter((r) => r.basic).every((r) => {
          if (r.key === key) return value >= 1;
          return (prev[r.key] ?? 0) >= 1;
        });
        if (allBasicsOk) setRoomWarning("");
      }

      return next;
    });
  }

  function handleDistributionChange(file) {
    if (!file) {
      setDistributionFile(null);
      setDistributionPreview(null);
      return;
    }

    setDistributionFile(file);
    setDistributionPreview(URL.createObjectURL(file));

    if (file.type !== "image/png") {
      setMsg({ type: "err", text: "La distribución debe ser un PNG." });
      return;
    }

    if (!selectedProject) {
      setMsg({
        type: "err",
        text: "Primero selecciona o crea un proyecto antes de subir la distribución.",
      });
      return;
    }

    if (m2Invalid || Number.isNaN(floorsInt)) {
      setMsg({
        type: "err",
        text: "Revisa los metros cuadrados y la cantidad de pisos antes de generar.",
      });
      return;
    }

    // Si no eligieron entrada, asumimos un punto frontal por defecto
    if (!entranceIndex) {
      setEntranceIndex(2);
    }
  }

  async function handleGenerate(e, options = {}) {
    e?.preventDefault?.();
    setMsg(null);
    setGenResult(null);
    setCurrentSvg("");
    setPreviewUrl(null);

    const file = options.file || distributionFile;

    try {
      if (!selectedProject) {
        throw new Error("Primero selecciona o crea un proyecto.");
      }
      if (!file) {
        throw new Error("Selecciona una imagen PNG de distribución.");
      }
      if (file.type !== "image/png") {
        throw new Error("La distribución debe ser un archivo PNG válido.");
      }
      if (m2Invalid) {
        throw new Error("El área debe estar entre 30 y 250 m².");
      }
      if (floorsInvalid) {
        throw new Error("La cantidad de pisos debe ser 1 o 2.");
      }
      if (!entranceIndex) {
        throw new Error("Selecciona el punto de entrada principal (1–12).");
      }

      setSubmitting(true);

      // 1) Subir PNG de distribución
      const asset = await uploadDistributionPng({
        file,
        project_id: selectedProject.id,
      });

      // 2) Llamar a generación con parámetros extendidos
      const params = {
        area_m2: size,
        floors: floorsInt,
        entrance_index: entranceIndex,
        rooms: ROOM_CONFIG.map((cfg) => ({
          key: cfg.key,
          label: cfg.label,
          code: cfg.code,
          count: rooms[cfg.key] ?? 0,
        })),
      };

      const description =
        "Generar plano automático a partir de la distribución y los parámetros seleccionados. " +
        (extraInstructions ? `Instrucciones extra: ${extraInstructions}` : "");

      const data = await requestPlanGeneration({
        project_id: selectedProject.id,
        text: description,
        params,
        distribution_asset_id: asset.id,
      });

      if (data?.ok) {
        const payload = {
          ...data,
          svg_url: data.svg_url ? absUrl(data.svg_url) : null,
          image_url: data.image_url ? absUrl(data.image_url) : null,
        };
        setGenResult(payload);

        if (payload.svg_asset_id) {
          setActiveAssetId(payload.svg_asset_id);
        }

        setMsg({
          type: "ok",
          text: payload.svg_url
            ? "Plano generado correctamente."
            : "Generación encolada correctamente.",
        });

        await fetchProjectAssets(selectedProject.id);
      } else {
        throw new Error(data?.error || "No se pudo generar el plano");
      }
    } catch (err) {
      const httpStatus = err?.response?.status;
      const backendMsg = err?.response?.data?.error;
      let pretty = backendMsg || err.message || "Error al generar";
      if (httpStatus === 402)
        pretty = "Se alcanzó el límite de facturación del proveedor.";
      if (httpStatus === 429)
        pretty = "Se excedió el límite de velocidad. Intenta más tarde.";
      setMsg({ type: "err", text: pretty });
    } finally {
      setSubmitting(false);
    }
  }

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

  // Importar PNG (vectorizar a SVG)
  async function handlePngImport(event) {
    const file = event.target.files?.[0];
    if (!file || !selectedProject) return;

    if (!file.name.toLowerCase().endsWith(".png")) {
      setMsg({ type: "err", text: "El archivo debe ser de tipo PNG." });
      return;
    }

    setMsg(null);
    setIsImporting(true);

    const formData = new FormData();
    formData.append("project_id", selectedProject.id);
    formData.append("plan_image", file);

    const csrfToken = getCsrfToken();
    if (!csrfToken) {
      setMsg({
        type: "err",
        text: "No se pudo encontrar el token de seguridad. Refresca la página.",
      });
      setIsImporting(false);
      return;
    }

    try {
      const response = await fetch("/api/generation/import/", {
        method: "POST",
        credentials: "include",
        headers: {
          "X-CSRFToken": csrfToken,
        },
        body: formData,
      });

      const result = await response.json();
      if (!response.ok || !result.ok) {
        throw new Error(result.error || `Error HTTP ${response.status}`);
      }
      setMsg({ type: "ok", text: "Plano importado y vectorizado con éxito." });
      await fetchProjectAssets(selectedProject.id);
    } catch (err) {
      setMsg({
        type: "err",
        text: err.message || "Ocurrió un error al importar.",
      });
    } finally {
      setIsImporting(false);
      event.target.value = null;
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
  return (
    <div className="ws">
      {/* Header */}
      <header className="ws-header">
        <div className="ws-header-left">
          {logo && <img src={logo} alt="PlanIA" className="ws-logo" />}
          <div className="ws-header-title">
            <h1>PlanIA Studio</h1>
            <p>Genera, edita y exporta planos arquitectónicos asistidos por IA.</p>
          </div>
        </div>
        <div className="ws-header-right">
          <button
            className="ws-pill"
            type="button"
            onClick={() => setSidebarCollapsed((c) => !c)}
          >
            {sidebarCollapsed ? "Mostrar proyectos" : "Ocultar proyectos"}
          </button>
          <div className={`ws-user-menu ${userMenuOpen ? "open" : ""}`}>
            <button
              className="ws-user-btn"
              onClick={() => setUserMenuOpen(!userMenuOpen)}
              onBlur={() => setTimeout(() => setUserMenuOpen(false), 200)}
            >
              {user.username}
            </button>
            <div className="ws-user-dd">
              <div className="ws-user-item">{user.email || "sin email"}</div>
              <button
                className="ws-user-item"
                onClick={() => { setShowProfileModal(true); setUserMenuOpen(false); }}
              >
                Perfil
              </button>
              <button className="ws-user-item danger" onClick={onLogout}>
                Cerrar sesión
              </button>
            </div>
          </div>
        </div>
      </header>

      {showProfileModal && (
        <ProfileModal
          user={user}
          onClose={() => setShowProfileModal(false)}
          onChangePassword={changePassword}
        />
      )}

      {/* Body */}
      <div
        className={`ws-body ${sidebarCollapsed ? "sidebar-collapsed" : ""}`}
      >
        <SidebarProjects
          projects={projects}
          loading={projLoading}
          selectedProject={selectedProject}
          onSelectProject={setSelectedProject}
          createForm={createForm}
          setCreateForm={setCreateForm}
          onCreateProject={handleCreateProject}
          creating={creating}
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
                      ? `Plano del proyecto: ${selectedProject.name}`
                      : "Vista previa del plano"}
                  </h4>
                  {selectedProject?.client && (
                    <span className="result-tag">
                      Cliente: {selectedProject.client}
                    </span>
                  )}
                </div>

                {currentSvg ? (
                  <div
                    className="svg-inline"
                    dangerouslySetInnerHTML={{ __html: currentSvg }}
                  />
                ) : (
                  <div className="svg-inline">
                    <img
                      src={previewUrl}
                      alt="Plano generado"
                      className="img-preview"
                    />
                  </div>
                )}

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
              <div className="ws-hint ws-hint-large">
                Selecciona un plano SVG en la barra lateral o genera uno nuevo
                usando los parámetros de la derecha.
              </div>
            )}
          </div>

          {msg && (
            <div className={`ws-alert ${msg.type === "err" ? "err" : "ok"}`}>
              {msg.text}
            </div>
          )}
        </section>

        {/* Panel derecho: Parámetros */}
        <aside className="ws-right">
          <h3>Parámetros de generación</h3>

          <label className="ws-lab">
            Metros cuadrados (m²) <small>(máx. 250)</small>
          </label>
          <input
            className={`ws-input ${m2Invalid ? "invalid" : ""}`}
            type="number"
            min="50"
            max="250"
            step="1"
            value={m2}
            onChange={(e) => setM2(e.target.value)}
            placeholder="100"
          />
          {m2Invalid && (
            <div className="ws-hint err">Ingresa un valor entre 10 y 1000.</div>
          )}

          <label className="ws-lab">Pisos</label>
          <select
            className="ws-input"
            value={floors}
            onChange={(e) => setFloors(e.target.value)}
          >
            <option value="1">1 piso</option>
            <option value="2">2 pisos</option>

          </select>

          <label className="ws-lab">Instrucciones extra</label>
          <textarea
            className="ws-input"
            rows={3}
            placeholder="Ej: Quiero una cocina grande, estilo moderno..."
            value={extraInstructions}
            onChange={(e) => setExtraInstructions(e.target.value)}
          />

          <label className="ws-lab">Cargar distribución (PNG)</label>
          <input
            className="ws-input file"
            type="file"
            accept="image/png"
            onChange={(e) =>
              handleDistributionChange(e.target.files?.[0] || null)
            }
          />
          {distributionFile && distributionFile.type !== "image/png" && (
            <div className="ws-hint err">Debe ser un archivo PNG.</div>
          )}

          {/* Selector de entrada principal */}
          <label className="ws-lab" style={{ marginTop: 10 }}>
            Entrada principal (12 puntos)
          </label>
          <div className="ws-entrance">
            <div
              className="ws-entrance-grid"
              style={
                distributionPreview
                  ? { backgroundImage: `url(${distributionPreview})` }
                  : {}
              }
            >
              {!distributionPreview && <div className="ws-entrance-rect" />}
              {Array.from({ length: 12 }).map((_, idx) => {
                const point = idx + 1;
                return (
                  <button
                    key={point}
                    type="button"
                    className={[
                      "ws-entrance-point",
                      `ws-entrance-point-${point}`,
                      entranceIndex === point ? "active" : "",
                    ]
                      .filter(Boolean)
                      .join(" ")}
                    onClick={() => setEntranceIndex(point)}
                  >
                    {point}
                  </button>
                );
              })}
            </div>
            <div className="ws-hint">
              {entranceIndex
                ? `Entrada principal seleccionada: punto ${entranceIndex}.`
                : "Haz clic en uno de los 12 puntos para indicar dónde está la puerta principal."}
            </div>
          </div>

          {/* Habitaciones */}
          <div className="ws-rooms-section">
            <label className="ws-lab">Habitaciones</label>
            <div className="ws-rooms-grid">
              {ROOM_CONFIG.map((cfg) => (
                <div key={cfg.key} className="ws-room-row">
                  <span className="ws-room-name">
                    {cfg.label}
                    {cfg.basic && <span className="ws-room-chip">básica</span>}
                  </span>
                  <div className="ws-room-counter">
                    <button
                      type="button"
                      onClick={() => handleRoomChange(cfg.key, -1)}
                    >
                      −
                    </button>
                    <span>{rooms[cfg.key] ?? 0}</span>
                    <button
                      type="button"
                      onClick={() => handleRoomChange(cfg.key, 1)}
                    >
                      +
                    </button>
                  </div>
                </div>
              ))}
            </div>
            {roomWarning && (
              <div className="ws-room-warning">{roomWarning}</div>
            )}
          </div>

          <button
            className="ws-primary ws-primary-full"
            disabled={!canGenerate || submitting}
            onClick={handleGenerate}
          >
            {submitting ? "Generando plano…" : "Generar plano con IA"}
          </button>

          <div className="ws-help-box">
            <p>
              <strong>Tips:</strong>
            </p>
            <ul>
              <li>
                Sube una distribución en PNG que represente el contorno del
                lote.
              </li>
              <li>Marca la entrada principal en uno de los 12 puntos.</li>
              <li>Ajusta la cantidad de habitaciones según el programa.</li>
            </ul>
          </div>
        </aside>
      </div>

      {/* Bottom bar */}
      <footer className="ws-bottom">
        <button
          className="ws-bottom-btn"
          disabled={!selectedProject || isImporting || exportingDxf}
          onClick={() => importFileRef.current?.click()}
          title="Importar un archivo PNG para vectorizar a SVG"
        >
          {isImporting ? "Importando…" : "⬆️ Importar plano (PNG)"}
        </button>

        <div className="ws-bottom-right-group">
          <button
            className="ws-bottom-btn"
            disabled={!canEdit || exportingDxf || isImporting}
            onClick={openEditorWithCurrent}
            title={
              canEdit
                ? "Abrir editor SVG con el plano actual"
                : "Genera o selecciona un SVG para editar"
            }
          >
            ✏️ Editar plano
          </button>

          <button
            className="ws-bottom-btn"
            disabled={
              !selectedProject || !activeAssetId || exportingDxf || isImporting
            }
            onClick={handleExportDXF}
            title={
              !selectedProject
                ? "Selecciona un proyecto primero"
                : !activeAssetId
                  ? "Selecciona un plano SVG desde la barra lateral"
                  : "Exportar el plano seleccionado a DXF"
            }
          >
            {exportingDxf ? "Exportando…" : "⬇️ Exportar a DXF"}
          </button>
        </div>

        <input
          ref={importFileRef}
          type="file"
          accept="image/png"
          onChange={handlePngImport}
          hidden
        />
      </footer>

      {(submitting || isImporting || exportingDxf) && (
        <div className="overlay">
          <div className="spinner" />
          <div className="msg">
            {submitting
              ? "Generando plano…"
              : isImporting
                ? "Vectorizando plano…"
                : "Exportando DXF…"}
          </div>
        </div>
      )}
    </div>
  );
}
