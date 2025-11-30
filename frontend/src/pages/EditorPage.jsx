// frontend/src/pages/EditorPage.jsx
import { useMemo, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import SvgEditor from "./SvgEditor.jsx";                  // mueves el editor aquí
import { uploadSvg } from "../api/assets";                // ya existe
// Si te falla el path de import, ajústalo según tu árbol real.

export default function EditorPage() {
  const { projectId } = useParams();
  const { state } = useLocation();                        // para recibir initialSvg opcional
  const navigate = useNavigate();
  const [saving, setSaving] = useState(false);

  const initialSvg = useMemo(() => state?.initialSvg || "", [state]);

  async function handleSave(svgString) {
    if (!projectId) {
      alert("Selecciona un proyecto antes de guardar el SVG.");
      return;
    }
    try {
      setSaving(true);
      const file = new File([svgString], `plano-${Date.now()}.svg`, { type: "image/svg+xml" });
      await uploadSvg(file, projectId);
      // Tras guardar, regresamos al workspace
      navigate("/", { replace: true });
    } catch (e) {
      alert(e.message || "No se pudo guardar el SVG");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="editor-page">
      <div className="editor-page__topbar">
        <button onClick={() => navigate(-1)} className="btn">← Volver</button>
        <b style={{ marginLeft: 12 }}>Editor de Planos (SVG)</b>
        <div style={{ flex: 1 }} />
        {/* Si tu editor necesita un botón de guardar arriba, puedes añadirlo aquí */}
      </div>
      <div className="editor-page__body">
        <SvgEditor initialSvg={initialSvg} onSave={handleSave} saving={saving} />
      </div>
    </div>
  );
}
