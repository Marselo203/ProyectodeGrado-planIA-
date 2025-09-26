-- Extensiones
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- 1) Núcleo de proyectos/planes
CREATE TABLE projects (
  id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  name          TEXT NOT NULL,
  client        TEXT,
  created_by    UUID,
  created_at    TIMESTAMP DEFAULT now()
);

-- Archivo raster/vector original (PNG/SVG/DXF) ligado al plan
CREATE TABLE assets (
  id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  project_id    UUID REFERENCES projects(id) ON DELETE CASCADE,
  kind          TEXT CHECK (kind IN ('image','svg','dxf','json')),
  path          TEXT NOT NULL,          -- ruta o URL
  width_px      INT,
  height_px     INT,
  dpi           INT,
  checksum      TEXT,
  metadata      JSONB DEFAULT '{}',
  created_at    TIMESTAMP DEFAULT now()
);

-- Un “plan” es la entidad editable; tiene versiones
CREATE TABLE plans (
  id               UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  project_id       UUID REFERENCES projects(id) ON DELETE CASCADE,
  name             TEXT NOT NULL,
  base_asset_id    UUID REFERENCES assets(id),
  version          INT NOT NULL DEFAULT 1,
  scale_m_per_px   NUMERIC,             -- p.ej. 0.01 m/px
  origin           geometry(Point, 0),   -- origen local opcional
  rotation_deg     NUMERIC DEFAULT 0,
  status           TEXT CHECK (status IN ('draft','analyzed','approved')) DEFAULT 'draft',
  metadata         JSONB DEFAULT '{}',
  created_at       TIMESTAMP DEFAULT now()
);

-- 2) Catálogos
CREATE TABLE room_types (
  id   SERIAL PRIMARY KEY,
  code TEXT UNIQUE NOT NULL,         -- 'bed','bath','kitchen','living', etc.
  name TEXT NOT NULL
);

CREATE TABLE door_types (
  id   SERIAL PRIMARY KEY,
  code TEXT UNIQUE NOT NULL,         -- 'batiente','corrediza','pivotante', etc.
  name TEXT NOT NULL
);

CREATE TABLE window_types (
  id   SERIAL PRIMARY KEY,
  code TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL
);

-- 3) Geometría vectorial del plano (núcleo editable)

-- Espacios (habitaciones/ambientes) como POLYGON
CREATE TABLE spaces (
  id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  plan_id       UUID REFERENCES plans(id) ON DELETE CASCADE,
  room_type_id  INT REFERENCES room_types(id),
  name          TEXT,                -- opcional: “Dormitorio 1”
  level         INT DEFAULT 0,       -- piso/nivel
  height_m      NUMERIC,             -- para 3D
  geom          geometry(Polygon, 0) NOT NULL,
  -- Área calculada on-demand con ST_Area(geom); opcionalmente cachear:
  area_m2       NUMERIC GENERATED ALWAYS AS (ST_Area(geom)) STORED
);

-- Muros como LINESTRING (eje) + espesor
CREATE TABLE walls (
  id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  plan_id       UUID REFERENCES plans(id) ON DELETE CASCADE,
  thickness_mm  INT NOT NULL,
  level         INT DEFAULT 0,
  geom          geometry(LineString, 0) NOT NULL
);

-- Aberturas (puertas/ventanas). Se pueden ligar a un muro y a espacios adyacentes
CREATE TABLE openings (
  id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  plan_id       UUID REFERENCES plans(id) ON DELETE CASCADE,
  wall_id       UUID REFERENCES walls(id),
  kind          TEXT CHECK (kind IN ('door','window')) NOT NULL,
  door_type_id  INT REFERENCES door_types(id),
  window_type_id INT REFERENCES window_types(id),
  width_mm      INT,
  height_mm     INT,
  swing_dir     TEXT,                 -- 'in','out','left','right' (si aplica)
  from_space_id UUID REFERENCES spaces(id),
  to_space_id   UUID REFERENCES spaces(id),
  geom          geometry(LineString, 0) NOT NULL
);

