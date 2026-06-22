# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

**planIA** is a thesis project ("Proyecto de Grado") that generates 2D architectural floor plans from a
text prompt + a rough distribution sketch, vectorizes them, and feeds the result into a VR walkthrough.
The end-to-end pipeline is: user prompt + distribution PNG → **OpenAI image generation** → **FloorTrans ML
segmentation** → **SVG/DXF vectorization** → PostGIS geometry + Unity/Meta-Quest VR scene.

The codebase and comments are written in **Spanish** — match that language when editing comments and
user-facing strings.

## Repository layout

- `backend/` — Django 5 + DRF API, the ML pipeline, and SVG/DXF tooling (Python).
- `frontend/` — React 18 + Vite SPA (plain JS, no TypeScript), axios client.
- `db/` — `database.sql` raw schema (PostGIS); the canonical schema is Django migrations.
- `RV/FloorPlanLoader.cs` — Unity (C#) loader that rebuilds the SVG plan as 3D geometry with ProBuilder + Oculus Interaction SDK. Not built by Docker; lives in a separate Unity project on the host.
- `docker-compose.yml` — orchestrates `db` (PostGIS), `pgadmin`, `backend`, `frontend`.

## Running the stack

Everything runs through Docker Compose (the backend image is CUDA-based and expects a GPU — note `gpus: all`):

```bash
docker compose up --build        # db + pgadmin + backend(:8000) + frontend(:5173)
```

- Frontend dev server: http://localhost:5173 (Vite proxies `/api` and `/media` to `backend:8000`).
- Backend API: http://localhost:8000 — Django admin at `/admin/`.
- pgAdmin: http://localhost:5050.
- Migrations run automatically on backend startup (`python manage.py migrate` in the compose `command`).

Backend management commands (run inside the `backend` container, or locally with the venv + env vars set):

```bash
docker compose exec backend python manage.py migrate
docker compose exec backend python manage.py makemigrations
docker compose exec backend python manage.py createsuperuser
docker compose exec backend python manage.py shell
```

Frontend only:

```bash
cd frontend && npm install && npm run dev      # or: npm run build / npm run preview
```

## Tests

There is **no pytest/CI setup**. The `backend/test_*.py` files are standalone scripts that bootstrap Django
(`django.setup()`) and drive `django.test.Client` directly. Run one with:

```bash
docker compose exec backend python test_registration.py
```

ML sanity checks live under `backend/plans/plania_ml/plania_analisis_ml/` (`smoke_test.py`,
`test_svg_export.py`, `eval.py`, etc.) and are also run as plain scripts.

## Backend architecture

Django project package is `app/`, with two installed apps: `app` itself and `plans`.

### URL / view organization

Routing is split across hand-written function/class views rather than DRF routers:

- `app/urls.py` — root URLConf. Mounts auth, project/asset/prompt/generation, DXF export, and `include("plans.urls")`.
- `app/views_auth.py` — session-based auth (login/logout/register/current_user/change-password/password-reset). Uses CSRF cookies; password reset emails go to the **console** in dev (`EMAIL_BACKEND = console`).
- `app/views_api.py` — `Projects/Assets/Prompts/Generations` CRUD + `DXFExportView` + direct OpenAI image generation (`run_openai_image`).
- `plans/urls.py` + `plans/views_generation.py` — the **main generation pipeline** (`start_generation`, `import_and_vectorize_plan`).

### Two parallel model layers (important gotcha)

The same Postgres tables are described by **two different model modules**, and you must pick the right one:

- `plans/models.py` — the **managed, authoritative** models (GIS-aware via `django.contrib.gis.db`). These own the migrations and define the full domain: `Project, Asset, Plan, Space, Wall, Opening, Furniture, Detection, Prompt, Generation, Model3D, …`. Geometry fields use `srid=0`.
- `app/models_api.py` — thin **`managed = False`** mirrors (`Projects, Assets, Prompts, Generations`) pointing at the same `db_table`s, used by `app/views_api.py`. Editing these does **not** generate migrations.

`plans/views_generation.py` defensively imports models from either location and falls back to raw SQL
(`connection.cursor()` with `uuid_generate_v4()`) when the ORM models aren't importable — keep that
try/except resilience in mind when changing imports.

### Auth note

DRF default auth is **SessionAuthentication** (`app/settings.py`), and the working frontend flow
(`src/api/auth.js`, `App.jsx`) is **session + CSRF cookie** based. `simplejwt` is installed and configured,
and `frontend/src/utils/axiosConfig.js` assumes a JWT Bearer + `/api/token/refresh/` flow — but **no JWT
token endpoints are wired into `urls.py`**. Treat the session/CSRF path as the live one; the JWT pieces are
partially-wired leftovers.

### The generation pipeline (`plans/views_generation.py`)

`start_generation` is the core endpoint. Stages:

1. Resolve/save the distribution PNG (from an existing `Asset` or an uploaded file).
2. `extract_polygon_coords` (OpenCV) pulls vertices from the distribution.
3. Persist a `Prompt` with params + coords.
4. `services/generate_floorplan.py::generate_floorplan_image` calls **OpenAI gpt-image** to render a floor-plan PNG; saved as an `Asset(kind="image")` + `Generation`.
5. `plania_ml/plania_analisis_ml/export_predictions.py::process_floorplan_and_store` runs the **FloorTrans** model and writes an SVG, creating `Plan` + `Asset(kind="svg")` + `Space`/`Detection` geometry.
6. The SVG is copied into a hard-coded Windows Unity path (`UNITY_RESOURCES_PATH`) as `PlanoN.svg` for the VR app.

`import_and_vectorize_plan` skips OpenAI and vectorizes an uploaded PNG directly.

### ML subsystem (`backend/plans/plania_ml/`)

- `plania_analisis_ml/` — FloorTrans-derived floor-plan segmentation. `export_predictions.py` is the API entry point; `EJEMPLO.py` holds `FloorplanPostprocessor` + color/class maps; `floortrans/` is the model + loaders; `segmentation_to_svg.py` / `polygons_to_svg.py` turn predictions into SVG.
- `plania_core/` — geometry/postproc helpers (e.g. `postproc/walls_vectorize.py`).
- Model checkpoint: `backend/checkpoints/model_best_val_loss_var.pth` (gitignored; `*.pth` is too). The path is `settings.FLOORTRANS_MODEL_PATH` (defaults under `BASE_DIR/checkpoints`). Generation **fails with 500 if the checkpoint is missing**.

### SVG ↔ DXF

`app/svg2dxf.py::svg_floorplan_to_dxf` (via `ezdxf`) converts plan SVGs to DXF; exposed at `POST /api/dxf/export/` with `{ "asset_id": "<svg asset uuid>" }`.

## Database

PostgreSQL 16 + **PostGIS 3.4** (`postgis/postgis` image). The Django DB engine is
`django.contrib.gis.db.backends.postgis`, so the GIS stack (GDAL/GEOS/PROJ) is required — the backend
Dockerfile installs and symlinks those libs and sets `GDAL_LIBRARY_PATH`/`GEOS_LIBRARY_PATH`. Geometry uses
`srid=0` (pixel/local coordinates, not geographic). `area_m2` on `spaces` is a DB-generated column set up in
the initial migration.

## Configuration / environment

Per-service `.env` files (all gitignored, not committed):

- `backend/.env` — `DEBUG, SECRET_KEY, DATABASE_URL, CORS_ALLOWED_ORIGINS, SEG_MODEL_DIR, TIME_ZONE, LANGUAGE_CODE, OPENAI_API_KEY`. `OPENAI_API_KEY` is **required** for the generation pipeline.
- `db/.env` — `POSTGRES_DB/USER/PASSWORD/HOST/PORT`.
- `frontend/.env` — `VITE_API_BASE_URL` (browser → `http://localhost:8000`), `VITE_API_URL` (in-network → `http://backend:8000`).

Defaults to `TIME_ZONE=America/La_Paz`, `LANGUAGE_CODE=es`, `ALLOWED_HOSTS=['*']`. Some secrets are
hardcoded in `app/settings.py` (`SIMPLE_JWT.SIGNING_KEY`, default DB creds) for dev convenience — do not
treat those as production-safe.

## Frontend architecture

- `src/main.jsx` → `App.jsx` is the router root. Unauthenticated users see Login/Register/Forgot/Reset forms; authenticated users get `Workspace` and the SVG editor.
- `src/api/` — axios wrappers per domain (`auth.js`, `projects.js`, `assets.js`, `generation.js`); `base.js`/`config.js`/`cookies.js` handle base URL + CSRF cookie. The **live** client uses session cookies + CSRF, not the Bearer-token flow in `utils/axiosConfig.js`.
- `src/pages/SvgEditor.jsx` (~100KB) is the main floor-plan editor; `Workspace.jsx` is the project dashboard. These are the two large, central UI files.
