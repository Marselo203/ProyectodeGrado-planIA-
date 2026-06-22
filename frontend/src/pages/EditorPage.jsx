// frontend/src/pages/EditorPage.jsx
import { useMemo, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import SvgEditor from "./SvgEditor.jsx";
import AppHeader from "../components/AppHeader.jsx";
import { saveSvg } from "../api/assets";

export default function EditorPage({ user, onLogout, logo }) {
  const { projectId } = useParams();
  const { state } = useLocation();
  const navigate = useNavigate();
  const [saving, setSaving] = useState(false);

  const initialSvg = useMemo(() => state?.initialSvg || "", [state]);
  // Asset SVG que se está editando (para guardar SOBRE él).
  const svgAssetId = useMemo(() => state?.svgAssetId || null, [state]);

  async function handleSave(svgString) {
    if (!projectId) {
      alert("Selecciona un proyecto antes de guardar el SVG.");
      return;
    }
    try {
      setSaving(true);
      await saveSvg({ svg: svgString, project_id: projectId, asset_id: svgAssetId });
      navigate("/workspace", { replace: true, state: { selectProjectId: projectId } });
    } catch (e) {
      alert(e.message || "No se pudo guardar el SVG");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="editor-page">
      <AppHeader
        user={user}
        onLogout={onLogout}
        logo={logo}
        subtitle={projectId ? `Proyecto #${projectId}` : "Sin proyecto"}
        actions={
          <button onClick={() => navigate(-1)} className="ws-pill">
            ← Workspace
          </button>
        }
      />
      <div className="editor-page__body">
        <SvgEditor initialSvg={initialSvg} onSave={handleSave} saving={saving} />
      </div>
    </div>
  );
}
