// frontend/src/pages/SvgEditor.jsx
import React, { useEffect, useMemo, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import ComponentPalette from "./ComponentPalette.jsx";
import "./svg-editor.css";

/**
 * Editor SVG para planos arquitectónicos (Versión Completa)
 * - Movimiento, escalado y rotación de elementos
 * - Importación mejorada de SVGs genéricos
 * - Panel de componentes arquitectónicos
 * - Snapping y grid
 */

// =================== Utilidades ===================
function sanitizeSvgDocument(doc) {
  doc.querySelectorAll("script").forEach((n) => n.remove());
  doc.querySelectorAll("*").forEach((el) => {
    [...el.attributes].forEach((a) => {
      if (/^on/i.test(a.name)) el.removeAttribute(a.name);
    });
  });
  return doc;
}

function namespaceAndSerialize(doc, prefix) {
  const idMap = new Map();
  doc.querySelectorAll("[id]").forEach((el) => {
    const oldId = el.getAttribute("id");
    const newId = `${prefix}-${oldId}`;
    idMap.set(oldId, newId);
    el.setAttribute("id", newId);
  });

  const ATTRS = [
    "fill",
    "stroke",
    "filter",
    "clip-path",
    "mask",
    "marker-start",
    "marker-mid",
    "marker-end",
    "href",
    "xlink:href",
  ];
  doc.querySelectorAll("*").forEach((el) => {
    ATTRS.forEach((name) => {
      const val = el.getAttribute(name);
      if (!val) return;
      let v = val.replace(/url\(#([^)]+)\)/g, (_, id) =>
        idMap.has(id) ? `url(#${idMap.get(id)})` : `url(#${id})`
      );
      v = v.replace(/^#([^)]+)$/g, (_, id) =>
        idMap.has(id) ? `#${idMap.get(id)}` : `#${id}`
      );
      el.setAttribute(name, v);
    });
  });

  doc.querySelectorAll("style").forEach((st) => {
    let css = st.textContent || "";
    idMap.forEach((newId, oldId) => {
      css = css.replace(new RegExp(`#${oldId}\\b`, "g"), `#${newId}`);
      css = css.replace(new RegExp(`url\\(#${oldId}\\)`, "g"), `url(#${newId})`);
    });
    st.textContent = css;
  });

  const svg = doc.documentElement;
  const defsNodes = [...svg.querySelectorAll(":scope > defs, :scope > style")];
  const defsHtml = defsNodes.map((n) => n.outerHTML).join("\n");
  defsNodes.forEach((n) => n.remove());

  const innerHtml = svg.innerHTML;
  return { defs: defsHtml, inner: innerHtml };
}

const UID = () => Math.random().toString(36).slice(2, 9);
const clamp = (v, min, max) => Math.max(min, Math.min(max, v));
const snap = (v, step) => Math.round(v / step) * step;
const distance = (p1, p2) => Math.sqrt((p1.x - p2.x) ** 2 + (p1.y - p2.y) ** 2);

// =================== Mediciones Arquitectónicas ===================
// Convención: 1 unidad SVG = 1 cm
const CM_PER_M = 100;
const pxToM = (v) => (v / CM_PER_M).toFixed(2);
const segmentLength = (x1, y1, x2, y2) => Math.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2);
const segmentLengthM = (x1, y1, x2, y2) => pxToM(segmentLength(x1, y1, x2, y2));

function wallTotalLength(points) {
  let total = 0;
  for (let i = 0; i < points.length - 2; i += 2) {
    total += segmentLength(points[i], points[i + 1], points[i + 2], points[i + 3]);
  }
  return total;
}

function polygonArea(points) {
  // Shoelace formula — returns area in cm², convert display to m²
  let area = 0;
  const n = points.length / 2;
  for (let i = 0; i < n; i++) {
    const j = (i + 1) % n;
    area += points[i * 2] * points[j * 2 + 1];
    area -= points[j * 2] * points[i * 2 + 1];
  }
  return Math.abs(area) / 2;
}

const polygonAreaM2 = (points) => (polygonArea(points) / (CM_PER_M * CM_PER_M)).toFixed(2);

// Dimension label positioning for a wall segment
function dimLabelPos(x1, y1, x2, y2, offset = 12) {
  const mx = (x1 + x2) / 2;
  const my = (y1 + y2) / 2;
  const dx = x2 - x1;
  const dy = y2 - y1;
  const len = Math.sqrt(dx * dx + dy * dy);
  if (len === 0) return { x: mx, y: my, angle: 0 };
  // Perpendicular offset
  const nx = -dy / len * offset;
  const ny = dx / len * offset;
  // Angle in degrees
  let angle = Math.atan2(dy, dx) * (180 / Math.PI);
  // Keep text readable (not upside down)
  if (angle > 90 || angle < -90) angle += 180;
  return { x: mx + nx, y: my + ny, angle };
}

function useKeyDown(handler) {
  useEffect(() => {
    const fn = (e) => handler(e);
    window.addEventListener("keydown", fn);
    return () => window.removeEventListener("keydown", fn);
  }, [handler]);
}

const TOOLS = {
  SELECT: "select",
  PAN: "pan",
  WALL: "wall",
  FLOOR: "floor",
  DOOR: "door",
  WINDOW: "window",
  STAIRS: "stairs",
  ERASE: "erase",
};

const DEFAULTS = {
  grid: 10,
  wallThickness: 15,
  doorWidth: 90,
  doorSwing: 90,
  windowWidth: 120,
  windowHeight: 100,
  snapDistance: 20,
};

// Colores consistentes con el modelo (backend/plans/plania_ml)
const DOOR_COLOR = "#b15928";   // café (Puerta)
const WINDOW_COLOR = "#8dd3c7"; // verde agua (Ventana)
const STAIR_FILL = "#c2a878";   // madera clara (Escalera)
const STAIR_LINE = "#7a5c2e";   // madera oscura

// Categorías de habitación con su etiqueta ES y color, idénticas a las que
// genera plania_ml (ARCH_ROOM_COLORS / SUBTYPE_TO_ES en export_predictions.py).
const ROOM_CATEGORIES = [
  { subtype: "Kitchen", es: "Cocina", color: "#8dd3c7" },
  { subtype: "LivingRoom", es: "Sala de Estar", color: "#fdb462" },
  { subtype: "Bedroom", es: "Dormitorio", color: "#fccde5" },
  { subtype: "Bath", es: "Baño", color: "#80b1d3" },
  { subtype: "Entry", es: "Entrada", color: "#b3de69" },
  { subtype: "Storage", es: "Almacén", color: "#d9d9d9" },
  { subtype: "Garage", es: "Garaje", color: "#bc80bd" },
  { subtype: "Outdoor", es: "Exterior", color: "#ccebc5" },
  { subtype: "Undefined", es: "Indefinido", color: "#9e9e9e" },
];
// Subtipo a partir de una clase CSS "Space Bedroom" -> "Bedroom"
const subtypeFromClass = (cls) => (cls || "").replace("Space", "").trim();

// =================== Editor Principal ===================
export default function SvgEditor({ initialSvg, onSave, saving }) {
  const location = useLocation();

  // --- Estados ---
  const [tool, setTool] = useState(TOOLS.SELECT);
  const [gridSize, setGridSize] = useState(DEFAULTS.grid);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [isPanning, setIsPanning] = useState(false);
  const [propsSideOpen, setPropsSideOpen] = useState(true);

  const svgRef = useRef(null);
  const stageRef = useRef(null);

  // Escena
  const [walls, setWalls] = useState([]);
  const [floors, setFloors] = useState([]);
  const [openings, setOpenings] = useState([]);
  const [furn, setFurn] = useState([]);
  const [genericElements, setGenericElements] = useState([]);
  const [selected, setSelected] = useState(null);

  const [draftWall, setDraftWall] = useState(null);
  const [draftFloor, setDraftFloor] = useState(null);
  const [snapPoint, setSnapPoint] = useState(null);
  const [hoveredForDelete, setHoveredForDelete] = useState(null);

  // Historia (Undo/Redo)
  const [history, setHistory] = useState({ past: [], future: [] });

  const saveHistory = () => {
    setHistory((prev) => ({
      past: [
        ...prev.past,
        {
          walls,
          floors,
          openings,
          furn,
          genericElements,
        },
      ],
      future: [],
    }));
  };

  const undo = () => {
    setHistory((prev) => {
      if (prev.past.length === 0) return prev;
      const newPast = [...prev.past];
      const previousState = newPast.pop();

      setWalls(previousState.walls);
      setFloors(previousState.floors || []);
      setOpenings(previousState.openings);
      setFurn(previousState.furn);
      setGenericElements(previousState.genericElements);
      setSelected(null);

      return {
        past: newPast,
        future: [
          {
            walls,
            floors,
            openings,
            furn,
            genericElements,
          },
          ...prev.future,
        ],
      };
    });
  };

  const redo = () => {
    setHistory((prev) => {
      if (prev.future.length === 0) return prev;
      const newFuture = [...prev.future];
      const nextState = newFuture.shift();

      setWalls(nextState.walls);
      setFloors(nextState.floors || []);
      setOpenings(nextState.openings);
      setFurn(nextState.furn);
      setGenericElements(nextState.genericElements);
      setSelected(null);

      return {
        past: [
          ...prev.past,
          {
            walls,
            floors,
            openings,
            furn,
            genericElements,
          },
        ],
        future: newFuture,
      };
    });
  };

  // Transformación activa
  const [transformMode, setTransformMode] = useState(null); // 'move', 'scale', 'rotate'
  const [transformHandle, setTransformHandle] = useState(null); // 'n', 's', 'e', 'w', 'ne', 'nw', 'se', 'sw', 'rotate'

  // SVG importado / inicial
  const [rawSvgInner, setRawSvgInner] = useState("");
  const [rawSvgDefs, setRawSvgDefs] = useState("");
  const [showRaw, setShowRaw] = useState(false);
  const [rawScale, setRawScale] = useState(1);
  const [rawOpacity, setRawOpacity] = useState(0.3);
  // Tamaño/viewBox del SVG original (para preservar el formato al guardar)
  const [svgSize, setSvgSize] = useState({ width: 1600, height: 1000, viewBox: "0 0 1600 1000" });

  // Toast
  const [toast, setToast] = useState(null);
  const toastTimer = useRef(null);
  const showToast = (t) => {
    if (toastTimer.current) clearTimeout(toastTimer.current);
    setToast(t);
    toastTimer.current = setTimeout(() => setToast(null), 3000);
  };
  useEffect(() => () => toastTimer.current && clearTimeout(toastTimer.current), []);

  // Welcome overlay
  const [showWelcome, setShowWelcome] = useState(true);

  // Cursor coordinates for status display
  const [cursorCoords, setCursorCoords] = useState({ x: 0, y: 0 });

  // Mouse position in SVG coords for live preview
  const [mousePos, setMousePos] = useState({ x: 0, y: 0 });

  // Active tool status messages
  const toolStatusMap = {
    [TOOLS.SELECT]: "Seleccionar — Clic para elegir, arrastra para mover",
    [TOOLS.PAN]: "Pan — Arrastra para mover la vista",
    [TOOLS.WALL]: "Muro — Clic para agregar puntos, doble-clic para terminar",
    [TOOLS.FLOOR]: "Suelo — Clic para agregar vértices, doble-clic para cerrar polígono",
    [TOOLS.DOOR]: "Puerta — Clic en el canvas para colocar",
    [TOOLS.WINDOW]: "Ventana — Clic en el canvas para colocar",
    [TOOLS.STAIRS]: "Escalera — Clic en el canvas para colocar",
    [TOOLS.ERASE]: "Borrar — Clic sobre un elemento para eliminarlo",
  };

  // Cargar SVG inicial
  useEffect(() => {
    if (initialSvg) {
      handleSvgTextImport(initialSvg, true);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialSvg]);

  // Función para centrar la vista con salvaguardas
  const centerView = (elements) => {
    if (!elements || elements.length === 0) return;
    let minX = Infinity,
      minY = Infinity,
      maxX = -Infinity,
      maxY = -Infinity;

    elements.forEach((el) => {
      const bbox = el.bbox;
      if (!bbox || typeof bbox.x === "undefined") return;
      minX = Math.min(minX, bbox.x);
      minY = Math.min(minY, bbox.y);
      maxX = Math.max(maxX, bbox.x + bbox.width);
      maxY = Math.max(maxY, bbox.y + bbox.height);
    });

    if (minX === Infinity) return;

    const contentWidth = maxX - minX;
    const contentHeight = maxY - minY;
    const svg = svgRef.current;
    if (!svg) return;

    const svgWidth = svg.clientWidth;
    const svgHeight = svg.clientHeight;

    // Salvaguarda para evitar zoom infinito
    if (contentWidth === 0 || contentHeight === 0) {
      const newPanX = svgWidth / 2 - minX * zoom;
      const newPanY = svgHeight / 2 - minY * zoom;
      setPan({ x: newPanX, y: newPanY });
      return;
    }

    const scaleX = svgWidth / contentWidth;
    const scaleY = svgHeight / contentHeight;
    const newZoom = Math.min(scaleX, scaleY) * 0.8;

    const newPanX = svgWidth / 2 - (minX + contentWidth / 2) * newZoom;
    const newPanY = svgHeight / 2 - (minY + contentHeight / 2) * newZoom;

    if (isFinite(newZoom) && isFinite(newPanX) && isFinite(newPanY)) {
      setZoom(newZoom);
      setPan({ x: newPanX, y: newPanY });
    }
  };

  // Objeto seleccionado
  const sceneGroupTransform = `translate(${pan.x}, ${pan.y}) scale(${zoom})`;
  const selObj = useMemo(() => {
    if (!selected) return null;
    const findFn = (arr) => arr.find((item) => item.id === selected.id);
    if (selected.kind === "wall") return findFn(walls);
    if (selected.kind === "floor") return findFn(floors);
    if (selected.kind === "opening") return findFn(openings);
    if (selected.kind === "furn") return findFn(furn);
    if (selected.kind === "generic") return findFn(genericElements);
    return null;
  }, [selected, walls, floors, openings, furn, genericElements]);

  // Atajos de teclado
  useKeyDown((e) => {
    if (e.target.matches("input, select, textarea")) return;

    if (e.key === "Delete" || e.key === "Backspace") {
      if (!selected) return;
      saveHistory();
      if (selected.kind === "wall") setWalls((a) => a.filter((w) => w.id !== selected.id));
      if (selected.kind === "floor") setFloors((a) => a.filter((f) => f.id !== selected.id));
      if (selected.kind === "opening") setOpenings((a) => a.filter((o) => o.id !== selected.id));
      if (selected.kind === "furn") setFurn((a) => a.filter((f) => f.id !== selected.id));
      if (selected.kind === "generic") setGenericElements((a) => a.filter((g) => g.id !== selected.id));
      setSelected(null);
    }
    // Undo / Redo
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      e.preventDefault();
      if (e.shiftKey) redo();
      else undo();
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
      e.preventDefault();
      redo();
    }

    if (e.key.toLowerCase() === "s") setTool(TOOLS.SELECT);
    if (e.key.toLowerCase() === "w") setTool(TOOLS.WALL);
    if (e.key.toLowerCase() === "d") setTool(TOOLS.DOOR);
    if (e.key.toLowerCase() === "v") setTool(TOOLS.WINDOW);
    if (e.key.toLowerCase() === "t") setTool(TOOLS.STAIRS);
    if (e.key.toLowerCase() === "e") setTool(TOOLS.ERASE);
    if (e.key === " ") setIsPanning(true);
    if (e.key.toLowerCase() === "h") setPropsSideOpen((p) => !p);
    if (e.key === "+" || e.key === "=") setZoom((z) => clamp(z * 1.2, 0.1, 10));
    if (e.key === "-") setZoom((z) => clamp(z / 1.2, 0.1, 10));
    if (e.key === "Escape") {
      setDraftWall(null);
      setDraftFloor(null);
      setSelected(null);
      setTransformMode(null);
      setTool(TOOLS.SELECT);
    }
  });

  useEffect(() => {
    const up = (e) => {
      if (e.key === " ") setIsPanning(false);
    };
    window.addEventListener("keyup", up);
    return () => window.removeEventListener("keyup", up);
  }, []);

  // Geometría y snapping
  const svgPoint = (evt) => {
    const svg = svgRef.current;
    if (!svg) return { x: 0, y: 0 };
    const pt = svg.createSVGPoint();
    pt.x = evt.clientX;
    pt.y = evt.clientY;
    const g = svg.getScreenCTM().inverse();
    const p = pt.matrixTransform(g);
    return { x: (p.x - pan.x) / zoom, y: (p.y - pan.y) / zoom };
  };

  const findSnapPoint = (p, currentWallPoints = []) => {
    setSnapPoint(null);
    for (const wall of walls) {
      for (let i = 0; i < wall.points.length; i += 2) {
        const wallPoint = { x: wall.points[i], y: wall.points[i + 1] };
        if (distance(p, wallPoint) < DEFAULTS.snapDistance / zoom) {
          setSnapPoint(wallPoint);
          return wallPoint;
        }
      }
    }
    if (currentWallPoints.length >= 4) {
      const startPoint = { x: currentWallPoints[0], y: currentWallPoints[1] };
      if (distance(p, startPoint) < DEFAULTS.snapDistance / zoom) {
        setSnapPoint(startPoint);
        return startPoint;
      }
    }
    return { x: snap(p.x, gridSize), y: snap(p.y, gridSize) };
  };

  // Wheel & Touch
  useEffect(() => {
    const el = stageRef.current;
    if (!el) return;

    const onWheel = (e) => {
      e.preventDefault();
      const delta = e.deltaY < 0 ? 1.15 : 0.85;
      setZoom((z) => clamp(z * delta, 0.1, 10));
    };

    const touchState = { cur: null };

    const onTouchStart = (e) => {
      e.preventDefault();
      const t = e.touches[0];
      if (!t) return;
      if (tool === TOOLS.PAN || isPanning) {
        touchState.cur = { x: t.clientX, y: t.clientY, pan0: { ...pan } };
      } else if ((tool === TOOLS.WALL && draftWall) || (tool === TOOLS.FLOOR && draftFloor)) {
        const p = svgPoint({ clientX: t.clientX, clientY: t.clientY });
        findSnapPoint(p, tool === TOOLS.WALL ? draftWall.points : draftFloor.points);
      }
    };

    const onTouchMove = (e) => {
      e.preventDefault();
      const t = e.touches[0];
      if (!t) return;
      if (touchState.cur) {
        const dx = t.clientX - touchState.cur.x;
        const dy = t.clientY - touchState.cur.y;
        setPan({ x: touchState.cur.pan0.x + dx, y: touchState.cur.pan0.y + dy });
      } else if ((tool === TOOLS.WALL && draftWall) || (tool === TOOLS.FLOOR && draftFloor)) {
        const p = svgPoint({ clientX: t.clientX, clientY: t.clientY });
        findSnapPoint(p, tool === TOOLS.WALL ? draftWall.points : draftFloor.points);
      }
    };

    const onTouchEnd = (e) => {
      e.preventDefault();
      touchState.cur = null;
    };

    el.addEventListener("wheel", onWheel, { passive: false });
    el.addEventListener("touchstart", onTouchStart, { passive: false });
    el.addEventListener("touchmove", onTouchMove, { passive: false });
    el.addEventListener("touchend", onTouchEnd, { passive: false });

    return () => {
      el.removeEventListener("wheel", onWheel);
      el.removeEventListener("touchstart", onTouchStart);
      el.removeEventListener("touchmove", onTouchMove);
      el.removeEventListener("touchend", onTouchEnd);
    };
  }, [tool, isPanning, pan, draftWall, draftFloor, gridSize, zoom]);

  // =========================================================
  // LÓGICA MEJORADA DE TRANSFORMACIÓN (MOVER, ESCALAR, ROTAR)
  // =========================================================
  const [panStart, setPanStart] = useState(null);
  const transformState = useRef(null);

  // Helper para encontrar cualquier elemento por kind e id
  const findElement = (kind, id) => {
    if (kind === "wall") return walls.find((item) => item.id === id);
    if (kind === "floor") return floors.find((item) => item.id === id);
    if (kind === "opening") return openings.find((item) => item.id === id);
    if (kind === "furn") return furn.find((item) => item.id === id);
    if (kind === "generic") return genericElements.find((item) => item.id === id);
    return null;
  };

  // Función segura para números
  const safeNumber = (num) => (typeof num === "number" && !isNaN(num) ? num : 0);

  // Iniciar movimiento
  const startMove = (kind, id, e) => {
    if (tool !== TOOLS.SELECT) return;
    e.stopPropagation();
    const p = svgPoint(e);

    const el = findElement(kind, id);
    if (!el) return;

    saveHistory();

    transformState.current = {
      type: "move",
      kind,
      id,
      startPoint: p,
      initialX: safeNumber(el.x),
      initialY: safeNumber(el.y),
      initialTransformX: safeNumber(el.transform_x),
      initialTransformY: safeNumber(el.transform_y),
      initialPoints: el.points ? [...el.points] : null,
    };
    setSelected({ kind, id });
    setTransformMode("move");
  };

  // Iniciar escalado
  const startScale = (kind, id, handle, e) => {
    if (tool !== TOOLS.SELECT) return;
    e.stopPropagation();
    const p = svgPoint(e);

    const el = findElement(kind, id);
    if (!el) return;

    saveHistory();

    transformState.current = {
      type: "scale",
      kind,
      id,
      handle,
      startPoint: p,
      initialWidth: safeNumber(el.w),
      initialHeight: safeNumber(el.h),
      initialX: safeNumber(el.x),
      initialY: safeNumber(el.y),
    };
    setSelected({ kind, id });
    setTransformMode("scale");
    setTransformHandle(handle);
  };

  // Iniciar rotación
  const startRotate = (kind, id, e) => {
    if (tool !== TOOLS.SELECT) return;
    e.stopPropagation();
    const p = svgPoint(e);

    const el = findElement(kind, id);
    if (!el) return;

    saveHistory();

    // Calcular ángulo inicial
    const centerX = el.x || 0;
    const centerY = el.y || 0;
    const startAngle = Math.atan2(p.y - centerY, p.x - centerX);

    transformState.current = {
      type: "rotate",
      kind,
      id,
      startPoint: p,
      startAngle,
      initialRot: safeNumber(el.rot) || 0,
      centerX,
      centerY,
    };
    setSelected({ kind, id });
    setTransformMode("rotate");
  };

  // Arrastrar un vértice de un suelo/escalera para redimensionarlo o reformarlo
  const startFloorVertexDrag = (floorId, vertexIdx, e) => {
    if (tool !== TOOLS.SELECT) return;
    e.stopPropagation();
    saveHistory();
    const startP = svgPoint(e);
    const floor = floors.find((f) => f.id === floorId);
    if (!floor) return;
    const origX = floor.points[vertexIdx];
    const origY = floor.points[vertexIdx + 1];
    const onMove = (ev) => {
      const pt = svgPoint(ev);
      const dx = pt.x - startP.x;
      const dy = pt.y - startP.y;
      setFloors((arr) => arr.map((fl) => {
        if (fl.id !== floorId) return fl;
        const newPts = [...fl.points];
        newPts[vertexIdx] = snap(origX + dx, gridSize);
        newPts[vertexIdx + 1] = snap(origY + dy, gridSize);
        return { ...fl, points: newPts };
      }));
    };
    const onUp = () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const onMouseDown = (e) => {
    // Si el clic es en un elemento interactivo, dejamos que su propio onMouseDown lo maneje
    if (e.target.closest('[data-interactive="true"]')) return;

    const p = svgPoint(e);
    if (tool === TOOLS.PAN || isPanning) {
      setPanStart({ x: e.clientX, y: e.clientY, pan0: { ...pan } });
      return;
    }

    if (tool === TOOLS.ERASE) {
      if (hoveredForDelete) {
        const { kind, id } = hoveredForDelete;
        saveHistory();
        if (kind === "wall") setWalls((a) => a.filter((i) => i.id !== id));
        if (kind === "floor") setFloors((a) => a.filter((i) => i.id !== id));
        if (kind === "opening") setOpenings((a) => a.filter((i) => i.id !== id));
        if (kind === "furn") setFurn((a) => a.filter((i) => i.id !== id));
        if (kind === "generic") setGenericElements((a) => a.filter((i) => i.id !== id));
        setHoveredForDelete(null);
      }
      return;
    }

    if (tool === TOOLS.WALL) {
      const snapP = findSnapPoint(p, draftWall?.points || []);
      if (!draftWall) {
        setDraftWall({
          id: UID(),
          points: [snapP.x, snapP.y],
          thickness: DEFAULTS.wallThickness,
          className: "",
        });
      } else {
        setDraftWall((dw) => ({ ...dw, points: [...dw.points, snapP.x, snapP.y] }));
      }
      return;
    }

    if (tool === TOOLS.FLOOR) {
      const snapP = findSnapPoint(p, draftFloor?.points || []);
      if (!draftFloor) {
        setDraftFloor({
          id: UID(),
          points: [snapP.x, snapP.y],
          label: "Suelo",
          color: "#eeeeee",
          className: "",
        });
      } else {
        setDraftFloor((df) => ({ ...df, points: [...df.points, snapP.x, snapP.y] }));
      }
      return;
    }

    // Escaleras: bloque rectangular con la misma clase/categoría del modelo
    if (tool === TOOLS.STAIRS) {
      const sw = 200, sh = 120;
      const x0 = snap(p.x - sw / 2, gridSize);
      const y0 = snap(p.y - sh / 2, gridSize);
      const item = {
        id: UID(),
        type: "stairs",
        points: [x0, y0, x0 + sw, y0, x0 + sw, y0 + sh, x0, y0 + sh],
        label: "Escalera",
        color: STAIR_FILL,
        className: "Stairs Standard",
      };
      saveHistory();
      setFloors((arr) => [...arr, item]);
      setSelected({ kind: "floor", id: item.id });
      setTool(TOOLS.SELECT);
      return;
    }

    // Colocables
    const placeableTools = {
      [TOOLS.DOOR]: () => ({
        id: UID(),
        type: "door",
        x: p.x,
        y: p.y,
        w: DEFAULTS.doorWidth,
        h: DEFAULTS.doorWidth / 2,
        rot: 0,
        swing: DEFAULTS.doorSwing,
        className: "Door Single",
      }),
      [TOOLS.WINDOW]: () => ({
        id: UID(),
        type: "window",
        x: p.x,
        y: p.y,
        w: DEFAULTS.windowWidth,
        h: DEFAULTS.windowHeight / 10,
        rot: 0,
        className: "Window Fixed",
      }),
    };
    if (placeableTools[tool]) {
      const item = placeableTools[tool]();
      item.x = snap(item.x, gridSize);
      item.y = snap(item.y, gridSize);
      saveHistory();
      setOpenings((arr) => [...arr, item]);
      setSelected({ kind: "opening", id: item.id });
      setTool(TOOLS.SELECT);
    }

    // Al hacer clic en el lienzo, deseleccionamos todo
    setSelected(null);
    setTransformMode(null);
  };

  const onMouseMove = (e) => {
    if ((tool === TOOLS.PAN || isPanning) && panStart) {
      const dx = e.clientX - panStart.x;
      const dy = e.clientY - panStart.y;
      setPan({ x: panStart.pan0.x + dx, y: panStart.pan0.y + dy });
      return;
    }

    if (tool === TOOLS.WALL && draftWall) {
      const p = svgPoint(e);
      findSnapPoint(p, draftWall.points);
    }

    if (tool === TOOLS.FLOOR && draftFloor) {
      const p = svgPoint(e);
      findSnapPoint(p, draftFloor.points);
    }

    // Lógica de transformación
    if (transformState.current) {
      const p = svgPoint(e);
      const dx = p.x - transformState.current.startPoint.x;
      const dy = p.y - transformState.current.startPoint.y;

      const { type, kind, id } = transformState.current;

      if (type === "move") {
        const { initialX, initialY, initialTransformX, initialTransformY, initialPoints } = transformState.current;

        const updater = (item) => {
          if (item.id !== id) return item;
          if (kind === "opening" || kind === "furn") {
            return {
              ...item,
              x: safeNumber(initialX + dx),
              y: safeNumber(initialY + dy),
            };
          }
          if (kind === "generic") {
            const newX = safeNumber(initialTransformX + dx);
            const newY = safeNumber(initialTransformY + dy);
            return {
              ...item,
              transform_x: newX,
              transform_y: newY,
              transform: `translate(${newX}, ${newY})`,
            };
          }
          if (kind === "floor" && initialPoints) {
            return { ...item, points: initialPoints.map((v, i) => (i % 2 === 0 ? v + dx : v + dy)) };
          }
          return item;
        };

        if (kind === "opening") setOpenings((arr) => arr.map(updater));
        if (kind === "furn") setFurn((arr) => arr.map(updater));
        if (kind === "generic") setGenericElements((arr) => arr.map(updater));
        if (kind === "floor") setFloors((arr) => arr.map(updater));
      } else if (type === "scale") {
        const { handle, initialWidth, initialHeight, initialX, initialY } = transformState.current;

        const MIN_SIZE = 10; // Tamaño mínimo

        const updater = (item) => {
          if (item.id !== id) return item;

          let newWidth = initialWidth;
          let newHeight = initialHeight;
          let newX = initialX;
          let newY = initialY;

          switch (handle) {
            case "e": // Este
              newWidth = Math.max(MIN_SIZE, initialWidth + dx);
              break;
            case "w": // Oeste
              newWidth = Math.max(MIN_SIZE, initialWidth - dx);
              newX = initialX + dx;
              break;
            case "n": // Norte
              newHeight = Math.max(MIN_SIZE, initialHeight - dy);
              newY = initialY + dy;
              break;
            case "s": // Sur
              newHeight = Math.max(MIN_SIZE, initialHeight + dy);
              break;
            case "ne": // Noreste
              newWidth = Math.max(MIN_SIZE, initialWidth + dx);
              newHeight = Math.max(MIN_SIZE, initialHeight - dy);
              newY = initialY + dy;
              break;
            case "nw": // Noroeste
              newWidth = Math.max(MIN_SIZE, initialWidth - dx);
              newHeight = Math.max(MIN_SIZE, initialHeight - dy);
              newX = initialX + dx;
              newY = initialY + dy;
              break;
            case "se": // Sureste
              newWidth = Math.max(MIN_SIZE, initialWidth + dx);
              newHeight = Math.max(MIN_SIZE, initialHeight + dy);
              break;
            case "sw": // Suroeste
              newWidth = Math.max(MIN_SIZE, initialWidth - dx);
              newHeight = Math.max(MIN_SIZE, initialHeight + dy);
              newX = initialX + dx;
              break;
            default:
              break;
          }

          return { ...item, w: newWidth, h: newHeight, x: newX, y: newY };
        };

        if (kind === "opening") setOpenings((arr) => arr.map(updater));
        if (kind === "furn") setFurn((arr) => arr.map(updater));
      } else if (type === "rotate") {
        const { startAngle, initialRot, centerX, centerY } = transformState.current;

        // Calcular nuevo ángulo
        const currentAngle = Math.atan2(p.y - centerY, p.x - centerX);
        let angleDiff = (currentAngle - startAngle) * (180 / Math.PI);

        // Normalizar el ángulo entre -180 y 180
        let newRot = (initialRot + angleDiff) % 360;
        if (newRot > 180) newRot -= 360;
        if (newRot < -180) newRot += 360;

        const updater = (item) => {
          if (item.id !== id) return item;
          return { ...item, rot: newRot };
        };

        if (kind === "opening") setOpenings((arr) => arr.map(updater));
        if (kind === "furn") setFurn((arr) => arr.map(updater));
      }
    }
  };

  const onMouseUp = (e) => {
    setPanStart(null);

    // Aplicar snap al finalizar la transformación
    if (transformState.current) {
      const p = svgPoint(e);
      const dx = p.x - transformState.current.startPoint.x;
      const dy = p.y - transformState.current.startPoint.y;

      const { type, kind, id, initialX, initialY, initialPoints } = transformState.current;

      if (type === "move") {
        const finalUpdater = (item) => {
          if (item.id !== id) return item;
          if (kind === "opening" || kind === "furn") {
            return {
              ...item,
              x: snap(initialX + dx, gridSize),
              y: snap(initialY + dy, gridSize),
            };
          }
          if (kind === "floor" && initialPoints) {
            return { ...item, points: initialPoints.map((v, i) => snap(i % 2 === 0 ? v + dx : v + dy, gridSize)) };
          }
          return item;
        };

        if (kind === "opening") setOpenings((arr) => arr.map(finalUpdater));
        if (kind === "furn") setFurn((arr) => arr.map(finalUpdater));
        if (kind === "floor") setFloors((arr) => arr.map(finalUpdater));
      }
    }

    transformState.current = null;
    setTransformMode(null);
    setTransformHandle(null);
  };

  const onDoubleClick = () => {
    if (tool === TOOLS.WALL && draftWall && draftWall.points.length >= 4) {
      saveHistory();
      setWalls((a) => [...a, draftWall]);
      setDraftWall(null);
      setSnapPoint(null);
      setTool(TOOLS.SELECT);
    }
    if (tool === TOOLS.FLOOR && draftFloor && draftFloor.points.length >= 6) {
      // Mínimo 3 puntos (6 coords)
      saveHistory();
      setFloors((a) => [...a, draftFloor]);
      setDraftFloor(null);
      setSnapPoint(null);
      setTool(TOOLS.SELECT);
    }
  };

  // Propiedades
  const updateSelected = (patch) => {
    if (!selected) return;
    saveHistory();
    const updater = (item) => (item.id === selected.id ? { ...item, ...patch } : item);
    if (selected.kind === "opening") setOpenings((a) => a.map(updater));
    if (selected.kind === "furn") setFurn((a) => a.map(updater));
    if (selected.kind === "wall") setWalls((a) => a.map(updater));
    if (selected.kind === "floor") setFloors((a) => a.map(updater));
    if (selected.kind === "generic") setGenericElements((a) => a.map(updater));
  };

  // Función de importación mejorada
  const handleSvgTextImport = (svgText, isInitial = false) => {
    try {
      const parser = new DOMParser();
      let doc = parser.parseFromString(svgText, "image/svg+xml");
      if (doc.querySelector("parsererror")) {
        showToast("SVG invalido");
        return;
      }

      doc = sanitizeSvgDocument(doc);

      // Capturar tamaño/viewBox original para preservar el formato al guardar.
      const rootEl = doc.documentElement;
      const vbAttr = rootEl.getAttribute("viewBox");
      let rootW = parseFloat(rootEl.getAttribute("width")) || 0;
      let rootH = parseFloat(rootEl.getAttribute("height")) || 0;
      if ((!rootW || !rootH) && vbAttr) {
        const vbp = vbAttr.split(/[\s,]+/).map(Number);
        if (vbp.length === 4) { rootW = rootW || vbp[2]; rootH = rootH || vbp[3]; }
      }
      rootW = rootW || 1600;
      rootH = rootH || 1000;
      const viewBox = vbAttr || `0 0 ${rootW} ${rootH}`;
      setSvgSize({ width: rootW, height: rootH, viewBox });

      // ¿Es un SVG exportado por este editor? (tiene grupos data-kind).
      // En ese caso NO mostramos la "capa base" para evitar ver elementos
      // duplicados bajo el modelo editable.
      const isEditorDoc = !!doc.querySelector("[data-kind]");

      const prefix = `imp${UID()}`;
      const { defs, inner } = namespaceAndSerialize(doc, prefix);
      setRawSvgDefs(defs);
      setRawSvgInner(inner);
      setShowRaw(!isEditorDoc);

      // Parser numerico seguro
      const asNum = (v) => {
        const num = parseFloat(v);
        return isNaN(num) ? 0 : num;
      };

      // Extraer puntos de un polygon points="x1,y1 x2,y2 ..."
      const parsePolygonPoints = (el) => {
        const raw = (el.getAttribute("points") || "").trim();
        if (!raw) return [];
        return raw.split(/\s+/).map((p) => p.split(",").map(asNum)).flat();
      };

      // Calcular bbox de un muro polygon -> polyline centerline
      const wallPolygonToCenterline = (points) => {
        if (points.length < 8) return { points, thickness: DEFAULTS.wallThickness };
        // Un muro rectangular: 4 vertices -> determinar eje largo y thickness
        const xs = points.filter((_, i) => i % 2 === 0);
        const ys = points.filter((_, i) => i % 2 === 1);
        const minX = Math.min(...xs), maxX = Math.max(...xs);
        const minY = Math.min(...ys), maxY = Math.max(...ys);
        const w = maxX - minX;
        const h = maxY - minY;
        if (w >= h) {
          // Muro horizontal -> centerline de izq a der
          const cy = (minY + maxY) / 2;
          return { points: [minX, cy, maxX, cy], thickness: Math.max(h, 3) };
        } else {
          // Muro vertical -> centerline de arriba a abajo
          const cx = (minX + maxX) / 2;
          return { points: [cx, minY, cx, maxY], thickness: Math.max(w, 3) };
        }
      };

      // IDs de elementos ya parseados (para excluir de genericElements)
      const parsedIds = new Set();

      // ====================== PARSEAR FORMATO RV (del modelo) ======================
      const nwalls = [];
      const nfloors = [];
      const nopenings = [];
      const nfurn = [];

      // --- Walls: class="Wall StructuralWall" ---
      doc.querySelectorAll('g[class*="Wall"]').forEach((g) => {
        const cls = g.getAttribute("class") || "";
        if (!cls.includes("Wall")) return;
        // Ignorar copias estructurales que quedaron dentro de un wrapper genérico
        if (g.closest('[data-kind="generic"]')) return;
        // Puede contener Door/Window hijos — esos se parsean aparte
        const wallPoly = g.querySelector("polygon");
        if (!wallPoly) return;

        const rawPoints = parsePolygonPoints(wallPoly);
        if (rawPoints.length < 6) return;

        const { points, thickness } = wallPolygonToCenterline(rawPoints);
        const wallId = g.getAttribute("id") || UID();

        nwalls.push({
          id: wallId,
          points,
          thickness,
          className: cls,
        });
        parsedIds.add(wallId);

        // Parsear puertas/ventanas hijas dentro del muro
        g.querySelectorAll('g[class*="Door"]').forEach((doorG) => {
          const doorPoly = doorG.querySelector("polygon");
          if (!doorPoly) return;
          const dpts = parsePolygonPoints(doorPoly);
          if (dpts.length < 6) return;
          const dxs = dpts.filter((_, i) => i % 2 === 0);
          const dys = dpts.filter((_, i) => i % 2 === 1);
          const dcx = (Math.min(...dxs) + Math.max(...dxs)) / 2;
          const dcy = (Math.min(...dys) + Math.max(...dys)) / 2;
          const dw = Math.max(...dxs) - Math.min(...dxs);
          const dh = Math.max(...dys) - Math.min(...dys);
          const doorId = doorG.getAttribute("id") || UID();
          nopenings.push({
            id: doorId,
            type: "door",
            x: dcx,
            y: dcy,
            w: Math.max(dw, dh), // Abertura = lado largo
            h: Math.min(dw, dh) || 10,
            // Si el polígono es más alto que ancho está sobre un muro vertical
            // -> rotar 90° para que la puerta siga el eje del muro.
            rot: dh > dw ? 90 : 0,
            swing: 90,
            className: doorG.getAttribute("class") || "Door Single",
          });
          parsedIds.add(doorId);
        });

        g.querySelectorAll('g[class*="Window"]').forEach((winG) => {
          const winPoly = winG.querySelector("polygon");
          if (!winPoly) return;
          const wpts = parsePolygonPoints(winPoly);
          if (wpts.length < 6) return;
          const wxs = wpts.filter((_, i) => i % 2 === 0);
          const wys = wpts.filter((_, i) => i % 2 === 1);
          const wcx = (Math.min(...wxs) + Math.max(...wxs)) / 2;
          const wcy = (Math.min(...wys) + Math.max(...wys)) / 2;
          const ww = Math.max(...wxs) - Math.min(...wxs);
          const wh = Math.max(...wys) - Math.min(...wys);
          const winId = winG.getAttribute("id") || UID();
          nopenings.push({
            id: winId,
            type: "window",
            x: wcx,
            y: wcy,
            w: Math.max(ww, wh),
            h: Math.min(ww, wh) || 8,
            // Igual que las puertas: orientar según el eje del muro.
            rot: wh > ww ? 90 : 0,
            className: winG.getAttribute("class") || "Window Fixed",
          });
          parsedIds.add(winId);
        });
      });

      // --- Floors/Rooms: class="Space Kitchen", "Space Bedroom", etc. ---
      // Mapa de subtipos a etiquetas en espanol
      const subtypeToEs = {
        Kitchen: "Cocina", LivingRoom: "Sala de Estar", Bedroom: "Dormitorio",
        Bath: "Bano", Entry: "Entrada", Storage: "Almacen", Garage: "Garaje",
        Outdoor: "Exterior", Undefined: "No definido", Dining: "Comedor",
        HallWay: "Pasillo", Closet: "Closet", Lounge: "Salon",
      };

      doc.querySelectorAll('g[class*="Space"]').forEach((g) => {
        const cls = g.getAttribute("class") || "";
        if (!cls.includes("Space")) return;
        if (g.closest('[data-kind="generic"]')) return;
        const poly = g.querySelector("polygon");
        if (!poly) return;

        const rawPoints = parsePolygonPoints(poly);
        if (rawPoints.length < 6) return;

        // Extraer el subtipo de la clase CSS (ej. "Space Bedroom" -> "Bedroom")
        const subtype = cls.replace("Space", "").trim();

        // Extraer el label del NameLabel (si existe)
        const nameText = g.querySelector("text");
        let label = nameText ? nameText.textContent.trim() : "";
        // Si no hay label, usar el subtipo en espanol
        if (!label) label = subtypeToEs[subtype] || subtype;

        const color = poly.getAttribute("fill") || "#eeeeee";
        const floorId = g.getAttribute("id") || UID();

        nfloors.push({
          id: floorId,
          points: rawPoints,
          label,
          color,
          className: cls,
        });
        parsedIds.add(floorId);

        // Tambien marcar hijos como parseados
        const nameG = g.querySelector('g[class="NameLabel"]');
        if (nameG) {
          const nid = nameG.getAttribute("id");
          if (nid) parsedIds.add(nid);
        }
      });

      // --- Escaleras: class="Stairs Standard" ---
      doc.querySelectorAll('g[class*="Stairs"]').forEach((g) => {
        const cls = g.getAttribute("class") || "";
        if (!cls.includes("Stairs")) return;
        if (g.closest('[data-kind="generic"]')) return;
        const poly = g.querySelector("polygon");
        if (!poly) return;
        const rawPoints = parsePolygonPoints(poly);
        if (rawPoints.length < 6) return;
        const stairId = g.getAttribute("id") || UID();
        nfloors.push({
          id: stairId,
          type: "stairs",
          points: rawPoints,
          label: "Escalera",
          color: poly.getAttribute("fill") || STAIR_FILL,
          className: cls,
        });
        parsedIds.add(stairId);
      });

      // --- Fallback: parsear formato propio del editor (data-kind) ---
      if (nwalls.length === 0) {
        doc.querySelectorAll("g[data-kind='wall']").forEach((g) => {
          nwalls.push({
            id: g.getAttribute("data-id") || UID(),
            points: (g.getAttribute("data-points") || "").split(",").map(asNum).filter((n) => !isNaN(n)),
            thickness: asNum(g.getAttribute("data-thickness")) || DEFAULTS.wallThickness,
            className: g.getAttribute("class") || "",
          });
          parsedIds.add(g.getAttribute("id") || "");
        });
      }

      if (nfloors.length === 0) {
        doc.querySelectorAll("g[data-kind='floor']").forEach((g) => {
          const dtype = g.getAttribute("data-type") || "";
          nfloors.push({
            id: g.getAttribute("data-id") || UID(),
            type: dtype === "stairs" ? "stairs" : undefined,
            points: (g.getAttribute("data-points") || "").split(",").map(asNum).filter((n) => !isNaN(n)),
            label: g.getAttribute("data-label") || "",
            color: g.getAttribute("data-color") || "#eeeeee",
            className: g.getAttribute("class") || "",
          });
          parsedIds.add(g.getAttribute("id") || "");
        });
      }

      if (nopenings.length === 0) {
        doc.querySelectorAll("g[data-kind='opening']").forEach((g) => {
          nopenings.push({
            id: g.getAttribute("data-id") || UID(),
            type: g.getAttribute("data-type") || "door",
            x: asNum(g.getAttribute("data-x")),
            y: asNum(g.getAttribute("data-y")),
            w: asNum(g.getAttribute("data-w")) || 80,
            h: asNum(g.getAttribute("data-h")) || 10,
            rot: asNum(g.getAttribute("data-rot")),
            swing: asNum(g.getAttribute("data-swing")) || 90,
            className: g.getAttribute("class") || "",
          });
          parsedIds.add(g.getAttribute("id") || "");
        });
      }

      // ====================== GENERIC ELEMENTS (sin duplicados) ======================
      const newGenericElements = [];
      doc.querySelectorAll("rect, path, circle, ellipse, line, polyline, polygon, g").forEach((el) => {
        if (el.closest("defs")) return;
        const id = el.getAttribute("id") || `g-${UID()}`;
        el.setAttribute("id", id);

        // Excluir nodos ya parseados como wall/floor/opening
        if (parsedIds.has(id)) return;
        // Excluir cualquier elemento propio del editor (o sus hijos): ya están
        // representados en el modelo, no deben volver a entrar como genéricos.
        if (el.hasAttribute && el.hasAttribute("data-kind")) return;
        if (typeof el.closest === "function" && el.closest("[data-kind]")) return;
        // Excluir hijos de nodos parseados
        let parent = el.parentElement;
        let skip = false;
        while (parent && parent !== doc.documentElement) {
          const pid = parent.getAttribute("id");
          if (pid && parsedIds.has(pid)) { skip = true; break; }
          parent = parent.parentElement;
        }
        if (skip) return;

        // Excluir contenedores y elementos estructurales (ya están en el modelo).
        const cls = el.getAttribute("class") || "";
        const STRUCT_CLASSES = ["Model", "Floor", "Floorplan", "Dimensions", "ScaleBar", "NameLabel", "Wall", "Space", "Stairs", "Door", "Window"];
        if (STRUCT_CLASSES.some(c => cls.includes(c))) return;
        const eid = el.getAttribute("id") || "";
        if (["Model", "Floor_", "Floorplan", "WallDimensions", "ScaleBar", "Space_", "Wall_", "Door_", "Window_", "Stairs_"].some(c => eid.includes(c))) return;
        // Un <g> que CONTIENE elementos estructurales es un contenedor del plano,
        // no un adorno suelto: no debe entrar como genérico (evita duplicar todo).
        if (
          el.tagName && el.tagName.toLowerCase() === "g" &&
          el.querySelector('[data-kind], [class*="Space"], [class*="Wall"], [class*="Stairs"], [class*="Door"], [class*="Window"], [class*="NameLabel"]')
        ) return;

        let bbox = null;
        try { bbox = el.getBBox(); } catch (e) { }

        newGenericElements.push({
          id,
          kind: "generic",
          tag: el.tagName,
          outerHTML: el.outerHTML,
          className: cls,
          transform: el.getAttribute("transform") || "",
          transform_x: 0,
          transform_y: 0,
          bbox,
        });
      });

      // Aplicar estado
      setWalls(nwalls);
      setFloors(nfloors);
      setOpenings(nopenings);
      setFurn(nfurn);
      setGenericElements(newGenericElements);

      const parts = [];
      if (nwalls.length) parts.push(`${nwalls.length} muros`);
      if (nfloors.length) parts.push(`${nfloors.length} suelos`);
      if (nopenings.length) parts.push(`${nopenings.length} aberturas`);
      if (newGenericElements.length) parts.push(`${newGenericElements.length} otros`);
      showToast(`Importados: ${parts.join(", ")}`);

      if (isInitial) {
        setTimeout(() => centerView(newGenericElements), 100);
      }
    } catch (err) {
      console.error("Error procesando SVG:", err);
      showToast("Error al procesar el SVG");
    }
  };

  // Import/Export
  const downloadSVG = () => {
    const svg = buildSVG({ walls, floors, openings, furn, genericElements, gridSize, svgSize, defs: rawSvgDefs });
    if (onSave) {
      onSave(svg);
    } else {
      const blob = new Blob([svg], { type: "image/svg+xml;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `plano_${new Date().toISOString().slice(0, 19).replaceAll(":", "-")}.svg`;
      a.click();
      URL.revokeObjectURL(url);
    }
  };

  const importSVG = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!/image\/svg\+xml/i.test(file.type) && !/\.svg$/i.test(file.name)) {
      showToast("El archivo no es SVG");
      return;
    }

    const reader = new FileReader();
    reader.onerror = () => showToast("No se pudo leer el archivo");
    reader.onload = () => {
      handleSvgTextImport(String(reader.result || ""));
      e.target.value = "";
    };
    reader.readAsText(file);
  };

  // Función para añadir componentes desde la paleta
  const handleAddComponent = (kind, props) => {
    const svg = svgRef.current;
    if (!svg) return;

    // Coordenadas del centro de la vista actual
    const centerX = (svg.clientWidth / 2 - pan.x) / zoom;
    const centerY = (svg.clientHeight / 2 - pan.y) / zoom;

    if (kind === "stairs") {
      const sw = 200, sh = 120;
      const x0 = snap(centerX - sw / 2, gridSize);
      const y0 = snap(centerY - sh / 2, gridSize);
      const item = {
        id: UID(),
        type: "stairs",
        points: [x0, y0, x0 + sw, y0, x0 + sw, y0 + sh, x0, y0 + sh],
        label: "Escalera",
        color: STAIR_FILL,
        className: "Stairs Standard",
      };
      saveHistory();
      setFloors((arr) => [...arr, item]);
      setSelected({ kind: "floor", id: item.id });
      return;
    }

    const newComponent = {
      id: UID(),
      ...props,
      x: snap(centerX, gridSize),
      y: snap(centerY, gridSize),
      rot: 0,
      className: props.type === "door" ? "Door Single" : props.type === "window" ? "Window Fixed" : "",
    };

    if (kind === "opening") {
      saveHistory();
      setOpenings((arr) => [...arr, newComponent]);
    }
    setSelected({ kind, id: newComponent.id });
  };

  // =================== Render ===================
  // Track cursor coords on mouse move for display
  const onMouseMoveWrapped = (e) => {
    const p = svgPoint(e);
    setCursorCoords({ x: Math.round(p.x), y: Math.round(p.y) });
    setMousePos({ x: p.x, y: p.y });
    onMouseMove(e);
  };

  // Dynamic status message with measurements
  const getStatusMessage = () => {
    if (tool === TOOLS.WALL && draftWall && draftWall.points.length >= 2) {
      const pts = draftWall.points;
      const lastX = pts[pts.length - 2];
      const lastY = pts[pts.length - 1];
      const curLen = segmentLengthM(lastX, lastY, mousePos.x, mousePos.y);
      const totalLen = pxToM(wallTotalLength(pts));
      const numPts = pts.length / 2;
      return `Muro: Punto ${numPts} · Segmento actual: ${curLen}m · Total: ${totalLen}m · Doble clic para terminar`;
    }
    if (tool === TOOLS.FLOOR && draftFloor && draftFloor.points.length >= 2) {
      const numPts = draftFloor.points.length / 2;
      const area = numPts >= 3 ? polygonAreaM2(draftFloor.points) : "—";
      return `Suelo: ${numPts} vértices · Área: ${area} m² · Doble clic para cerrar (mín. 3 puntos)`;
    }
    if (selected && selObj) {
      if (selected.kind === "wall") {
        return `Muro seleccionado · Longitud: ${pxToM(wallTotalLength(selObj.points))}m · Espesor: ${selObj.thickness}cm`;
      }
      if (selected.kind === "floor") {
        return `Suelo seleccionado · Área: ${polygonAreaM2(selObj.points)} m² · ${selObj.label || "Sin etiqueta"}`;
      }
      if (selected.kind === "opening") {
        return `${selObj.type === "door" ? "Puerta" : "Ventana"} · Ancho: ${pxToM(selObj.w)}m · Rotación: ${Math.round(selObj.rot)}°`;
      }
      if (selected.kind === "furn") {
        return `Mueble · ${pxToM(selObj.w)}m × ${pxToM(selObj.h)}m · Rotación: ${Math.round(selObj.rot)}°`;
      }
    }
    return toolStatusMap[tool] || "";
  };

  const hasContent = walls.length > 0 || floors.length > 0 || openings.length > 0 || furn.length > 0 || genericElements.length > 0;

  return (
    <div className="svg-editor">
      {/* Welcome overlay */}
      {showWelcome && (
        <div className="welcome-overlay">
          <div className="welcome-card">
            <h2>🏗️ Editor de Planos</h2>
            <p className="subtitle">Herramientas de edición arquitectónica estilo CAD para tus planos SVG.</p>

            <div className="welcome-section">
              <h3>⌨️ Atajos de teclado</h3>
              <div className="welcome-shortcuts">
                <div className="shortcut-item"><span className="shortcut-key">S</span> Seleccionar</div>
                <div className="shortcut-item"><span className="shortcut-key">W</span> Dibujar muro</div>
                <div className="shortcut-item"><span className="shortcut-key">D</span> Colocar puerta</div>
                <div className="shortcut-item"><span className="shortcut-key">V</span> Colocar ventana</div>
                <div className="shortcut-item"><span className="shortcut-key">M</span> Colocar mueble</div>
                <div className="shortcut-item"><span className="shortcut-key">E</span> Borrar</div>
                <div className="shortcut-item"><span className="shortcut-key">Espacio</span> Pan</div>
                <div className="shortcut-item"><span className="shortcut-key">+/-</span> Zoom</div>
                <div className="shortcut-item"><span className="shortcut-key">Ctrl+Z</span> Deshacer</div>
                <div className="shortcut-item"><span className="shortcut-key">Ctrl+Y</span> Rehacer</div>
                <div className="shortcut-item"><span className="shortcut-key">Del</span> Eliminar elem.</div>
                <div className="shortcut-item"><span className="shortcut-key">Esc</span> Cancelar</div>
              </div>
            </div>

            <div className="welcome-section">
              <h3>💡 Consejos</h3>
              <ul className="welcome-tips">
                <li>Usa la <strong>rueda del mouse</strong> para hacer zoom en el canvas</li>
                <li>Los <strong>muros</strong> se dibujan punto a punto — haz <strong>doble clic</strong> para terminar</li>
                <li>Los <strong>suelos</strong> son polígonos editables con etiqueta y color</li>
                <li>Las <strong>etiquetas y clases CSS</strong> se preservan al guardar el SVG</li>
                <li>Selecciona un elemento para ver sus <strong>handles de escala</strong> (azul) y <strong>rotación</strong> (naranja)</li>
                <li>Los componentes de la paleta izquierda se colocan en el <strong>centro del canvas</strong></li>
              </ul>
            </div>

            <button className="welcome-close" onClick={() => setShowWelcome(false)}>
              ✅ Entendido, ¡empezar a editar!
            </button>
          </div>
        </div>
      )}

      <Topbar
        tool={tool}
        setTool={setTool}
        downloadSVG={downloadSVG}
        importSVG={importSVG}
        zoom={zoom}
        setZoom={setZoom}
        gridSize={gridSize}
        setGridSize={setGridSize}
        showRaw={showRaw}
        setShowRaw={setShowRaw}
        rawOpacity={rawOpacity}
        setRawOpacity={setRawOpacity}
        rawScale={rawScale}
        setRawScale={setRawScale}
        saving={saving}
        undo={undo}
        redo={redo}
        historySize={history.past.length}
        futureSize={history.future.length}
      />

      <div className="editor-body">
        {/* IZQUIERDA: Paleta */}
        <ComponentPalette onAddComponent={handleAddComponent} />

        {/* CENTRO: Canvas */}
        <div
          ref={stageRef}
          className="canvas-wrap"
          onMouseMove={onMouseMoveWrapped}
          onMouseUp={onMouseUp}
          style={{ touchAction: "none" }}
        >
          {/* Canvas empty hint */}
          {!hasContent && !showRaw && (
            <div className="canvas-empty-hint">
              <div className="icon">📐</div>
              <div className="title">Canvas vacío</div>
              <div className="desc">Importa un SVG existente o empieza a dibujar muros, suelos y puertas con las herramientas de arriba.</div>
            </div>
          )}

          {/* Coordinate display */}
          <div className="coord-display">X: {cursorCoords.x}cm ({pxToM(cursorCoords.x)}m) · Y: {cursorCoords.y}cm ({pxToM(cursorCoords.y)}m)</div>
          <svg
            ref={svgRef}
            className={`canvas tool-${tool}`}
            onMouseDown={onMouseDown}
            onDoubleClick={onDoubleClick}
            viewBox="0 0 1600 1000"
            xmlns="http://www.w3.org/2000/svg"
          >
            <defs>
              <pattern
                id="grid"
                width={gridSize}
                height={gridSize}
                patternUnits="userSpaceOnUse"
              >
                <rect
                  width={gridSize}
                  height={gridSize}
                  fill="none"
                  stroke="#ddd"
                  strokeWidth="0.5"
                />
              </pattern>
              {rawSvgDefs && <g dangerouslySetInnerHTML={{ __html: rawSvgDefs }} />}
            </defs>

            <rect x="0" y="0" width="100%" height="100%" fill="url(#grid)" />

            <g transform={sceneGroupTransform}>
              {/* Capa del SVG importado / inicial */}
              {showRaw && rawSvgInner && (
                <g
                  className="imported-raw"
                  transform={`scale(${rawScale})`}
                  opacity={rawOpacity}
                  dangerouslySetInnerHTML={{ __html: rawSvgInner }}
                />
              )}

              {/* Elementos genéricos editables */}
              {genericElements.map((el) => {
                const isSelected = selected?.id === el.id;
                const isHoveredForDelete = hoveredForDelete?.id === el.id;

                const safeTransform =
                  el.transform && !el.transform.includes("NaN")
                    ? el.transform
                    : `translate(${el.transform_x || 0}, ${el.transform_y || 0})`;

                return (
                  <g
                    key={el.id}
                    className={el.className}
                    transform={safeTransform}
                    data-interactive="true"
                    onMouseDown={(e) => startMove("generic", el.id, e)}
                    onMouseEnter={() =>
                      setHoveredForDelete({ kind: "generic", id: el.id })
                    }
                    onMouseLeave={() => setHoveredForDelete(null)}
                    style={{ cursor: tool === TOOLS.SELECT ? "move" : "default" }}
                  >
                    <g dangerouslySetInnerHTML={{ __html: el.outerHTML }} />
                    {isSelected && el.bbox && (
                      <rect
                        x={el.bbox.x}
                        y={el.bbox.y}
                        width={el.bbox.width}
                        height={el.bbox.height}
                        fill="none"
                        stroke="#00AEEF"
                        strokeWidth={2 / zoom}
                        pointerEvents="none"
                      />
                    )}
                    {isHoveredForDelete && tool === TOOLS.ERASE && (
                      <rect
                        x={el.bbox.x}
                        y={el.bbox.y}
                        width={el.bbox.width}
                        height={el.bbox.height}
                        fill="none"
                        stroke="#ff0000"
                        strokeWidth={3 / zoom}
                        pointerEvents="none"
                      />
                    )}
                  </g>
                );
              })}

              {/* Suelos y escaleras existentes */}
              {floors.map((f) => {
                const isSelected = selected?.id === f.id;
                const isHoveredForDelete = hoveredForDelete?.id === f.id;
                const isStairs = f.type === "stairs";
                const xs = f.points.filter((_, i) => i % 2 === 0);
                const ys = f.points.filter((_, i) => i % 2 === 1);
                const cx = xs.reduce((a, b) => a + b, 0) / xs.length;
                const cy = ys.reduce((a, b) => a + b, 0) / ys.length;
                const areaM2 = polygonAreaM2(f.points);
                // bbox para los escalones
                const bx1 = Math.min(...xs), bx2 = Math.max(...xs);
                const by1 = Math.min(...ys), by2 = Math.max(...ys);
                const bw = bx2 - bx1, bh = by2 - by1;
                const nSteps = 6;
                return (
                  <g
                    key={f.id}
                    className={f.className}
                    data-interactive="true"
                    onMouseDown={(e) => startMove("floor", f.id, e)}
                    onMouseEnter={() =>
                      setHoveredForDelete({ kind: "floor", id: f.id })
                    }
                    onMouseLeave={() => setHoveredForDelete(null)}
                    style={{ cursor: tool === TOOLS.SELECT ? "move" : "default" }}
                  >
                    <polygon
                      points={toPairString(f.points)}
                      fill={f.color || (isStairs ? STAIR_FILL : "#eeeeee")}
                      stroke={isHoveredForDelete ? "#ff0000" : isSelected ? "#00AEEF" : (isStairs ? STAIR_LINE : "#999")}
                      strokeWidth={isSelected ? 2 : 1}
                      opacity={isStairs ? 0.9 : 0.5}
                    />
                    {/* Escalones decorativos */}
                    {isStairs && Array.from({ length: nSteps - 1 }).map((_, i) => {
                      const st = i + 1;
                      if (bw >= bh) {
                        const sx = bx1 + (bw * st) / nSteps;
                        return <line key={i} x1={sx} y1={by1} x2={sx} y2={by2} stroke={STAIR_LINE} strokeWidth={0.7} pointerEvents="none" />;
                      }
                      const sy = by1 + (bh * st) / nSteps;
                      return <line key={i} x1={bx1} y1={sy} x2={bx2} y2={sy} stroke={STAIR_LINE} strokeWidth={0.7} pointerEvents="none" />;
                    })}
                    {/* Label */}
                    <text
                      x={cx}
                      y={cy - 8}
                      textAnchor="middle"
                      dominantBaseline="middle"
                      fontSize={14 / zoom}
                      fontWeight="600"
                      fill={isStairs ? "#5a3e1b" : "#333"}
                      style={{ pointerEvents: "none", userSelect: "none" }}
                    >
                      {f.label || (isStairs ? "Escalera" : "Suelo")}
                    </text>
                    {/* Área en m² (no para escaleras) */}
                    {!isStairs && (
                      <text
                        x={cx}
                        y={cy + 10}
                        textAnchor="middle"
                        dominantBaseline="middle"
                        fontSize={11 / zoom}
                        fill="#2b5748"
                        fontWeight="700"
                        style={{ pointerEvents: "none", userSelect: "none" }}
                      >
                        {areaM2} m²
                      </text>
                    )}
                    {isSelected && <HighlightBBox points={f.points} />}
                    {/* Vértices arrastrables para redimensionar/reformar */}
                    {isSelected && tool === TOOLS.SELECT &&
                      f.points.map((_, i) =>
                        i % 2 === 0 && (
                          <circle
                            key={`fv-${i}`}
                            cx={f.points[i]}
                            cy={f.points[i + 1]}
                            r={6 / zoom}
                            fill="#00AEEF"
                            stroke="#fff"
                            strokeWidth={2 / zoom}
                            style={{ cursor: "crosshair" }}
                            data-interactive="true"
                            onMouseDown={(e) => startFloorVertexDrag(f.id, i, e)}
                          />
                        )
                      )}
                  </g>
                );
              })}

              {/* Suelo en edición */}
              {draftFloor && (
                <g>
                  <polygon
                    points={toPairString(draftFloor.points)}
                    fill={draftFloor.color || "#eeeeee"}
                    stroke="#618764"
                    strokeWidth="2"
                    strokeDasharray="6 4"
                    opacity="0.4"
                    style={{ pointerEvents: "none" }}
                  />
                  {/* Ghost line al cursor */}
                  {draftFloor.points.length >= 2 && (
                    <line
                      x1={draftFloor.points[draftFloor.points.length - 2]}
                      y1={draftFloor.points[draftFloor.points.length - 1]}
                      x2={mousePos.x}
                      y2={mousePos.y}
                      stroke="#618764"
                      strokeWidth="1"
                      strokeDasharray="4 4"
                      style={{ pointerEvents: "none" }}
                    />
                  )}
                  {/* Vértices del draft */}
                  {draftFloor.points.map((_, i) =>
                    i % 2 === 0 && (
                      <circle
                        key={i}
                        cx={draftFloor.points[i]}
                        cy={draftFloor.points[i + 1]}
                        r={4 / zoom}
                        fill="#618764"
                        stroke="#fff"
                        strokeWidth={1 / zoom}
                        style={{ pointerEvents: "none" }}
                      />
                    )
                  )}
                  {/* Área parcial si tiene 3+ puntos */}
                  {draftFloor.points.length >= 6 && (
                    <text
                      x={draftFloor.points.filter((_, i) => i % 2 === 0).reduce((a, b) => a + b, 0) / (draftFloor.points.length / 2)}
                      y={draftFloor.points.filter((_, i) => i % 2 === 1).reduce((a, b) => a + b, 0) / (draftFloor.points.length / 2)}
                      textAnchor="middle"
                      dominantBaseline="middle"
                      fontSize={12 / zoom}
                      fill="#2b5748"
                      fontWeight="700"
                      style={{ pointerEvents: "none" }}
                    >
                      {polygonAreaM2(draftFloor.points)} m²
                    </text>
                  )}
                </g>
              )}

              {/* Muros existentes */}
              {walls.map((w) => {
                const isSelected = selected?.id === w.id;
                const isHoveredForDelete = hoveredForDelete?.id === w.id;
                return (
                  <g
                    key={w.id}
                    className={w.className}
                    data-interactive="true"
                    onMouseDown={(e) => startMove("wall", w.id, e)}
                    onMouseEnter={() =>
                      setHoveredForDelete({ kind: "wall", id: w.id })
                    }
                    onMouseLeave={() => setHoveredForDelete(null)}
                    style={{ cursor: tool === TOOLS.SELECT ? "move" : "default" }}
                  >
                    <polyline
                      points={toPairString(w.points)}
                      fill="none"
                      stroke={isHoveredForDelete ? "#ff0000" : isSelected ? "#0369a1" : "#111"}
                      strokeWidth={w.thickness}
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                    {/* Dimension labels en cada segmento */}
                    {w.points.length >= 4 && w.points.map((_, i) => {
                      if (i % 2 !== 0 || i + 3 >= w.points.length) return null;
                      const x1 = w.points[i], y1 = w.points[i + 1];
                      const x2 = w.points[i + 2], y2 = w.points[i + 3];
                      const len = segmentLengthM(x1, y1, x2, y2);
                      const pos = dimLabelPos(x1, y1, x2, y2, w.thickness / 2 + 10);
                      return (
                        <text
                          key={`dim-${i}`}
                          x={pos.x}
                          y={pos.y}
                          textAnchor="middle"
                          dominantBaseline="middle"
                          fontSize={10 / zoom}
                          fontWeight="600"
                          fill="#2b5748"
                          transform={`rotate(${pos.angle}, ${pos.x}, ${pos.y})`}
                          style={{ pointerEvents: "none", userSelect: "none" }}
                        >
                          {len}m
                        </text>
                      );
                    })}
                    {isSelected && <HighlightBBox points={w.points} />}
                    {/* Vértices arrastrables al seleccionar */}
                    {isSelected &&
                      w.points.map(
                        (_, i) =>
                          i % 2 === 0 && (
                            <circle
                              key={i}
                              cx={w.points[i]}
                              cy={w.points[i + 1]}
                              r={6 / zoom}
                              fill="#00AEEF"
                              stroke="#fff"
                              strokeWidth={2 / zoom}
                              style={{ cursor: "crosshair" }}
                              data-interactive="true"
                              onMouseDown={(e) => {
                                e.stopPropagation();
                                if (tool !== TOOLS.SELECT) return;
                                saveHistory();
                                const vertexIdx = i;
                                const startP = svgPoint(e);
                                const origX = w.points[vertexIdx];
                                const origY = w.points[vertexIdx + 1];
                                const onMove = (ev) => {
                                  const p = svgPoint(ev);
                                  const dx = p.x - startP.x;
                                  const dy = p.y - startP.y;
                                  setWalls((arr) => arr.map((ww) => {
                                    if (ww.id !== w.id) return ww;
                                    const newPts = [...ww.points];
                                    newPts[vertexIdx] = snap(origX + dx, gridSize);
                                    newPts[vertexIdx + 1] = snap(origY + dy, gridSize);
                                    return { ...ww, points: newPts };
                                  }));
                                };
                                const onUp = () => {
                                  window.removeEventListener("mousemove", onMove);
                                  window.removeEventListener("mouseup", onUp);
                                };
                                window.addEventListener("mousemove", onMove);
                                window.addEventListener("mouseup", onUp);
                              }}
                            />
                          )
                      )}
                  </g>
                );
              })}

              {/* Muro en edición */}
              {draftWall && (
                <g style={{ pointerEvents: "none" }}>
                  <polyline
                    points={toPairString(draftWall.points)}
                    fill="none"
                    stroke="#0369a1"
                    strokeWidth={draftWall.thickness}
                    strokeDasharray="8 4"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    opacity="0.7"
                  />
                  {/* Ghost line al cursor */}
                  {draftWall.points.length >= 2 && (
                    <>
                      <line
                        x1={draftWall.points[draftWall.points.length - 2]}
                        y1={draftWall.points[draftWall.points.length - 1]}
                        x2={mousePos.x}
                        y2={mousePos.y}
                        stroke="#618764"
                        strokeWidth={Math.max(2, draftWall.thickness * 0.5)}
                        strokeDasharray="4 4"
                        opacity="0.5"
                      />
                      {/* Medida del segmento actual */}
                      {(() => {
                        const lx = draftWall.points[draftWall.points.length - 2];
                        const ly = draftWall.points[draftWall.points.length - 1];
                        const len = segmentLengthM(lx, ly, mousePos.x, mousePos.y);
                        const pos = dimLabelPos(lx, ly, mousePos.x, mousePos.y, 18);
                        return (
                          <>
                            <rect
                              x={pos.x - 24 / zoom}
                              y={pos.y - 8 / zoom}
                              width={48 / zoom}
                              height={16 / zoom}
                              rx={4 / zoom}
                              fill="rgba(43,87,72,0.9)"
                              transform={`rotate(${pos.angle}, ${pos.x}, ${pos.y})`}
                            />
                            <text
                              x={pos.x}
                              y={pos.y}
                              textAnchor="middle"
                              dominantBaseline="middle"
                              fontSize={10 / zoom}
                              fontWeight="700"
                              fill="#fff"
                              transform={`rotate(${pos.angle}, ${pos.x}, ${pos.y})`}
                            >
                              {len}m
                            </text>
                          </>
                        );
                      })()}
                    </>
                  )}
                  {/* Vértices colocados */}
                  {draftWall.points.map((_, i) =>
                    i % 2 === 0 && (
                      <circle
                        key={i}
                        cx={draftWall.points[i]}
                        cy={draftWall.points[i + 1]}
                        r={5 / zoom}
                        fill="#0369a1"
                        stroke="#fff"
                        strokeWidth={2 / zoom}
                      />
                    )
                  )}
                  {/* Dimension labels en segmentos ya colocados */}
                  {draftWall.points.length >= 4 && draftWall.points.map((_, i) => {
                    if (i % 2 !== 0 || i + 3 >= draftWall.points.length) return null;
                    const x1 = draftWall.points[i], y1 = draftWall.points[i + 1];
                    const x2 = draftWall.points[i + 2], y2 = draftWall.points[i + 3];
                    const len = segmentLengthM(x1, y1, x2, y2);
                    const pos = dimLabelPos(x1, y1, x2, y2, 14);
                    return (
                      <text
                        key={`dd-${i}`}
                        x={pos.x}
                        y={pos.y}
                        textAnchor="middle"
                        dominantBaseline="middle"
                        fontSize={9 / zoom}
                        fontWeight="600"
                        fill="#0369a1"
                        transform={`rotate(${pos.angle}, ${pos.x}, ${pos.y})`}
                      >
                        {len}m
                      </text>
                    );
                  })}
                </g>
              )}

              {/* Aberturas con controles de transformación */}
              {openings.map((o) => {
                const isSelected = selected?.id === o.id;
                const isHoveredForDelete = hoveredForDelete?.id === o.id;

                return (
                  <g
                    key={o.id}
                    className={o.className}
                    transform={`translate(${o.x} ${o.y}) rotate(${o.rot})`}
                    onMouseDown={(e) => startMove("opening", o.id, e)}
                    onMouseEnter={() =>
                      setHoveredForDelete({ kind: "opening", id: o.id })
                    }
                    onMouseLeave={() => setHoveredForDelete(null)}
                    style={{ cursor: tool === TOOLS.SELECT ? "move" : "default" }}
                  >
                    {o.type === "door" ? (
                      <DoorShape
                        w={o.w}
                        swing={o.swing}
                        stroke={isHoveredForDelete ? "#ff0000" : DOOR_COLOR}
                      />
                    ) : (
                      <WindowShape
                        w={o.w}
                        h={o.h}
                        stroke={isHoveredForDelete ? "#ff0000" : WINDOW_COLOR}
                      />
                    )}

                    {isSelected && (
                      <g>
                        {/* Bounding box */}
                        <rect
                          x={-o.w / 2}
                          y={-o.h / 2}
                          width={o.w}
                          height={o.h}
                          fill="none"
                          stroke="#00AEEF"
                          strokeWidth="2"
                          pointerEvents="none"
                        />

                        {/* Handles de escalado */}
                        {["n", "s", "e", "w", "ne", "nw", "se", "sw"].map((handle) => {
                          let x, y;
                          switch (handle) {
                            case "n":
                              x = 0;
                              y = -o.h / 2;
                              break;
                            case "s":
                              x = 0;
                              y = o.h / 2;
                              break;
                            case "e":
                              x = o.w / 2;
                              y = 0;
                              break;
                            case "w":
                              x = -o.w / 2;
                              y = 0;
                              break;
                            case "ne":
                              x = o.w / 2;
                              y = -o.h / 2;
                              break;
                            case "nw":
                              x = -o.w / 2;
                              y = -o.h / 2;
                              break;
                            case "se":
                              x = o.w / 2;
                              y = o.h / 2;
                              break;
                            case "sw":
                              x = -o.w / 2;
                              y = o.h / 2;
                              break;
                            default:
                              x = 0;
                              y = 0;
                          }

                          return (
                            <circle
                              key={handle}
                              cx={x}
                              cy={y}
                              r={4}
                              fill="#00AEEF"
                              stroke="white"
                              strokeWidth="1"
                              style={{ cursor: `${handle}-resize` }}
                              onMouseDown={(e) =>
                                startScale("opening", o.id, handle, e)
                              }
                            />
                          );
                        })}

                        {/* Handle de rotación */}
                        <circle
                          cx={0}
                          cy={-o.h / 2 - 20}
                          r={4}
                          fill="#FF6B00"
                          stroke="white"
                          strokeWidth="1"
                          style={{ cursor: "grab" }}
                          onMouseDown={(e) => startRotate("opening", o.id, e)}
                        />
                        <line
                          x1={0}
                          y1={-o.h / 2}
                          x2={0}
                          y2={-o.h / 2 - 18}
                          stroke="#FF6B00"
                          strokeWidth="1"
                          pointerEvents="none"
                        />
                      </g>
                    )}
                  </g>
                );
              })}

              {/* Muebles con controles de transformación */}
              {furn.map((f) => {
                const isSelected = selected?.id === f.id;
                const isHoveredForDelete = hoveredForDelete?.id === f.id;

                return (
                  <g
                    key={f.id}
                    className={f.className}
                    transform={`translate(${f.x} ${f.y}) rotate(${f.rot})`}
                    onMouseDown={(e) => startMove("furn", f.id, e)}
                    onMouseEnter={() =>
                      setHoveredForDelete({ kind: "furn", id: f.id })
                    }
                    onMouseLeave={() => setHoveredForDelete(null)}
                    style={{ cursor: tool === TOOLS.SELECT ? "move" : "default" }}
                  >
                    <FurnitureShape
                      kind={f.kind}
                      w={f.w}
                      h={f.h}
                      stroke={isHoveredForDelete ? "#ff0000" : "#111"}
                    />

                    {isSelected && (
                      <g>
                        {/* Bounding box */}
                        <rect
                          x={-f.w / 2}
                          y={-f.h / 2}
                          width={f.w}
                          height={f.h}
                          fill="none"
                          stroke="#00AEEF"
                          strokeWidth="2"
                          pointerEvents="none"
                        />

                        {/* Handles de escalado */}
                        {["n", "s", "e", "w", "ne", "nw", "se", "sw"].map((handle) => {
                          let x, y;
                          switch (handle) {
                            case "n":
                              x = 0;
                              y = -f.h / 2;
                              break;
                            case "s":
                              x = 0;
                              y = f.h / 2;
                              break;
                            case "e":
                              x = f.w / 2;
                              y = 0;
                              break;
                            case "w":
                              x = -f.w / 2;
                              y = 0;
                              break;
                            case "ne":
                              x = f.w / 2;
                              y = -f.h / 2;
                              break;
                            case "nw":
                              x = -f.w / 2;
                              y = -f.h / 2;
                              break;
                            case "se":
                              x = f.w / 2;
                              y = f.h / 2;
                              break;
                            case "sw":
                              x = -f.w / 2;
                              y = f.h / 2;
                              break;
                            default:
                              x = 0;
                              y = 0;
                          }

                          return (
                            <circle
                              key={handle}
                              cx={x}
                              cy={y}
                              r={4}
                              fill="#00AEEF"
                              stroke="white"
                              strokeWidth="1"
                              style={{ cursor: `${handle}-resize` }}
                              onMouseDown={(e) =>
                                startScale("furn", f.id, handle, e)
                              }
                            />
                          );
                        })}

                        {/* Handle de rotación */}
                        <circle
                          cx={0}
                          cy={-f.h / 2 - 20}
                          r={4}
                          fill="#FF6B00"
                          stroke="white"
                          strokeWidth="1"
                          style={{ cursor: "grab" }}
                          onMouseDown={(e) => startRotate("furn", f.id, e)}
                        />
                        <line
                          x1={0}
                          y1={-f.h / 2}
                          x2={0}
                          y2={-f.h / 2 - 18}
                          stroke="#FF6B00"
                          strokeWidth="1"
                          pointerEvents="none"
                        />
                      </g>
                    )}
                  </g>
                );
              })}

              {/* Indicador de snap */}
              {snapPoint && (
                <circle
                  cx={snapPoint.x}
                  cy={snapPoint.y}
                  r={DEFAULTS.snapDistance / (zoom * 2)}
                  fill="none"
                  stroke="rgba(0, 174, 239, 0.8)"
                  strokeWidth="2"
                  style={{ pointerEvents: "none" }}
                />
              )}
            </g>
          </svg>

          {/* Indicador de modo de transformación */}
          {transformMode && (
            <div className="transform-indicator">
              Modo:{" "}
              {transformMode === "move"
                ? "Mover"
                : transformMode === "scale"
                  ? "Escalar"
                  : "Rotar"}
              {transformHandle && ` (${transformHandle})`}
            </div>
          )}

          {/* Status bar */}
          <div className="editor-status">{getStatusMessage()}</div>

          {toast && <div className="toast">{toast}</div>}
        </div>

        {/* DERECHA: Panel de propiedades */}
        {propsSideOpen && (
          <PropsPanel
            selected={selObj}
            selectedKind={selected?.kind}
            onChange={updateSelected}
            wallsCount={walls.length}
            floorsCount={floors.filter((f) => f.type !== "stairs").length}
            opensCount={openings.length}
            stairsCount={floors.filter((f) => f.type === "stairs").length}
            genericCount={genericElements.length}
            activeTool={tool}
          />
        )}
      </div>
    </div>
  );
}

// =================== Componentes UI ===================
function Topbar({
  tool,
  setTool,
  downloadSVG,
  importSVG,
  zoom,
  setZoom,
  gridSize,
  setGridSize,
  showRaw,
  setShowRaw,
  rawOpacity,
  setRawOpacity,
  rawScale,
  setRawScale,
  saving,
  undo,
  redo,
  historySize,
  futureSize,
}) {
  const DRAW_TOOLS = [
    ["🖱️ Seleccionar", TOOLS.SELECT, "Seleccionar y mover elementos (S)"],
    ["✋ Pan", TOOLS.PAN, "Mover la vista del canvas (Espacio)"],
  ];
  const CREATE_TOOLS = [
    ["📏 Muro", TOOLS.WALL, "Dibujar muros punto a punto (W)"],
    ["⬜ Suelo", TOOLS.FLOOR, "Dibujar polígono de suelo (F)"],
    ["🚪 Puerta", TOOLS.DOOR, "Colocar puerta (D)"],
    ["🪟 Ventana", TOOLS.WINDOW, "Colocar ventana (V)"],
    ["🪜 Escalera", TOOLS.STAIRS, "Colocar escalera (T)"],
  ];
  const DELETE_TOOLS = [
    ["🗑️ Borrar", TOOLS.ERASE, "Eliminar elementos con clic (E)", "danger-tool"],
  ];

  return (
    <div className="topbar">
      <div className="left">
        <strong>🏗️ Editor CAD</strong>
        <span className="hint">Planos arquitectónicos</span>
      </div>

      <div className="tools">
        {/* Undo/Redo */}
        <button
          className="btn"
          onClick={undo}
          disabled={historySize === 0}
          title="Deshacer (Ctrl+Z)"
        >↩️</button>
        <button
          className="btn"
          onClick={redo}
          disabled={futureSize === 0}
          title="Rehacer (Ctrl+Y)"
        >↪️</button>

        <div className="tool-sep" />

        {DRAW_TOOLS.map(([label, val, tip]) => (
          <button
            key={val}
            className={tool === val ? "btn active" : "btn"}
            onClick={() => setTool(val)}
            title={tip}
          >
            {label}
          </button>
        ))}

        <div className="tool-sep" />

        {CREATE_TOOLS.map(([label, val, tip]) => (
          <button
            key={val}
            className={tool === val ? "btn active" : "btn"}
            onClick={() => setTool(val)}
            title={tip}
          >
            {label}
          </button>
        ))}

        <div className="tool-sep" />

        {DELETE_TOOLS.map(([label, val, tip, cls]) => (
          <button
            key={val}
            className={`btn ${cls || ""} ${tool === val ? "active" : ""}`}
            onClick={() => setTool(val)}
            title={tip}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="right">
        {/* Zoom display */}
        <div className="zoom-display">
          <button
            className="zoom-btn"
            onClick={() => setZoom((z) => clamp(z / 1.2, 0.1, 10))}
            title="Alejar"
          >−</button>
          <span className="zoom-pct">{Math.round(zoom * 100)}%</span>
          <button
            className="zoom-btn"
            onClick={() => setZoom((z) => clamp(z * 1.2, 0.1, 10))}
            title="Acercar"
          >+</button>
        </div>

        <label title="Tamaño de cuadrícula en píxeles">
          Grid{" "}
          <input
            type="number"
            value={gridSize}
            min={2}
            max={100}
            onChange={(e) =>
              setGridSize(Math.max(1, Number(e.target.value || 10)))
            }
          />
        </label>

        <label title="Mostrar/ocultar el SVG importado como base">
          <input
            type="checkbox"
            checked={showRaw}
            onChange={(e) => setShowRaw(e.target.checked)}
          />{" "}
          Base
        </label>

        {showRaw && (
          <>
            <label title="Opacidad del SVG base">
              Op.{" "}
              <input
                type="range"
                min="0"
                max="1"
                step="0.05"
                value={rawOpacity}
                onChange={(e) => setRawOpacity(Number(e.target.value))}
              />
            </label>
            <label title="Escala del SVG base">
              Esc.{" "}
              <input
                type="range"
                min="0.1"
                max="5"
                step="0.05"
                value={rawScale}
                onChange={(e) => setRawScale(Number(e.target.value))}
              />
            </label>
          </>
        )}

        <button className="btn primary" onClick={downloadSVG} disabled={saving} title="Guardar el plano como SVG">
          {saving ? "⏳ Guardando..." : "💾 Guardar"}
        </button>
        <label className="btn secondary" title="Importar un archivo SVG existente">
          📁 Importar
          <input
            type="file"
            accept=".svg, image/svg+xml"
            onChange={importSVG}
            hidden
          />
        </label>
      </div>
    </div>
  );
}

function PropsPanel({
  selected,
  selectedKind,
  onChange,
  wallsCount,
  floorsCount,
  opensCount,
  stairsCount,
  genericCount,
  activeTool,
}) {
  // Tool-specific contextual help
  const toolHelp = {
    [TOOLS.SELECT]: { icon: "🖱️", title: "Modo Selección", tips: ["Clic en un elemento para seleccionarlo", "Arrastra para mover", "Handles azules para escalar", "Handle naranja para rotar", "Delete para eliminar"] },
    [TOOLS.WALL]: { icon: "📏", title: "Dibujar Muro", tips: ["Clic para agregar puntos del muro", "Doble clic para terminar el muro", "Se conecta automáticamente a puntos cercanos (snap)", "Escape para cancelar"] },
    [TOOLS.FLOOR]: { icon: "⬜", title: "Dibujar Suelo", tips: ["Clic para agregar vértices del polígono", "Mínimo 3 puntos para cerrar", "Doble clic para terminar", "Puedes cambiar la etiqueta y el color"] },
    [TOOLS.DOOR]: { icon: "🚪", title: "Colocar Puerta", tips: ["Clic en el canvas para colocar", "Ajusta el ángulo de apertura después", "Se cambia a Selección al colocar"] },
    [TOOLS.WINDOW]: { icon: "🪟", title: "Colocar Ventana", tips: ["Clic en el canvas para colocar", "Ajusta el ancho después en propiedades"] },
    [TOOLS.STAIRS]: { icon: "🪜", title: "Colocar Escalera", tips: ["Clic en el canvas para colocar", "Arrastra los vértices para ajustar el tamaño", "Mantiene la categoría 'Stairs' del modelo"] },
    [TOOLS.ERASE]: { icon: "🗑️", title: "Modo Borrar", tips: ["Pasa el cursor sobre un elemento (se resalta en rojo)", "Clic para eliminarlo definitivamente"] },
    [TOOLS.PAN]: { icon: "✋", title: "Mover Vista", tips: ["Arrastra para desplazar el canvas", "También puedes mantener Espacio"] },
  };

  const currentHelp = toolHelp[activeTool] || toolHelp[TOOLS.SELECT];

  if (!selected)
    return (
      <aside className="props">
        <h3>📊 Panel de información</h3>

        {/* Stats */}
        <div className="props-stats">
          <div className="props-stat">
            <div className="props-stat-num">{wallsCount}</div>
            <div className="props-stat-label">Muros</div>
          </div>
          <div className="props-stat">
            <div className="props-stat-num">{floorsCount || 0}</div>
            <div className="props-stat-label">Suelos</div>
          </div>
          <div className="props-stat">
            <div className="props-stat-num">{opensCount}</div>
            <div className="props-stat-label">Aberturas</div>
          </div>
          <div className="props-stat">
            <div className="props-stat-num">{stairsCount || 0}</div>
            <div className="props-stat-label">Escaleras</div>
          </div>
        </div>

        {genericCount > 0 && (
          <p className="muted">+ {genericCount} elementos importados</p>
        )}

        {/* Contextual tool help */}
        <div className="instructions">
          <h4>{currentHelp.icon} {currentHelp.title}</h4>
          <ul>
            {currentHelp.tips.map((tip, i) => (
              <li key={i}>{tip}</li>
            ))}
          </ul>
        </div>
      </aside>
    );

  return (
    <aside className="props">
      <h3>⚙️ Propiedades</h3>
      <div className="form">
        <TextField
          label="Clase CSS (etiqueta)"
          value={selected.className || ""}
          onChange={(v) => onChange({ className: v })}
        />

        {selectedKind === "opening" && (
          <>
            <Field label="Tipo" readOnly value={selected.type === "door" ? "Puerta" : "Ventana"} />
            <div className="props-metric">
              <span>Ancho:</span>
              <strong>{pxToM(selected.w)}m</strong> ({selected.w}cm)
            </div>
            <NumberField
              label="Ancho (cm)"
              value={selected.w}
              min={40}
              max={300}
              onChange={(v) => onChange({ w: v })}
            />
            {selected.type === "door" && (
              <NumberField
                label="Apertura (deg)"
                value={selected.swing ?? 90}
                min={30}
                max={180}
                onChange={(v) => onChange({ swing: v })}
              />
            )}
            <NumberField
              label="Rotacion (deg)"
              value={selected.rot}
              min={-180}
              max={180}
              onChange={(v) => onChange({ rot: v })}
            />
            <NumberField
              label="Posicion X (cm)"
              value={Math.round(selected.x)}
              onChange={(v) => onChange({ x: v })}
            />
            <NumberField
              label="Posicion Y (cm)"
              value={Math.round(selected.y)}
              onChange={(v) => onChange({ y: v })}
            />
          </>
        )}

        {selectedKind === "furn" && (
          <>
            <SelectField
              label="Tipo de mueble"
              value={selected.kind}
              options={[
                ["bed", "🛏️ Cama"],
                ["table", "🪑 Mesa"],
                ["sofa", "🛋️ Sofá"],
                ["wc", "🚽 Inodoro"],
                ["sink", "⚪ Lavamanos"],
                ["shower", "🚿 Ducha"],
                ["kitchen", "🍳 Mód. Cocina"],
              ]}
              onChange={(v) => onChange({ kind: v })}
            />
            <NumberField
              label="Ancho (cm)"
              value={selected.w}
              min={20}
              max={400}
              onChange={(v) => onChange({ w: v })}
            />
            <NumberField
              label="Alto (cm)"
              value={selected.h}
              min={20}
              max={400}
              onChange={(v) => onChange({ h: v })}
            />
            <NumberField
              label="Rotación (°)"
              value={selected.rot}
              min={-180}
              max={180}
              onChange={(v) => onChange({ rot: v })}
            />
          </>
        )}

        {selectedKind === "wall" && (
          <>
            <div className="props-metric">
              <span>Longitud total:</span>
              <strong>{pxToM(wallTotalLength(selected.points))}m</strong>
            </div>
            <div className="props-metric">
              <span>Segmentos:</span>
              <strong>{Math.max(0, selected.points.length / 2 - 1)}</strong>
            </div>
            <NumberField
              label="Espesor (cm)"
              value={selected.thickness}
              min={5}
              max={40}
              onChange={(v) => onChange({ thickness: v })}
            />
            <p className="muted">
              Arrastra los vertices azules para editar la forma del muro. Las medidas se actualizan automaticamente.
            </p>
          </>
        )}

        {selectedKind === "floor" && selected.type === "stairs" && (
          <>
            <Field label="Tipo" readOnly value="Escalera (Stairs)" />
            <div className="props-metric">
              <span>Vertices:</span>
              <strong>{selected.points.length / 2}</strong>
            </div>
            <label className="field">
              <span>Color</span>
              <input
                type="color"
                value={selected.color || STAIR_FILL}
                onChange={(e) => onChange({ color: e.target.value })}
              />
            </label>
            <p className="muted">
              Mantiene la categoría <code>Stairs</code> del modelo. Arrastra los vértices azules para
              redimensionarla.
            </p>
          </>
        )}

        {selectedKind === "floor" && selected.type !== "stairs" && (
          <>
            <div className="props-metric">
              <span>Area:</span>
              <strong>{polygonAreaM2(selected.points)} m2</strong>
            </div>
            <div className="props-metric">
              <span>Vertices:</span>
              <strong>{selected.points.length / 2}</strong>
            </div>
            <SelectField
              label="Tipo de habitación"
              value={subtypeFromClass(selected.className) || ""}
              options={[
                ["", "— Sin categoría —"],
                ...ROOM_CATEGORIES.map((c) => [c.subtype, c.es]),
              ]}
              onChange={(v) => {
                const cat = ROOM_CATEGORIES.find((c) => c.subtype === v);
                if (cat) onChange({ className: `Space ${cat.subtype}`, label: cat.es, color: cat.color });
                else onChange({ className: "" });
              }}
            />
            <TextField
              label="Etiqueta del suelo"
              value={selected.label || ""}
              onChange={(v) => onChange({ label: v })}
            />
            <label className="field">
              <span>Color del suelo</span>
              <input
                type="color"
                value={selected.color || "#eeeeee"}
                onChange={(e) => onChange({ color: e.target.value })}
              />
            </label>
            <p className="muted">
              Elige el tipo de habitación (categoría del modelo) y el color se ajusta solo. Puedes
              redimensionar el suelo arrastrando sus vértices azules.
            </p>
          </>
        )}

        {selectedKind === "generic" && (
          <>
            <Field label="Tipo SVG" readOnly value={selected.tag} />
            <p className="muted">
              💡 Elemento SVG importado. Puedes moverlo y asignarle clases CSS para identificarlo.
            </p>
          </>
        )}
      </div>
    </aside>
  );
}

// --- Controles de Formulario ---
function Field({ label, value, readOnly }) {
  return (
    <label className="field">
      <span>{label}</span>
      <input value={value} readOnly={readOnly} />
    </label>
  );
}
function TextField({ label, value, onChange }) {
  return (
    <label className="field">
      <span>{label}</span>
      <input
        type="text"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );
}
function NumberField({ label, value, onChange, min, max }) {
  return (
    <label className="field">
      <span>{label}</span>
      <input
        type="number"
        value={value}
        min={min}
        max={max}
        onChange={(e) => onChange(Number(e.target.value))}
      />
    </label>
  );
}
function SelectField({ label, value, onChange, options }) {
  return (
    <label className="field">
      <span>{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map(([v, l]) => (
          <option value={v} key={v}>
            {l}
          </option>
        ))}
      </select>
    </label>
  );
}

// =================== Componentes de Dibujo ===================
function HighlightBBox({ points }) {
  if (!points || points.length < 2) return null;
  const xs = points.filter((_, i) => i % 2 === 0);
  const ys = points.filter((_, i) => i % 2 === 1);
  const minx = Math.min(...xs),
    maxx = Math.max(...xs);
  const miny = Math.min(...ys),
    maxy = Math.max(...ys);
  return (
    <rect
      x={minx}
      y={miny}
      width={maxx - minx}
      height={maxy - miny}
      fill="none"
      stroke="#00AEEF"
      strokeWidth="2"
      pointerEvents="none"
    />
  );
}

function DoorShape({ w, swing = 90, stroke = DOOR_COLOR }) {
  // Símbolo arquitectónico de puerta: bisagra en el origen, hoja (panel)
  // perpendicular al muro y arco de barrido (cuarto de círculo) en café.
  const r = w;
  const a0 = -Math.PI / 2;                          // hoja "hacia arriba"
  const a1 = a0 + (swing * Math.PI) / 180;          // fin del barrido
  const sx = Math.cos(a0) * r, sy = Math.sin(a0) * r; // (0, -r)
  const ex = Math.cos(a1) * r, ey = Math.sin(a1) * r;
  const largeArc = swing > 180 ? 1 : 0;
  return (
    <g>
      {/* sector tenue */}
      <path
        d={`M 0 0 L ${sx} ${sy} A ${r} ${r} 0 ${largeArc} 1 ${ex} ${ey} Z`}
        fill={stroke}
        fillOpacity="0.10"
        stroke="none"
      />
      {/* hoja de la puerta */}
      <line x1="0" y1="0" x2={sx} y2={sy} stroke={stroke} strokeWidth="5" strokeLinecap="round" />
      {/* arco de apertura */}
      <path
        d={`M ${sx} ${sy} A ${r} ${r} 0 ${largeArc} 1 ${ex} ${ey}`}
        fill="none"
        stroke={stroke}
        strokeWidth="2.5"
      />
      {/* bisagra */}
      <circle cx="0" cy="0" r="3.5" fill={stroke} />
    </g>
  );
}

function WindowShape({ w, h, stroke = WINDOW_COLOR }) {
  return (
    <g>
      <line
        x1={-w / 2}
        y1="0"
        x2={w / 2}
        y2="0"
        stroke={stroke}
        strokeWidth={h}
      />
      <line
        x1={-w / 2}
        y1={-h / 2}
        x2={w / 2}
        y2={-h / 2}
        stroke="#fff"
        strokeWidth="1"
      />
      <line
        x1={-w / 2}
        y1={h / 2}
        x2={w / 2}
        y2={h / 2}
        stroke="#fff"
        strokeWidth="1"
      />
    </g>
  );
}

function FurnitureShape({ kind, w, h, stroke = "#111" }) {
  const x0 = -w / 2,
    y0 = -h / 2;
  const commonProps = { stroke, fill: "#f7f7f7" };
  switch (kind) {
    case "bed":
      return (
        <g>
          <rect x={x0} y={y0} width={w} height={h} {...commonProps} />
          <rect x={x0} y={y0} width={w} height={h * 0.25} {...commonProps} />
        </g>
      );
    case "table":
      return <rect x={x0} y={y0} width={w} height={h} rx="6" {...commonProps} />;
    case "sofa":
      return (
        <g>
          <rect x={x0} y={y0} width={w} height={h} rx="10" {...commonProps} />
          <rect
            x={x0 + 8}
            y={y0 + 8}
            width={w - 16}
            height={h - 16}
            fill="none"
            stroke={stroke}
          />
        </g>
      );
    case "wc":
      return (
        <g>
          <ellipse
            cx={0}
            cy={0}
            rx={w / 2}
            ry={h / 2}
            {...commonProps}
          />
          <rect
            x={-w / 4}
            y={-h / 2}
            width={w / 2}
            height={h / 4}
            {...commonProps}
          />
        </g>
      );
    case "sink":
      return (
        <rect
          x={x0}
          y={y0}
          width={w}
          height={h}
          rx="5"
          {...commonProps}
        />
      );
    case "shower":
      return (
        <g>
          <rect
            x={x0}
            y={y0}
            width={w}
            height={h}
            rx="10"
            {...commonProps}
          />
          <circle
            cx={0}
            cy={0}
            r={w / 6}
            fill="none"
            stroke={stroke}
          />
        </g>
      );
    default:
      return (
        <rect
          x={x0}
          y={y0}
          width={w}
          height={h}
          {...commonProps}
        />
      );
  }
}

// =================== Utils ===================
function toPairString(arr) {
  return arr
    .map((_, i) => (i % 2 === 0 ? `${arr[i]},${arr[i + 1]}` : null))
    .filter(Boolean)
    .join(" ");
}

function buildSVG({ walls, floors, openings, furn, genericElements, gridSize, svgSize, defs }) {
  const renderGroup = (items, renderer) => items.map(renderer).join("\n");
  const size = svgSize || { width: 1600, height: 1000, viewBox: "0 0 1600 1000" };
  const defsBlock = defs ? `<defs>${defs}</defs>` : "";

  // Convierte un segmento de muro (dos puntos + espesor) al polígono rectangular de 4 vértices.
  // El parser de Unity/VR requiere <polygon> dentro de cada grupo Wall.
  const wallSegmentPolygon = (x0, y0, x1, y1, thickness) => {
    const dx = x1 - x0, dy = y1 - y0;
    const len = Math.sqrt(dx * dx + dy * dy);
    if (len === 0) return null;
    const hx = (-dy / len) * (thickness / 2);
    const hy = (dx / len) * (thickness / 2);
    return `${(x0 + hx).toFixed(2)},${(y0 + hy).toFixed(2)} ${(x1 + hx).toFixed(2)},${(y1 + hy).toFixed(2)} ${(x1 - hx).toFixed(2)},${(y1 - hy).toFixed(2)} ${(x0 - hx).toFixed(2)},${(y0 - hy).toFixed(2)}`;
  };

  // Un segmento por grupo para que el parser de Unity pueda extraer cada pared individualmente.
  const wallsHtml = walls.flatMap((w) => {
    const cls = (w.className || "").includes("Wall") ? w.className : "Wall StructuralWall";
    const segs = [];
    for (let i = 0; i + 3 < w.points.length; i += 2) {
      const x0 = w.points[i], y0 = w.points[i + 1];
      const x1 = w.points[i + 2], y1 = w.points[i + 3];
      const polyPts = wallSegmentPolygon(x0, y0, x1, y1, w.thickness);
      if (!polyPts) continue;
      const segIdx = i / 2;
      const segId = segIdx === 0 ? w.id : `${w.id}_s${segIdx}`;
      segs.push(
        `<g class="${cls}" id="${segId}" data-kind="wall" data-id="${segId}" data-thickness="${w.thickness}" data-points="${x0},${y0},${x1},${y1}">` +
        `<polygon points="${polyPts}" fill="#111" stroke="none" /></g>`
      );
    }
    return segs;
  }).join("\n");

  return `<?xml version="1.0" encoding="UTF-8"?>
<svg width="${size.width}" height="${size.height}" viewBox="${size.viewBox}" xmlns="http://www.w3.org/2000/svg">
  <!-- Generado por SVG Floorplan Editor | unidad = cm | grid=${gridSize}cm -->
  ${defsBlock}
  <g id="Model">
    <g class="Floor">
      <g class="Floorplan" id="Floor_0">
${renderGroup(
    floors,
    (f) => {
      const cx = f.points.filter((_, i) => i % 2 === 0).reduce((a, b) => a + b, 0) / (f.points.length / 2);
      const cy = f.points.filter((_, i) => i % 2 === 1).reduce((a, b) => a + b, 0) / (f.points.length / 2);
      if (f.type === "stairs") {
        const xs = f.points.filter((_, i) => i % 2 === 0);
        const ys = f.points.filter((_, i) => i % 2 === 1);
        const bx1 = Math.min(...xs), bx2 = Math.max(...xs), by1 = Math.min(...ys), by2 = Math.max(...ys);
        const bw = bx2 - bx1, bh = by2 - by1, n = 6;
        let steps = "";
        for (let s = 1; s < n; s++) {
          if (bw >= bh) { const sx = bx1 + (bw * s) / n; steps += `<line x1="${sx}" y1="${by1}" x2="${sx}" y2="${by2}" stroke="${STAIR_LINE}" stroke-width="0.7" />`; }
          else { const sy = by1 + (bh * s) / n; steps += `<line x1="${bx1}" y1="${sy}" x2="${bx2}" y2="${sy}" stroke="${STAIR_LINE}" stroke-width="0.7" />`; }
        }
        return `<g data-kind="floor" data-type="stairs" class="${f.className || "Stairs Standard"}" data-id="${f.id}" data-label="${f.label || "Escalera"}" data-color="${f.color || STAIR_FILL}" data-points="${f.points.join(",")}"><polygon points="${toPairString(f.points)}" fill="${f.color || STAIR_FILL}" stroke="${STAIR_LINE}" stroke-width="1" />${steps}<text x="${cx}" y="${cy}" text-anchor="middle" dominant-baseline="middle" font-size="10" font-weight="600" fill="#5a3e1b">Escalera</text></g>`;
      }
      const area = polygonAreaM2(f.points);
      const nameLabel = f.label
        ? `<g class="NameLabel"><text x="${cx}" y="${cy - 6}" text-anchor="middle" dominant-baseline="middle" font-size="12" font-weight="600" fill="#222" font-family="sans-serif">${f.label}</text>` +
          `<text x="${cx}" y="${cy + 10}" text-anchor="middle" dominant-baseline="middle" font-size="10" font-weight="700" fill="#2b5748" font-family="sans-serif">${area} m²</text></g>`
        : "";
      return `<g data-kind="floor" class="${f.className || ""}" data-id="${f.id}" data-label="${f.label || ""}" data-color="${f.color || ""}" data-points="${f.points.join(",")}"><polygon points="${toPairString(f.points)}" fill="${f.color || "#eeeeee"}" stroke="none" />${nameLabel}</g>`;
    }
  )}
${wallsHtml}
${renderGroup(
    openings,
    (o) => {
      let body;
      if (o.type === "door") {
        const r = o.w;
        const a0 = -Math.PI / 2;
        const a1 = a0 + ((o.swing || 90) * Math.PI) / 180;
        const sx = 0, sy = -r;
        const ex = Math.cos(a1) * r, ey = Math.sin(a1) * r;
        const la = (o.swing || 90) > 180 ? 1 : 0;
        body = `<line x1="0" y1="0" x2="${sx}" y2="${sy}" stroke="${DOOR_COLOR}" stroke-width="5" stroke-linecap="round" />` +
          `<path d="M ${sx} ${sy} A ${r} ${r} 0 ${la} 1 ${ex} ${ey}" fill="none" stroke="${DOOR_COLOR}" stroke-width="2.5" />` +
          `<circle cx="0" cy="0" r="3.5" fill="${DOOR_COLOR}" />`;
      } else {
        body = `<line x1="${-o.w / 2}" y1="0" x2="${o.w / 2}" y2="0" stroke="${WINDOW_COLOR}" stroke-width="${o.h}" />` +
          `<line x1="${-o.w / 2}" y1="${-o.h / 2}" x2="${o.w / 2}" y2="${-o.h / 2}" stroke="#fff" stroke-width="1" />` +
          `<line x1="${-o.w / 2}" y1="${o.h / 2}" x2="${o.w / 2}" y2="${o.h / 2}" stroke="#fff" stroke-width="1" />`;
      }
      return `<g data-kind="opening" class="${o.className || ""}" data-id="${o.id}" data-type="${o.type}" data-x="${o.x}" data-y="${o.y}" data-w="${o.w}" data-h="${o.h}" data-rot="${o.rot}"${o.swing ? ` data-swing="${o.swing}"` : ""} transform="translate(${o.x} ${o.y}) rotate(${o.rot})">${body}</g>`;
    }
  )}
${renderGroup(
    genericElements,
    (g) =>
      `<g data-kind="generic" class="${g.className || ""}" data-id="${g.id
      }" transform="${g.transform}">${g.outerHTML}</g>`
  )}
      </g>
    </g>
  </g>
</svg>`;
}

function FurnitureShapeSVG(f) {
  const x0 = -f.w / 2,
    y0 = -f.h / 2;
  switch (f.kind) {
    case "bed":
      return `<rect x="${x0}" y="${y0}" width="${f.w}" height="${f.h}" stroke="#111" fill="#f7f7f7" />
              <rect x="${x0}" y="${y0}" width="${f.w}" height="${f.h * 0.25
        }" stroke="#111" fill="#f7f7f7" />`;
    case "table":
      return `<rect x="${x0}" y="${y0}" width="${f.w}" height="${f.h}" rx="6" stroke="#111" fill="#f7f7f7" />`;
    case "sofa":
      return `<rect x="${x0}" y="${y0}" width="${f.w}" height="${f.h}" rx="10" stroke="#111" fill="#f7f7f7" />
              <rect x="${x0 + 8}" y="${y0 + 8}" width="${f.w - 16
        }" height="${f.h - 16}" fill="none" stroke="#111" />`;
    case "wc":
      return `<ellipse cx="0" cy="0" rx="${f.w / 2}" ry="${f.h / 2
        }" stroke="#111" fill="#f7f7f7" />
              <rect x="${-f.w / 4}" y="${-f.h / 2}" width="${f.w / 2
        }" height="${f.h / 4}" stroke="#111" fill="#f7f7f7" />`;
    case "sink":
      return `<rect x="${x0}" y="${y0}" width="${f.w}" height="${f.h}" rx="5" stroke="#111" fill="#f7f7f7" />`;
    case "shower":
      return `<rect x="${x0}" y="${y0}" width="${f.w}" height="${f.h}" rx="10" stroke="#111" fill="#f7f7f7" />
              <circle cx="0" cy="0" r="${f.w / 6
        }" fill="none" stroke="#111" />`;
    default:
      return `<rect x="${x0}" y="${y0}" width="${f.w}" height="${f.h}" stroke="#111" fill="#f7f7f7" />`;
  }
}
