// frontend/src/pages/GenerationForm.jsx
// Ventana con TODOS los parámetros de generación, explicados y detallados.
// Crea el proyecto, genera la distribución (rectángulo) y el plano.
import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";

import { createProject } from "../api/projects";
import { uploadDistributionPng } from "../api/assets";
import { requestPlanGeneration } from "../api/generation";

import "./workspace.css";

const ROOM_CONFIG = [
  { key: "cocina", label: "Cocina", code: 29, basic: true },
  { key: "bano", label: "Baño", code: 6, basic: true },
  { key: "dormitorio", label: "Dormitorio", code: 7, basic: true },
  { key: "sala", label: "Sala / Living", code: 31 },
  { key: "patio", label: "Patio / Exterior", code: 40 },
];

// Presets de forma del lote. El modelo SOLO admite cuadrados/rectángulos.
const SHAPE_PRESETS = [
  { key: "sq", label: "Cuadrado", w: 6, h: 6 },
  { key: "h", label: "Horizontal", w: 9, h: 5 },
  { key: "v", label: "Vertical", w: 5, h: 9 },
  { key: "wide", label: "Alargado", w: 11, h: 4 },
];

// Área permitida (el límite inferior empieza en 100 m²).
const AREA_MIN = 100;
const AREA_MAX = 250;
const MIN_ROOMS = 3;
const MODEL_MAX_ROOMS = 11;

// Badges de obligatorio / opcional
const Req = () => <span className="gen-badge req">obligatorio</span>;
const Opt = () => <span className="gen-badge opt">opcional</span>;

// Genera el PNG de distribución (rectángulo negro sobre fondo blanco) a partir
// del aspecto elegido. extract_polygon_coords (OpenCV) detecta su contorno.
function buildDistributionPng(aspectW, aspectH) {
  return new Promise((resolve) => {
    const SZ = 1024;
    const canvas = document.createElement("canvas");
    canvas.width = SZ;
    canvas.height = SZ;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, SZ, SZ);

    const margin = 110;
    const availW = SZ - margin * 2;
    const availH = SZ - margin * 2;
    const ar = aspectW / aspectH;
    let rw, rh;
    if (ar >= 1) {
      rw = availW; rh = availW / ar;
      if (rh > availH) { rh = availH; rw = availH * ar; }
    } else {
      rh = availH; rw = availH * ar;
      if (rw > availW) { rw = availW; rh = availW / ar; }
    }
    const x = (SZ - rw) / 2;
    const y = (SZ - rh) / 2;
    ctx.fillStyle = "#000000";
    ctx.fillRect(x, y, rw, rh);

    canvas.toBlob(
      (blob) => resolve(new File([blob], "distribucion.png", { type: "image/png" })),
      "image/png"
    );
  });
}

