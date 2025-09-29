// src/App.jsx
import { useRef, useState } from "react";
import { analyzePlan } from "./api";
import "./styles.css";

export default function App() {
  const [collapsed, setCollapsed] = useState(false);
  const [preview, setPreview] = useState("");      // imagen subida (local)
  const [resultUrl, setResultUrl] = useState("");  // overlay servido por Django
  const [counts, setCounts] = useState({});
  const [loading, setLoading] = useState(false);
  const [planName, setPlanName] = useState("");
  const inputRef = useRef(null);

  const onPick = () => inputRef.current?.click();

  const onFileChange = (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    const url = URL.createObjectURL(f);
    setPreview(url);
  };

  const onAnalyze = async () => {
    const f = inputRef.current?.files?.[0];
    if (!f) return alert("Selecciona un plano primero");
    try {
      setLoading(true);
      setResultUrl("");
      const data = await analyzePlan(f, planName.trim());
      setResultUrl(data.result_image_url);
      setCounts(data.counts || {});
    } catch (err) {
      console.error(err);
      alert("Error analizando el plano");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="app-shell">
      {/* TOPBAR */}
      <header className="topbar">
        <div className="brand">
          <img src="https://dummyimage.com/60x34/ffffff/3c7078&text=planIA" alt="logo"/>
          <span>planIA</span>
        </div>
        <div className="top-actions">
          <button className="btn">Cerrar Sesión</button>
          <button className="btn" style={{background:"#ffffff22", color:"#fff"}}>Perfil</button>
        </div>
      </header>

      {/* MAIN */}
      <main className="main">
        {/* SIDEBAR */}
        <aside className={`sidebar ${collapsed ? "collapsed": ""}`}>
          <div className="side-header">
            <strong>Menú</strong>
            <button className="hamburger" onClick={()=>setCollapsed(v=>!v)}>
              {collapsed ? "☰" : "⮜"}
            </button>
          </div>
          <div className="menu">
            <button className="active">📁 <span>Proyectos</span></button>
            <button>🏷️ <span>Proyecto 1</span></button>
            <button>🏷️ <span>Proyecto 2</span></button>
            <button>➕ <span>Nuevo proyecto</span></button>
          </div>
        </aside>

        {/* WORK AREA */}
        <section className="canvas-card">
          <input
            ref={inputRef}
            type="file"
            accept="image/*"
            style={{ display: "none" }}
            onChange={onFileChange}
          />

          <input
            className="prompt"
            placeholder="Detalla lo que quieres hacer…"
          />

          <div className="image-wrap">
            {resultUrl ? (
              <img src={resultUrl} alt="resultado" />
            ) : preview ? (
              <img src={preview} alt="previsualización" />
            ) : (
              <div style={{color:"#5c6f73"}}>Sube un plano para comenzar</div>
            )}
          </div>

          <div className="controls">
            <button className="btn" onClick={onPick}>Importar Plano</button>
            <button className="btn" onClick={onAnalyze} disabled={loading}>
              {loading ? "Analizando…" : "Analizar (ML)"}
            </button>
            <button className="btn" disabled>Editar</button>
          </div>

          {Object.keys(counts).length > 0 && (
            <div style={{display:"flex", gap:16, flexWrap:"wrap", marginTop:8}}>
              {Object.entries(counts).map(([k,v])=>(
                <div key={k} style={{background:"#fff", padding:"8px 12px", borderRadius:10, boxShadow:"var(--shadow)"}}>
                  <strong>{k}</strong>: {v}
                </div>
              ))}
            </div>
          )}
        </section>

        {/* RIGHT PANEL */}
        <aside className="right">
          <div className="field">
            <label>Nombre del plano</label>
            <input type="text" placeholder="Plano A-101" value={planName} onChange={e=>setPlanName(e.target.value)} />
          </div>
          <div className="field">
            <label>Metros cuadrados (m²)</label>
            <input type="text" placeholder="100"/>
          </div>
          <div className="field">
            <label>Pisos</label>
            <input type="text" placeholder="1–10"/>
          </div>
          <div className="field">
            <label>Cargar distribución</label>
            <input type="text" placeholder="PNG / CAD"/>
          </div>
          <div style={{marginTop:12, display:"flex", gap:8, flexWrap:"wrap"}}>
            <button className="btn">Generar Modelo 3D</button>
            <button className="btn">Ver Modelos 3D</button>
          </div>
        </aside>
      </main>

      {/* FOOTER */}
      <footer className="footer">
        <div>© {new Date().getFullYear()} planIA</div>
        <div style={{display:"flex", gap:10}}>
          <button className="btn">Importar Plano</button>
          <button className="btn">Generar Modelo 3D</button>
          <button className="btn">Modelos 3D</button>
        </div>
      </footer>
    </div>
  );
}
