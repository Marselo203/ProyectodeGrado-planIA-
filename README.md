# planIA — Generador Inteligente de Planos Arquitectónicos 2D/3D

**Proyecto de Grado** que genera planos arquitectónicos 2D a partir de un prompt de texto y un boceto de distribución, los vectoriza, y alimenta un recorrido VR inmersivo.

## Pipeline end-to-end

```
Prompt de texto + PNG de distribución
        │
        ▼
  OpenAI GPT-Image  ──►  Plano 2D (PNG)
        │
        ▼
  FloorTrans (segmentación ML)
        │
        ▼
  Vectorización SVG / DXF
        │
        ▼
  PostGIS (geometría)  ──►  Unity + Meta Quest (VR)
```

---

## Stack tecnológico

| Capa | Tecnología |
|------|-----------|
| **Backend** | Django 5.2 · Django REST Framework · Python 3 |
| **Frontend** | React 18 · Vite 5 · Axios |
| **Base de datos** | PostgreSQL 16 + PostGIS 3.4 |
| **ML** | PyTorch (CUDA 12.8) · FloorTrans · OpenCV · scikit-image |
| **Generación de imágenes** | OpenAI GPT-Image API |
| **Vectorización** | svgwrite · svgpathtools · ezdxf |
| **VR** | Unity · ProBuilder · Oculus Interaction SDK |
| **Infraestructura** | Docker Compose · NVIDIA CUDA · Gunicorn |

---

## Estructura del repositorio

```
ProyectodeGrado-planIA-/
├── backend/                    # Django 5 + DRF + pipeline ML
│   ├── app/                    # Paquete del proyecto Django
│   │   ├── settings.py         # Configuración principal
│   │   ├── urls.py             # URLConf raíz
│   │   ├── views_auth.py       # Autenticación (sesión + CSRF)
│   │   ├── views_api.py        # CRUD proyectos/assets/prompts/generaciones
│   │   ├── models_api.py       # Modelos mirror (managed=False)
│   │   └── svg2dxf.py          # Conversor SVG → DXF
│   ├── plans/                  # App principal: generación + ML
│   │   ├── models.py           # Modelos autoritativos (GIS)
│   │   ├── views_generation.py # Pipeline de generación
│   │   ├── services/           # Servicio OpenAI
│   │   └── plania_ml/          # Subsistema ML
│   │       ├── plania_analisis_ml/   # FloorTrans: segmentación
│   │       │   ├── export_predictions.py  # Entry point del ML
│   │       │   ├── floortrans/            # Modelo + loaders
│   │       │   ├── segmentation_to_svg.py
│   │       │   └── polygons_to_svg.py
│   │       └── plania_core/    # Geometría y postprocesado
│   ├── checkpoints/            # Pesos del modelo (gitignored)
│   ├── media/                  # Archivos subidos y generados
│   ├── Dockerfile              # Build multi-stage CUDA
│   └── requirements.txt
├── frontend/                   # React SPA
│   ├── src/
│   │   ├── App.jsx             # Router principal
│   │   ├── api/                # Clientes axios por dominio
│   │   ├── components/         # Componentes reutilizables
│   │   └── pages/
│   │       ├── SvgEditor.jsx       # Editor de planos SVG
│   │       ├── Workspace.jsx       # Dashboard de proyectos
│   │       ├── GenerationForm.jsx  # Formulario de generación
│   │       └── ProjectLauncher.jsx # Lanzador de proyectos
│   ├── Dockerfile
│   ├── vite.config.js
│   └── package.json
├── db/
│   ├── database.sql            # Esquema de referencia (PostGIS)
│   └── .env                    # Credenciales PostgreSQL
├── pgadmin/
│   └── .env                    # Credenciales pgAdmin
├── docker-compose.yml          # Orquestación de 4 servicios
└── CLAUDE.md                   # Documentación interna
```

---

## Requisitos previos

- **Docker** y **Docker Compose** v2+
- **NVIDIA GPU** con drivers instalados + [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html) (el backend usa CUDA 12.8)
- **Clave API de OpenAI** (requerida para el pipeline de generación)
- **Checkpoint del modelo FloorTrans**: `model_best_val_loss_var.pth` en `backend/checkpoints/` (no incluido en el repo por su tamaño; la generación falla con 500 si no está presente)

---

## Configuración de variables de entorno

Crear los siguientes archivos `.env` antes de levantar los servicios:

### `db/.env`

```env
POSTGRES_DB=app_db
POSTGRES_USER=marselo
POSTGRES_PASSWORD=marselo123
POSTGRES_HOST=db
POSTGRES_PORT=5432
```

### `backend/.env`