export default function GenerationForm({ onDone, onCancel }) {
  // Datos del proyecto
  const [name, setName] = useState("");
  const [client, setClient] = useState("");
  const [floors, setFloors] = useState(1);

  // Parámetros de generación
  const [m2, setM2] = useState("100");
  const [extraInstructions, setExtraInstructions] = useState("");

  // Distribución: forma rectangular (ancho/largo en unidades relativas)
  const [shapeW, setShapeW] = useState(6);
  const [shapeH, setShapeH] = useState(6);

  const [entranceIndex, setEntranceIndex] = useState(null);
  const [rooms, setRooms] = useState(() => {
    const initial = {};
    ROOM_CONFIG.forEach((cfg) => {
      initial[cfg.key] = cfg.basic ? 1 : 0;
    });
    return initial;
  });
  const [roomWarning, setRoomWarning] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [msg, setMsg] = useState(null);

  const size = useMemo(() => parseFloat(m2), [m2]);
  const m2Invalid = Number.isNaN(size) || size < AREA_MIN || size > AREA_MAX;

  // Validaciones en tiempo real de los campos obligatorios
  const nameInvalid = name.trim().length < 3;
  const entranceMissing = !entranceIndex;

  // Límite de habitaciones según el área (en tiempo real).
  const maxRooms = useMemo(() => {
    if (Number.isNaN(size) || size <= 0) return MIN_ROOMS;
    const a = Math.min(AREA_MAX, Math.max(AREA_MIN, size));
    const r = Math.round(
      MIN_ROOMS + ((a - AREA_MIN) / (AREA_MAX - AREA_MIN)) * (MODEL_MAX_ROOMS - MIN_ROOMS)
    );
    return Math.min(MODEL_MAX_ROOMS, Math.max(MIN_ROOMS, r));
  }, [size]);
  const totalRooms = useMemo(
    () => Object.values(rooms).reduce((a, b) => a + b, 0),
    [rooms]
  );
  const roomsAtLimit = totalRooms >= maxRooms;

  // Si el área baja y el total supera el nuevo límite, recorta automáticamente.
  useEffect(() => {
    setRooms((prev) => {
      let total = Object.values(prev).reduce((a, b) => a + b, 0);
      if (total <= maxRooms) return prev;
      const next = { ...prev };
      const order = [...ROOM_CONFIG].reverse();
      while (total > maxRooms) {
        const key =
          order.find((c) => !c.basic && next[c.key] > 0)?.key ||
          order.find((c) => c.basic && next[c.key] > 1)?.key ||
          order.find((c) => c.basic && next[c.key] > 0)?.key;
        if (!key) break;
        next[key] -= 1;
        total -= 1;
      }
      return next;
    });
  }, [maxRooms]);

  const canGenerate = !nameInvalid && !m2Invalid && !entranceMissing && !submitting;

  function setShape(w, h) {
    setShapeW(w);
    setShapeH(h);
    if (!entranceIndex) setEntranceIndex(2);
  }

  function handleRoomChange(key, delta) {
    setRooms((prev) => {
      const cfg = ROOM_CONFIG.find((r) => r.key === key);
      if (!cfg) return prev;
      const total = Object.values(prev).reduce((a, b) => a + b, 0);
      if (delta > 0 && total + 1 > maxRooms) {
        setRoomWarning(
          `Límite alcanzado: ${maxRooms} habitaciones para ${m2Invalid ? "el área indicada" : `${size} m²`}. Aumenta el área para añadir más.`
        );
        return prev;
      }
      let value = (prev[key] ?? 0) + delta;
      if (value < 0) value = 0;
      const next = { ...prev, [key]: value };
      if (cfg.basic && value === 0) {
        setRoomWarning(`Advertencia: dejar en 0 la ${cfg.label.toLowerCase()} es poco habitual para un plano.`);
      } else {
        setRoomWarning("");
      }
      return next;
    });
  }

  async function handleGenerate(e) {
    e.preventDefault();
    setMsg(null);

    try {
      if (nameInvalid) throw new Error("El nombre del proyecto debe tener al menos 3 caracteres.");
      if (m2Invalid) throw new Error(`El área debe estar entre ${AREA_MIN} y ${AREA_MAX} m².`);
      if (entranceMissing) throw new Error("Selecciona el punto de entrada principal (1–12).");

      setSubmitting(true);

      const totalFloors = Math.min(3, Math.max(1, parseInt(floors, 10) || 1));

      // 1) Crear el proyecto
      const project = await createProject({
        name: name.trim(),
        client: client.trim(),
        floors: totalFloors,
      });

      // 2) Generar la distribución (rectángulo) en el cliente y subirla
      const distFile = await buildDistributionPng(shapeW, shapeH);
      const asset = await uploadDistributionPng({ file: distFile, project_id: project.id });

      // 3) Generar UNA imagen (piso 1); el backend la replica en los pisos superiores
      const params = {
        area_m2: size,
        floors: totalFloors,
        floor: 1,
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
        project_id: project.id,
        text: description,
        params,
        distribution_asset_id: asset.id,
      });

      if (!data?.ok) throw new Error(data?.error || "No se pudo generar el plano");

      onDone?.(project.id);
    } catch (err) {
      const httpStatus = err?.response?.status;
      const backendMsg = err?.response?.data?.error;
      let pretty = backendMsg || err.message || "Error al generar";
      if (httpStatus === 402) pretty = "Se alcanzó el límite de facturación del proveedor.";
      if (httpStatus === 429) pretty = "Se excedió el límite de velocidad. Intenta más tarde.";
      setMsg({ type: "err", text: pretty });
      setSubmitting(false);
    }
  }

  // Aspecto del lote para la vista previa (% del contenedor)
  const ar = shapeW / shapeH;
  const lotW = ar >= 1 ? 92 : 92 * ar;
  const lotH = ar >= 1 ? 92 / ar : 92;

  return (
    <form className="genform" onSubmit={handleGenerate}>
      {msg && (
        <div className={`ws-alert ${msg.type === "err" ? "err" : "ok"}`}>
          <span className="ws-alert-icon">{msg.type === "err" ? "❌" : "✅"}</span>
          {msg.text}
        </div>
      )}

      <p className="gen-legend">
        Los campos marcados como <span className="gen-badge req">obligatorio</span> son necesarios para generar;
        los <span className="gen-badge opt">opcional</span> puedes dejarlos vacíos.
      </p>

      {/* ---- Datos del proyecto ---- */}
      <section className="gen-section">
        <h3 className="gen-h">📁 Datos del proyecto</h3>
        <div className="gen-grid-2">
          <div className="gen-field">
            <label>Nombre del proyecto <Req /></label>
            <input
              className={`ws-input ${nameInvalid ? "invalid" : ""}`}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Ej: Casa Familia Pérez"
              disabled={submitting}
            />
            {nameInvalid
              ? <div className="ws-hint err">⚠️ Mínimo 3 caracteres.</div>
              : <p className="gen-desc">Cómo identificarás este proyecto en tu lista.</p>}
          </div>
          <div className="gen-field">
            <label>Cliente <Opt /></label>
            <input
              className="ws-input"
              value={client}
              onChange={(e) => setClient(e.target.value)}
              placeholder="Ej: Juan Pérez"
              disabled={submitting}
            />
            <p className="gen-desc">Nombre del cliente o propietario. Puedes dejarlo en blanco.</p>
          </div>
        </div>
        <div className="gen-field">
          <label>Pisos del proyecto (hasta 3) <Req /></label>
          <select
            className="ws-input"
            value={floors}
            onChange={(e) => setFloors(parseInt(e.target.value, 10))}
            disabled={submitting}
          >
            <option value={1}>1 piso</option>
            <option value={2}>2 pisos</option>
            <option value={3}>3 pisos</option>
          </select>
          <p className="gen-desc">
            El plano se genera <strong>una sola vez</strong> y se <strong>replica</strong> en cada piso.
          </p>
        </div>
      </section>

      {/* ---- Parámetros del plano ---- */}
      <section className="gen-section">
        <h3 className="gen-h">⚙️ Parámetros del plano</h3>

        <div className="gen-field">
          <label>Área total (m²) <Req /></label>
          <input
            className={`ws-input ${m2Invalid ? "invalid" : ""}`}
            type="number"
            min={AREA_MIN}
            max={AREA_MAX}
            step="1"
            value={m2}
            onChange={(e) => setM2(e.target.value)}
            placeholder="100"
            disabled={submitting}
          />
          {m2Invalid
            ? <div className="ws-hint err">⚠️ El área debe estar entre {AREA_MIN} y {AREA_MAX} m².</div>
            : <p className="gen-desc">Superficie aproximada del lote. Entre <strong>{AREA_MIN} y {AREA_MAX} m²</strong>; condiciona el tamaño y la proporción de los ambientes.</p>}
        </div>

        <div className="gen-field">
          <label>Instrucciones extra <Opt /></label>
          <textarea
            className="ws-input"
            rows={2}
            placeholder="Ej: Cocina grande, estilo moderno, garaje doble..."
            value={extraInstructions}
            onChange={(e) => setExtraInstructions(e.target.value)}
            disabled={submitting}
          />
          <p className="gen-desc">Indicaciones adicionales en lenguaje natural para la IA.</p>
        </div>
      </section>

      {/* ---- Distribución y entrada ---- */}
      <section className="gen-section">
        <h3 className="gen-h">📐 Distribución del lote <Req /></h3>
        <p className="gen-desc">
          El modelo trabaja con <strong>lotes cuadrados o rectangulares</strong>. Elige una forma
          predefinida y ajústala con los controles según tu gusto.
        </p>

        <div className="gen-shapes">
          {SHAPE_PRESETS.map((p) => {
            const active = shapeW === p.w && shapeH === p.h;
            const pAr = p.w / p.h;
            const pw = pAr >= 1 ? 34 : 34 * pAr;
            const ph = pAr >= 1 ? 34 / pAr : 34;
            return (
              <button
                key={p.key}
                type="button"
                className={`gen-shape ${active ? "active" : ""}`}
                onClick={() => setShape(p.w, p.h)}
                disabled={submitting}
                title={p.label}
              >
                <span className="gen-shape-icon">
                  <span style={{ width: `${pw}px`, height: `${ph}px` }} />
                </span>
                {p.label}
              </button>
            );
          })}
        </div>

        <div className="gen-grid-2" style={{ marginTop: 12 }}>
          <div className="gen-field">
            <label>Ancho del lote: {shapeW}</label>
            <input
              type="range" min="2" max="14" step="1" value={shapeW}
              onChange={(e) => { setShapeW(parseInt(e.target.value, 10)); if (!entranceIndex) setEntranceIndex(2); }}
              disabled={submitting}
            />
          </div>
          <div className="gen-field">
            <label>Largo del lote: {shapeH}</label>
            <input
              type="range" min="2" max="14" step="1" value={shapeH}
              onChange={(e) => { setShapeH(parseInt(e.target.value, 10)); if (!entranceIndex) setEntranceIndex(2); }}
              disabled={submitting}
            />
          </div>
        </div>

        <label className="gen-sublabel">Entrada principal <Req /></label>
        <p className="gen-desc">
          Haz clic en uno de los 12 puntos del borde para indicar dónde estará la <strong>puerta principal</strong>.
        </p>
        <div className="ws-entrance">
          <div className={`ws-entrance-grid ${entranceMissing ? "missing" : ""}`}>
            {/* Lote rectangular según el aspecto elegido */}
            <div
              className="gen-lot"
              style={{ width: `${lotW}%`, height: `${lotH}%` }}
            />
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
                  ].filter(Boolean).join(" ")}
                  onClick={() => setEntranceIndex(point)}
                >
                  {point}
                </button>
              );
            })}
          </div>
          <div className={`ws-hint ${entranceMissing ? "err" : ""}`}>
            {entranceIndex
              ? `🚪 Entrada en punto ${entranceIndex}`
              : "⚠️ Selecciona un punto para ubicar la puerta principal."}
          </div>
        </div>
      </section>

      {/* ---- Habitaciones ---- */}
      <section className="gen-section">
        <h3 className="gen-h">🛏️ Habitaciones <Opt /></h3>
        <p className="gen-desc">
          Define cuántos ambientes de cada tipo deseas. Las marcadas como <strong>req</strong> (cocina, baño y
          dormitorio) son recomendadas. El máximo se calcula según el área: hasta
          <strong> {MODEL_MAX_ROOMS} habitaciones</strong> en {AREA_MAX} m² y un mínimo de {MIN_ROOMS}.
        </p>

        <div className="gen-rooms-meter">
          <span>Total: <strong>{totalRooms}</strong> / {maxRooms} habitaciones</span>
          <span className="gen-rooms-basis">{m2Invalid ? `Ajusta el área (${AREA_MIN}–${AREA_MAX} m²)` : `según ${size} m²`}</span>
          <div className="gen-rooms-bar">
            <div className="gen-rooms-bar-fill" style={{ width: `${Math.min(100, (totalRooms / maxRooms) * 100)}%` }} />
          </div>
        </div>

        <div className="ws-rooms-grid">
          {ROOM_CONFIG.map((cfg) => (
            <div key={cfg.key} className="ws-room-row">
              <span className="ws-room-name">
                {cfg.label}
                {cfg.basic && <span className="ws-room-chip">req</span>}
              </span>
              <div className="ws-room-counter">
                <button type="button" onClick={() => handleRoomChange(cfg.key, -1)} disabled={submitting || (rooms[cfg.key] ?? 0) === 0}>−</button>
                <span>{rooms[cfg.key] ?? 0}</span>
                <button type="button" onClick={() => handleRoomChange(cfg.key, 1)} disabled={submitting || roomsAtLimit} title={roomsAtLimit ? `Límite de ${maxRooms} habitaciones para esta área` : "Añadir"}>+</button>
              </div>
            </div>
          ))}
        </div>
        {roomWarning && <div className="ws-room-warning">⚠️ {roomWarning}</div>}
      </section>

      <div className="gen-actions">
        <button type="button" className="launcher-btn ghost" onClick={onCancel} disabled={submitting}>
          Cancelar
        </button>
        <button type="submit" className="launcher-btn" disabled={!canGenerate}>
          {submitting ? "Generando…" : "🚀 Generar plano"}
        </button>
      </div>

      {/* El overlay se monta vía portal en <body> para cubrir toda la pantalla:
          .launcher-panel tiene backdrop-filter, lo que lo convierte en bloque
          contenedor de los elementos position:fixed y atraparía el overlay
          dentro del formulario en lugar de cubrir la página completa. */}
      {submitting &&
        createPortal(
          <div className="overlay">
            <div className="ws-loader">
              <div className="ws-loader-box"></div>
              <div className="ws-loader-line"></div>
            </div>
            <div className="msg">Generando plano inteligente…</div>
          </div>,
          document.body
        )}
    </form>
  );
}