-- (Opcional) mobiliario/equipamiento como puntos/rectángulos vectoriales
CREATE TABLE furniture (
  id        UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  plan_id   UUID REFERENCES plans(id) ON DELETE CASCADE,
  space_id  UUID REFERENCES spaces(id),
  name      TEXT,
  geom      geometry(Geometry, 0) NOT NULL,
  metadata  JSONB DEFAULT '{}'
);

-- 4) Resultados de análisis de imagen (detecciones raster → reconciliación con vector)
-- Inspirado en COCO para facilitar training/benchmark

CREATE TABLE categories (
  id    SERIAL PRIMARY KEY,
  name  TEXT UNIQUE NOT NULL         -- 'wall','door','window','space_bedroom', etc.
);

CREATE TABLE detections (
  id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  asset_id      UUID REFERENCES assets(id) ON DELETE CASCADE,
  plan_id       UUID REFERENCES plans(id),
  model_name    TEXT,                -- 'maskrcnn_r50', etc.
  model_version TEXT,
  score         NUMERIC,
  category_id   INT REFERENCES categories(id),
  -- bbox en px sobre el raster: [x,y,w,h]
  bbox          NUMERIC[4],
  -- máscara opcional (RLE o binaria a fichero externo)
  mask_rle      TEXT,
  -- geometría vectorizada ya en sistema del plan (si hubo vectorización)
  geom          geometry(Geometry, 0),
  -- reconciliación: a qué entidad vectorial terminó mapeado
  linked_table  TEXT,                -- 'spaces'|'walls'|'openings'
  linked_id     UUID,
  created_at    TIMESTAMP DEFAULT now()
);

-- 5) Generación por prompt (text → layout → render)
CREATE TABLE prompts (
  id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  project_id  UUID REFERENCES projects(id) ON DELETE CASCADE,
  text        TEXT NOT NULL,
  params      JSONB DEFAULT '{}'      -- m2, #cuartos, orientación, etc.
);

CREATE TABLE generations (
  id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  prompt_id     UUID REFERENCES prompts(id) ON DELETE CASCADE,
  model_name    TEXT,                 -- 'layout-transformer','sdxl+controlnet', etc.
  seed          BIGINT,
  status        TEXT CHECK (status IN ('queued','running','succeeded','failed')) DEFAULT 'queued',
  output_asset  UUID REFERENCES assets(id),
  output_plan   UUID REFERENCES plans(id),   -- cuando ya hay vector editable
  logs          TEXT,
  created_at    TIMESTAMP DEFAULT now(),
  finished_at   TIMESTAMP
);

-- 6) 3D: vínculos a glTF/OBJ y extrusiones por entidad
CREATE TABLE models3d (
  id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  plan_id     UUID REFERENCES plans(id) ON DELETE CASCADE,
  path        TEXT NOT NULL,           -- glTF/GLB/OBJ
  lod         INT DEFAULT 1,           -- level-of-detail
  metadata    JSONB DEFAULT '{}',
  created_at  TIMESTAMP DEFAULT now()
);

CREATE TABLE space_meshes (
  id         UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  space_id   UUID REFERENCES spaces(id) ON DELETE CASCADE,
  model3d_id UUID REFERENCES models3d(id) ON DELETE CASCADE
);

CREATE TABLE wall_meshes (
  id         UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  wall_id    UUID REFERENCES walls(id) ON DELETE CASCADE,
  model3d_id UUID REFERENCES models3d(id) ON DELETE CASCADE
);

-- 7) Jobs/cola de procesamiento (análisis, vectorización, generación)
CREATE TABLE jobs (
  id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  kind        TEXT CHECK (kind IN ('analyze','vectorize','generate2d','build3d')),
  status      TEXT CHECK (status IN ('queued','running','succeeded','failed')) DEFAULT 'queued',
  plan_id     UUID REFERENCES plans(id),
  asset_id    UUID REFERENCES assets(id),
  payload     JSONB DEFAULT '{}',
  error       TEXT,
  created_at  TIMESTAMP DEFAULT now(),
  started_at  TIMESTAMP,
  finished_at TIMESTAMP
);