```env
DEBUG=1
SECRET_KEY=tu-clave-secreta-aqui
ALLOWED_HOSTS=*
CORS_ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173

# Base de datos (debe coincidir con db/.env)
POSTGRES_DB=app_db
POSTGRES_USER=marselo
POSTGRES_PASSWORD=marselo123
POSTGRES_HOST=db
POSTGRES_PORT=5432

# OpenAI (REQUERIDO para generación)
OPENAI_API_KEY=sk-...

# ML
SEG_MODEL_DIR=checkpoints

# Localización
TIME_ZONE=America/La_Paz
LANGUAGE_CODE=es
```

### `frontend/.env`

```env
VITE_API_BASE_URL=http://localhost:8000
VITE_API_URL=http://backend:8000
```

### `pgadmin/.env`

```env
PGADMIN_DEFAULT_EMAIL=admin@admin.com
PGADMIN_DEFAULT_PASSWORD=admin
PGADMIN_CONFIG_ENHANCED_COOKIE_PROTECTION=False
```

---

## Despliegue con Docker Compose

### Levantar todo el stack

```bash
docker compose up --build
```

Esto inicia 4 servicios:

| Servicio | Puerto | Descripción |
|----------|--------|-------------|
| **db** | 5432 | PostgreSQL 16 + PostGIS 3.4 |
| **pgadmin** | 5050 | Interfaz web para PostgreSQL |
| **backend** | 8000 | Django API + pipeline ML (GPU) |
| **frontend** | 5173 | Vite dev server (React SPA) |

Las migraciones de Django se ejecutan automáticamente al iniciar el backend.

### Acceso a los servicios

- **Frontend**: http://localhost:5173
- **Backend API**: http://localhost:8000
- **Django Admin**: http://localhost:8000/admin/
- **pgAdmin**: http://localhost:5050

### Crear superusuario

```bash
docker compose exec backend python manage.py createsuperuser
```

### Detener los servicios

```bash
docker compose down
```

### Detener y eliminar volúmenes (borra la base de datos)

```bash
docker compose down -v
```

---

## Comandos útiles del backend

Todos se ejecutan dentro del contenedor `backend`:

```bash
# Aplicar migraciones
docker compose exec backend python manage.py migrate

# Crear nuevas migraciones
docker compose exec backend python manage.py makemigrations

# Shell de Django
docker compose exec backend python manage.py shell

# Ver logs del backend
docker compose logs -f backend
```

---

## Desarrollo local del frontend (sin Docker)

```bash
cd frontend
npm install
npm run dev        # Dev server en http://localhost:5173
npm run build      # Build de producción
npm run preview    # Preview del build
```

El `vite.config.js` proxea `/api` y `/media` hacia `http://backend:8000` (configurable con `VITE_PROXY_TARGET`).

---

## Endpoints de la API

### Autenticación (sesión + CSRF cookie)

| Método | Ruta | Descripción |
|--------|------|-------------|
| `POST` | `/api/csrf-token/` | Obtener token CSRF |
| `POST` | `/api/login/` | Iniciar sesión |
| `POST` | `/api/logout/` | Cerrar sesión |
| `GET` | `/api/current_user/` | Usuario autenticado actual |
| `POST` | `/api/register/` | Registrar nuevo usuario |
| `POST` | `/api/change-password/` | Cambiar contraseña |
| `POST` | `/api/password-reset/` | Solicitar reset de contraseña |
| `POST` | `/api/password-reset/confirm/` | Confirmar reset de contraseña |

### Proyectos, Assets y Generaciones

| Método | Ruta | Descripción |
|--------|------|-------------|
| `GET/POST` | `/api/projects/` | Listar / crear proyectos |
| `POST` | `/api/assets/` | Subir asset (imagen, archivo) |
| `POST` | `/api/assets/svg/` | Guardar asset SVG |
| `GET` | `/api/assets/list/` | Listar todos los assets |
| `GET` | `/api/projects/<uuid>/assets/` | Assets de un proyecto |
| `POST` | `/api/prompts/` | Crear prompt |
| `POST` | `/api/generations/` | Crear registro de generación |

### Pipeline de generación ML

| Método | Ruta | Descripción |
|--------|------|-------------|
| `POST` | `/api/plans/generations/start/` | Pipeline completo: distribución → OpenAI → FloorTrans → SVG → PostGIS |
| `POST` | `/api/generation/import/` | Importar y vectorizar un PNG directamente (sin OpenAI) |

### Exportación

| Método | Ruta | Descripción |
|--------|------|-------------|
| `POST` | `/api/dxf/export/` | Convertir SVG a DXF (`{ "asset_id": "<uuid>" }`) |

---

## Pipeline de generación (detalle)

El endpoint `POST /api/plans/generations/start/` ejecuta las siguientes etapas:

1. **Resolución de distribución** — recibe un Asset existente o un archivo PNG subido con el boceto de distribución.
2. **Extracción de polígonos** — OpenCV (`extract_polygon_coords`) extrae vértices del boceto.
3. **Persistencia del Prompt** — guarda parámetros + coordenadas en la base de datos.
4. **Generación con OpenAI** — `generate_floorplan_image` llama a GPT-Image para renderizar un plano 2D a partir del prompt; se guarda como `Asset(kind="image")` + `Generation`.
5. **Segmentación FloorTrans** — `process_floorplan_and_store` ejecuta el modelo ML sobre el PNG generado, produciendo predicciones de espacios, muros, aberturas y mobiliario.
6. **Vectorización SVG** — las predicciones se convierten en un SVG vectorizado, creando `Plan` + `Asset(kind="svg")` + geometrías `Space`/`Detection` en PostGIS.
7. **Copia a Unity** — el SVG se copia a la ruta de recursos de Unity (`UNITY_RESOURCES_PATH`) como `PlanoN.svg` para el recorrido VR.

---

## Rutas del frontend

| Ruta | Componente | Descripción |
|------|-----------|-------------|
| `/` | `ProjectLauncher` / `LoginForm` | Lanzador de proyectos (autenticado) o login |
| `/workspace` | `Workspace` | Dashboard con lista de proyectos |
| `/projects/:projectId/editor` | `SvgEditor` | Editor interactivo de planos SVG |
| `/editor` | `SvgEditor` | Editor SVG (sin contexto de proyecto) |
| `/reset-password` | `ResetPasswordForm` | Formulario de reset de contraseña |

---

## Base de datos

**PostgreSQL 16 + PostGIS 3.4** con las siguientes tablas principales:

| Tabla | Descripción |
|-------|-------------|
| `projects` | Proyectos de usuario |
| `assets` | Archivos (imágenes, SVGs, distribuciones) |
| `plans` | Planos generados |
| `spaces` | Espacios/habitaciones detectados (geometría PostGIS) |
| `walls` | Muros detectados |
| `openings` | Puertas y ventanas |
| `furniture` | Mobiliario detectado |
| `detections` | Detecciones genéricas del ML |
| `prompts` | Prompts de generación con parámetros |
| `generations` | Registros de generaciones realizadas |
| `models3d` | Modelos 3D asociados |

Todas las tablas usan **UUID** como clave primaria. Los campos de geometría usan `srid=0` (coordenadas de píxel/locales, no geográficas). El esquema canónico está definido por las **migraciones de Django** (`plans/migrations/`), no por `db/database.sql`.

---

## Componente VR (Unity)

El componente Unity (`FloorPlanLoader.cs`) vive en un **proyecto Unity separado** y no se construye con Docker. Funciona así:

1. El pipeline de generación copia el SVG resultante a una ruta local de Windows configurada en `UNITY_RESOURCES_PATH`.
2. `FloorPlanLoader.cs` parsea el SVG y reconstruye el plano como geometría 3D usando **ProBuilder**.
3. La escena VR usa el **Oculus Interaction SDK** para el recorrido inmersivo en **Meta Quest**.

---

## Tests

No hay configuración de pytest/CI. Los tests son scripts standalone que se ejecutan directamente:

### Tests de la API

```bash
# Test de registro de usuario
docker compose exec backend python test_registration.py

# Test de logout
docker compose exec backend python test_logout.py

# Test de cambio de contraseña
docker compose exec backend python test_password_change.py

# Test de reset de contraseña
docker compose exec backend python test_password_reset.py
```

### Tests del pipeline ML

```bash
# Smoke test del modelo
docker compose exec backend python plans/plania_ml/plania_analisis_ml/smoke_test.py

# Test de exportación SVG
docker compose exec backend python plans/plania_ml/plania_analisis_ml/test_svg_export.py

# Evaluación del modelo
docker compose exec backend python plans/plania_ml/plania_analisis_ml/eval.py
```

---

## Notas de arquitectura

### Dos capas de modelos Django

El proyecto tiene dos módulos de modelos que apuntan a las mismas tablas:

- **`plans/models.py`** — modelos autoritativos con campos GIS (`django.contrib.gis.db`). Son los que generan y ejecutan migraciones.
- **`app/models_api.py`** — mirrors con `managed = False` usados por `app/views_api.py`. No generan migraciones.

Al modificar el esquema, editar siempre `plans/models.py`.

### Autenticación

El flujo activo de autenticación usa **sesiones de Django + cookies CSRF**. Existe configuración parcial de JWT (`djangorestframework-simplejwt` + `SIMPLE_JWT` en settings), pero **no hay endpoints JWT conectados** en `urls.py`. Usar el flujo de sesión/CSRF como el principal.

### Checkpoint del modelo

El archivo `model_best_val_loss_var.pth` (~209 MB) es necesario para que el pipeline ML funcione. Está excluido del repositorio por `.gitignore` (`*.pth`). Debe colocarse manualmente en `backend/checkpoints/` antes de usar la generación.

---

## Licencia

Proyecto académico — Proyecto de Grado.
