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
  FURNITURE: "furniture",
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

  // Toast
  const [toast, setToast] = useState(null);
  const toastTimer = useRef(null);
  const showToast = (t) => {
    if (toastTimer.current) clearTimeout(toastTimer.current);
    setToast(t);
    toastTimer.current = setTimeout(() => setToast(null), 3000);
  };
  useEffect(() => () => toastTimer.current && clearTimeout(toastTimer.current), []);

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
  }, [selected, walls, openings, furn, genericElements]);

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
    if (e.key.toLowerCase() === "m") setTool(TOOLS.FURNITURE);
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
        className: "",
      }),
      [TOOLS.WINDOW]: () => ({
        id: UID(),
        type: "window",
        x: p.x,
        y: p.y,
        w: DEFAULTS.windowWidth,
        h: DEFAULTS.windowHeight / 10,
        rot: 0,
        className: "",
      }),
      [TOOLS.FURNITURE]: () => ({
        id: UID(),
        kind: "bed",
        x: p.x,
        y: p.y,
        w: 200,
        h: 160,
        rot: 0,
        className: "",
      }),
    };
    if (placeableTools[tool]) {
      const item = placeableTools[tool]();
      item.x = snap(item.x, gridSize);
      item.y = snap(item.y, gridSize);
      const targetArray = tool === TOOLS.FURNITURE ? setFurn : setOpenings;
      const kind = tool === TOOLS.FURNITURE ? "furn" : "opening";
      saveHistory();
      targetArray((arr) => [...arr, item]);
      setSelected({ kind, id: item.id });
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
        const { initialX, initialY, initialTransformX, initialTransformY } = transformState.current;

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
          return item;
        };

        if (kind === "opening") setOpenings((arr) => arr.map(updater));
        if (kind === "furn") setFurn((arr) => arr.map(updater));
        if (kind === "generic") setGenericElements((arr) => arr.map(updater));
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

      const { type, kind, id, initialX, initialY } = transformState.current;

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
          return item;
        };

        if (kind === "opening") setOpenings((arr) => arr.map(finalUpdater));
        if (kind === "furn") setFurn((arr) => arr.map(finalUpdater));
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
        showToast("SVG inválido");
        return;
      }

      doc = sanitizeSvgDocument(doc);
      const prefix = `imp${UID()}`;
      const { defs, inner } = namespaceAndSerialize(doc, prefix);
      setRawSvgDefs(defs);
      setRawSvgInner(inner);
      setShowRaw(true);

      // Limpiamos el estado anterior
      setWalls([]);
      setFloors([]);
      setOpenings([]);
      setFurn([]);
      setGenericElements([]);

      const newGenericElements = [];
      doc.querySelectorAll("rect, path, circle, ellipse, line, polyline, polygon, g").forEach((el) => {
        if (el.closest("defs")) return;

        const id = el.getAttribute("id") || `g-${UID()}`;
        el.setAttribute("id", id);

        let bbox = null;
        try {
          bbox = el.getBBox();
        } catch (e) { }

        newGenericElements.push({
          id,
          kind: "generic",
          tag: el.tagName,
          outerHTML: el.outerHTML,
          className: el.getAttribute("class") || "",
          transform: el.getAttribute("transform") || "",
          transform_x: 0,
          transform_y: 0,
          bbox,
        });
      });
      setGenericElements(newGenericElements);

      // Parser numérico más seguro
      const asNum = (v) => {
        const num = parseFloat(v);
        return isNaN(num) ? 0 : num;
      };

      let nwalls = [...doc.querySelectorAll("g[data-kind='wall']")].map((g) => ({
        id: g.getAttribute("data-id") || UID(),
        points: (g.getAttribute("data-points") || "")
          .split(",")
          .map(asNum)
          .filter((n) => !isNaN(n)),
        thickness: asNum(g.getAttribute("data-thickness")) || DEFAULTS.wallThickness,
        className: g.getAttribute("class") || "",
      }));

      // Si no hay muros en formato propio, intentar extraer de elementos genéricos
      if (nwalls.length === 0) {
        const wFromPoly = (el, thickness) => ({
          id: UID(),
          points: (el.getAttribute("points") || "")
            .trim()
            .split(/\s+/)
            .map((p) => p.split(",").map(asNum))
            .flat(),
          thickness,
          className: el.getAttribute("class") || "",
        });
        const wFromLine = (el, thickness) => ({
          id: UID(),
          points: [
            asNum(el.getAttribute("x1")),
            asNum(el.getAttribute("y1")),
            asNum(el.getAttribute("x2")),
            asNum(el.getAttribute("y2")),
          ],
          thickness,
          className: el.getAttribute("class") || "",
        });

        const importedWalls = [];
        doc.querySelectorAll("polyline, line").forEach((el) => {
          const thickness = asNum(el.getAttribute("stroke-width")) || DEFAULTS.wallThickness;
          if (el.tagName === "polyline") importedWalls.push(wFromPoly(el, thickness));
          if (el.tagName === "line") importedWalls.push(wFromLine(el, thickness));
        });
        nwalls = importedWalls;
      }

      setWalls(nwalls);
      setFloors([]);
      setOpenings([]);
      setFurn([]);
      showToast(`Importados ${nwalls.length} muros y ${newGenericElements.length} elementos.`);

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
    const svg = buildSVG({ walls, floors, openings, furn, genericElements, gridSize });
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

    const newComponent = {
      id: UID(),
      ...props,
      x: snap(centerX, gridSize),
      y: snap(centerY, gridSize),
      rot: 0,
      className: "",
    };

    if (kind === "opening") {
      saveHistory();
      setOpenings((arr) => [...arr, newComponent]);
    } else if (kind === "furn") {
      saveHistory();
      setFurn((arr) => [...arr, newComponent]);
    }
    setSelected({ kind, id: newComponent.id });
  };

  // =================== Render ===================
  return (
    <div className="svg-editor">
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
      />

      <div className="editor-body">
        {/* IZQUIERDA: Paleta */}
        <ComponentPalette onAddComponent={handleAddComponent} />

        {/* CENTRO: Canvas */}
        <div
          ref={stageRef}
          className="canvas-wrap"
          onMouseMove={onMouseMove}
          onMouseUp={onMouseUp}
          style={{ touchAction: "none" }}
        >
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

              {/* Muros existentes */}
              {floors.map((f) => {
                const isSelected = selected?.id === f.id;
                const isHoveredForDelete = hoveredForDelete?.id === f.id;
                return (
                  <g
                    key={f.id}
                    className={f.className}
                    onMouseDown={(e) => startMove("floor", f.id, e)}
                    onMouseEnter={() =>
                      setHoveredForDelete({ kind: "floor", id: f.id })
                    }
                    onMouseLeave={() => setHoveredForDelete(null)}
                  >
                    <polygon
                      points={toPairString(f.points)}
                      fill={f.color || "#eeeeee"}
                      stroke={isHoveredForDelete ? "#ff0000" : "#999"}
                      strokeWidth="1"
                      opacity="0.5"
                    />
                    {/* Label del suelo */}
                    {f.label && (
                      <text
                        x={
                          f.points.filter((_, i) => i % 2 === 0).reduce((a, b) => a + b, 0) /
                          (f.points.length / 2)
                        }
                        y={
                          f.points.filter((_, i) => i % 2 === 1).reduce((a, b) => a + b, 0) /
                          (f.points.length / 2)
                        }
                        textAnchor="middle"
                        dominantBaseline="middle"
                        fontSize="14"
                        fill="#333"
                        style={{ pointerEvents: "none", userSelect: "none" }}
                      >
                        {f.label}
                      </text>
                    )}
                    {isSelected && <HighlightBBox points={f.points} />}
                  </g>
                );
              })}

              {/* Suelo en edición */}
              {draftFloor && (
                <g>
                  <polygon
                    points={toPairString(draftFloor.points)}
                    fill={draftFloor.color || "#eeeeee"}
                    stroke="#666"
                    strokeWidth="1"
                    strokeDasharray="4 4"
                    opacity="0.5"
                    style={{ pointerEvents: "none" }}
                  />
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
                    onMouseDown={(e) => startMove("wall", w.id, e)}
                    onMouseEnter={() =>
                      setHoveredForDelete({ kind: "wall", id: w.id })
                    }
                    onMouseLeave={() => setHoveredForDelete(null)}
                  >
                    <polyline
                      points={toPairString(w.points)}
                      fill="none"
                      stroke={isHoveredForDelete ? "#ff0000" : "#111"}
                      strokeWidth={w.thickness}
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                    {isSelected && <HighlightBBox points={w.points} />}
                    {isSelected &&
                      w.points.map(
                        (_, i) =>
                          i % 2 === 0 && (
                            <circle
                              key={i}
                              cx={w.points[i]}
                              cy={w.points[i + 1]}
                              r="5"
                              fill="#00AEEF"
                            />
                          )
                      )}
                  </g>
                );
              })}

              {/* Muro en edición */}
              {draftWall && (
                <polyline
                  points={toPairString(draftWall.points)}
                  fill="none"
                  stroke="#666"
                  strokeWidth={draftWall.thickness}
                  strokeDasharray="6 6"
                  style={{ pointerEvents: "none" }}
                />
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
                        stroke={isHoveredForDelete ? "#ff0000" : "#111"}
                      />
                    ) : (
                      <WindowShape
                        w={o.w}
                        h={o.h}
                        stroke={isHoveredForDelete ? "#ff0000" : "#0A74DA"}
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

          {toast && <div className="toast">{toast}</div>}
        </div>

        {/* DERECHA: Panel de propiedades */}
        {propsSideOpen && (
          <PropsPanel
            selected={selObj}
            selectedKind={selected?.kind}
            onChange={updateSelected}
            wallsCount={walls.length}
            opensCount={openings.length}
            furnCount={furn.length}
            genericCount={genericElements.length}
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
}) {
  const TOOLS_BUTTONS = [
    ["Seleccionar", TOOLS.SELECT],
    ["Pan", TOOLS.PAN],
    ["Muro", TOOLS.WALL],
    ["Suelo", TOOLS.FLOOR],
    ["Puerta", TOOLS.DOOR],
    ["Ventana", TOOLS.WINDOW],
    ["Mueble", TOOLS.FURNITURE],
    ["Borrar", TOOLS.ERASE],
  ];
  return (
    <div className="topbar">
      <div className="left">
        <strong>🏗️ Editor de Planos Arquitectónicos</strong>
        <span className="hint">
          S: Seleccionar | W: Muro | D: Puerta | V: Ventana | M: Mueble | E: Borrar
          | Espacio: Pan | Rueda: Zoom
        </span>
      </div>
      <div className="tools">
        {TOOLS_BUTTONS.map(([label, val]) => (
          <button
            key={val}
            className={tool === val ? "btn active" : "btn"}
            onClick={() => setTool(val)}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="right">
        <label>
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
        <label>
          <input
            type="checkbox"
            checked={showRaw}
            onChange={(e) => setShowRaw(e.target.checked)}
          />{" "}
          Mostrar SVG
        </label>
        {showRaw && (
          <>
            <label>
              Opacidad{" "}
              <input
                type="range"
                min="0"
                max="1"
                step="0.05"
                value={rawOpacity}
                onChange={(e) => setRawOpacity(Number(e.target.value))}
              />
            </label>
            <label>
              Escala{" "}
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
        <button className="btn" onClick={downloadSVG} disabled={saving}>
          {saving ? "💾 Guardando..." : "💾 Guardar"}
        </button>
        <label className="btn secondary">
          📁 Importar SVG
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
  furnCount,
  genericCount,
}) {
  if (!selected)
    return (
      <aside className="props">
        <h3>📊 Propiedades</h3>
        <p className="muted">
          Paredes: {wallsCount} · Suelos: {floorsCount} · Aberturas: {opensCount} · Muebles: {furnCount} ·
          Elementos: {genericCount}
        </p>
        <p>Selecciona un elemento para ver sus propiedades.</p>
        <div className="instructions">
          <h4>🎯 Instrucciones:</h4>
          <ul>
            <li>
              <strong>Mover:</strong> Arrastra el elemento
            </li>
            <li>
              <strong>Escalar:</strong> Usa los handles azules
            </li>
            <li>
              <strong>Rotar:</strong> Usa el handle naranja
            </li>
            <li>
              <strong>Eliminar:</strong> Presiona Delete
            </li>
          </ul>
        </div>
      </aside>
    );

  return (
    <aside className="props">
      <h3>⚙️ Propiedades</h3>
      <div className="form">
        <TextField
          label="Clase CSS"
          value={selected.className || ""}
          onChange={(v) => onChange({ className: v })}
        />

        {selectedKind === "opening" && (
          <>
            <Field label="Tipo" readOnly value={selected.type} />
            <NumberField
              label="Ancho (cm)"
              value={selected.w}
              min={40}
              max={300}
              onChange={(v) => onChange({ w: v })}
            />
            {selected.type === "door" && (
              <NumberField
                label="Apertura (°)"
                value={selected.swing ?? 90}
                min={30}
                max={180}
                onChange={(v) => onChange({ swing: v })}
              />
            )}
            <NumberField
              label="Rotación (°)"
              value={selected.rot}
              min={-180}
              max={180}
              onChange={(v) => onChange({ rot: v })}
            />
          </>
        )}

        {selectedKind === "furn" && (
          <>
            <SelectField
              label="Mueble"
              value={selected.kind}
              options={[
                ["bed", "Cama"],
                ["table", "Mesa"],
                ["sofa", "Sofá"],
                ["wc", "Inodoro"],
                ["sink", "Lavamanos"],
                ["shower", "Ducha"],
                ["kitchen", "Mód. Cocina"],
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
            <NumberField
              label="Espesor (cm)"
              value={selected.thickness}
              min={5}
              max={40}
              onChange={(v) => onChange({ thickness: v })}
            />
            <p className="muted">
              * La edición de vértices individuales se añadirá en una futura versión.
            </p>
          </>
        )}

        {selectedKind === "floor" && (
          <>
            <TextField
              label="Etiqueta"
              value={selected.label || ""}
              onChange={(v) => onChange({ label: v })}
            />
            <label className="field">
              <span>Color</span>
              <input
                type="color"
                value={selected.color || "#eeeeee"}
                onChange={(e) => onChange({ color: e.target.value })}
              />
            </label>
            <p className="muted">
              * Doble clic para terminar de dibujar un suelo.
            </p>
          </>
        )}

        {selectedKind === "generic" && (
          <>
            <Field label="Tipo" readOnly value={selected.tag} />
            <p className="muted">
              * Elemento SVG genérico. Puedes moverlo y asignarle clases CSS.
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

function DoorShape({ w, swing, stroke = "#111" }) {
  const r = w;
  const endAngle = (swing * Math.PI) / 180;
  const ex = Math.cos(endAngle) * r;
  const ey = Math.sin(endAngle) * r;
  const largeArc = swing > 180 ? 1 : 0;
  return (
    <g>
      <line x1="0" y1="0" x2={w} y2="0" stroke={stroke} strokeWidth="4" />
      <path
        d={`M 0 0 A ${r} ${r} 0 ${largeArc} 1 ${ex} ${ey}`}
        fill="none"
        stroke={stroke}
        strokeWidth="2"
      />
    </g>
  );
}

function WindowShape({ w, h, stroke = "#0A74DA" }) {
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

function buildSVG({ walls, floors, openings, furn, genericElements, gridSize }) {
  const renderGroup = (items, renderer) => items.map(renderer).join("\n");

  return `<?xml version="1.0" encoding="UTF-8"?>
<svg width="1600" height="1000" viewBox="0 0 1600 1000" xmlns="http://www.w3.org/2000/svg">
  <!-- Generado por SVG Floorplan Editor | unidad = cm | grid=${gridSize}cm -->
  <g id="scene">
${renderGroup(
    floors,
    (f) =>
      `<g data-kind="floor" class="${f.className || ""}" data-id="${f.id}" data-label="${f.label || ""
      }" data-color="${f.color || ""}" data-points="${f.points.join(",")}">
      <polygon points="${toPairString(f.points)}" fill="${f.color || "#eeeeee"
      }" stroke="none" opacity="0.5" />
      ${f.label
        ? `<text x="${f.points.filter((_, i) => i % 2 === 0).reduce((a, b) => a + b, 0) /
        (f.points.length / 2)
        }" y="${f.points.filter((_, i) => i % 2 === 1).reduce((a, b) => a + b, 0) /
        (f.points.length / 2)
        }" text-anchor="middle" dominant-baseline="middle" font-size="14" fill="#333" font-family="sans-serif">${f.label
        }</text>`
        : ""
      }
    </g>`
  )}
${renderGroup(
    walls,
    (w) =>
      `<g data-kind="wall" class="${w.className || ""}" data-id="${w.id}" data-thickness="${w.thickness
      }" data-points="${w.points.join(",")}"><polyline points="${toPairString(
        w.points
      )}" fill="none" stroke="#111" stroke-width="${w.thickness
      }" stroke-linecap="round" stroke-linejoin="round"/></g>`
  )}
${renderGroup(
    openings,
    (o) =>
      `<g data-kind="opening" class="${o.className || ""}" data-id="${o.id
      }" data-type="${o.type}" data-x="${o.x}" data-y="${o.y}" data-w="${o.w
      }" data-h="${o.h}" data-rot="${o.rot}"${o.swing ? ` data-swing="${o.swing}"` : ""
      } transform="translate(${o.x} ${o.y
      }) rotate(${o.rot})">${o.type === "door"
        ? `<line x1="0" y1="0" x2="${o.w}" y2="0" stroke="#111" stroke-width="4" />
     <path d="M 0 0 A ${o.w} ${o.w} 0 ${o.swing > 180 ? 1 : 0
        } 1 ${Math.cos((o.swing * Math.PI) / 180) * o.w} ${Math.sin((o.swing * Math.PI) / 180) * o.w
        }" fill="none" stroke="#111" stroke-width="2" />`
        : `<line x1="${-o.w / 2}" y1="0" x2="${o.w / 2
        }" y2="0" stroke="#0A74DA" stroke-width="${o.h}" />
     <line x1="${-o.w / 2}" y1="${-o.h / 2}" x2="${o.w / 2
        }" y2="${-o.h / 2}" stroke="#fff" stroke-width="1" />
     <line x1="${-o.w / 2}" y1="${o.h / 2}" x2="${o.w / 2
        }" y2="${o.h / 2}" stroke="#fff" stroke-width="1" />`
      }
    </g>`
  )}
${renderGroup(
    furn,
    (f) =>
      `<g data-kind="furn" class="${f.className || ""}" data-id="${f.id
      }" data-type="${f.kind}" data-x="${f.x}" data-y="${f.y}" data-w="${f.w
      }" data-h="${f.h}" data-rot="${f.rot}" transform="translate(${f.x} ${f.y
      }) rotate(${f.rot})">${FurnitureShapeSVG(f)}</g>`
  )}
${renderGroup(
    genericElements,
    (g) =>
      `<g data-kind="generic" class="${g.className || ""}" data-id="${g.id
      }" transform="${g.transform}">${g.outerHTML}</g>`
  )}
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
