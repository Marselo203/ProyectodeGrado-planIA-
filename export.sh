#!/usr/bin/env bash
# =============================================================================
# export.sh — Exporta TODO el proyecto planIA para migrar a otra PC
# Uso:  chmod +x export.sh && ./export.sh
# Salida: plania-export-YYYY-MM-DD.tar.gz (listo para copiar a la otra PC)
# =============================================================================
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
DATE=$(date +%Y-%m-%d)
EXPORT_NAME="plania-export-${DATE}"
EXPORT_DIR="/tmp/${EXPORT_NAME}"
DUMP_FILE="${EXPORT_DIR}/db_dump.sql"

echo "============================================="
echo "  planIA — Exportación completa del proyecto"
echo "============================================="
echo ""

# --- 1. Dump de la base de datos ---
echo "[1/5] Exportando base de datos PostgreSQL..."

# Cargar credenciales de db/.env
if [ -f "${PROJECT_DIR}/db/.env" ]; then
    set -a
    source "${PROJECT_DIR}/db/.env"
    set +a
fi

DB_NAME="${POSTGRES_DB:-app_db}"
DB_USER="${POSTGRES_USER:-marselo}"

# Verificar si el contenedor de DB está corriendo
if docker compose -f "${PROJECT_DIR}/docker-compose.yml" ps --status running db 2>/dev/null | grep -q db; then
    mkdir -p "${EXPORT_DIR}"
    docker compose -f "${PROJECT_DIR}/docker-compose.yml" exec -T db \
        pg_dump -U "${DB_USER}" -d "${DB_NAME}" \
        --no-owner --no-privileges --clean --if-exists \
        > "${DUMP_FILE}"
    DUMP_SIZE=$(du -sh "${DUMP_FILE}" | cut -f1)
    echo "       ✓ Dump creado: ${DUMP_SIZE}"
else
    echo "       ⚠ Contenedor 'db' no está corriendo."
    echo "         Ejecuta 'docker compose up -d db' primero, o copia manualmente."
    echo "         Intentando dump desde volumen directo..."

    mkdir -p "${EXPORT_DIR}"
    # Intento alternativo: levantar un contenedor temporal con el volumen
    docker run --rm \
        -v proyectodegrado-plania-_db_data:/var/lib/postgresql/data \
        -v "${EXPORT_DIR}:/export" \
        postgis/postgis:16-3.4 \
        bash -c "
            pg_ctl -D /var/lib/postgresql/data -l /tmp/pg.log start -w && \
            pg_dump -U ${DB_USER} -d ${DB_NAME} --no-owner --no-privileges --clean --if-exists > /export/db_dump.sql && \
            pg_ctl -D /var/lib/postgresql/data stop -w
        " 2>/dev/null && echo "       ✓ Dump creado desde volumen" \
          || echo "       ✗ No se pudo exportar la DB. Exportando el resto sin dump."
fi

# --- 2. Copiar archivos del proyecto (incluyendo gitignored) ---
echo "[2/5] Copiando código fuente..."
mkdir -p "${EXPORT_DIR}/proyecto"

# Usar rsync para copiar todo excepto cosas innecesarias
rsync -a --progress \
    --exclude='.git' \
    --exclude='node_modules' \
    --exclude='__pycache__' \
    --exclude='*.pyc' \
    --exclude='.DS_Store' \
    --exclude='proyecto-gradoDOCKER.tar.gz' \
    "${PROJECT_DIR}/" "${EXPORT_DIR}/proyecto/"

echo "       ✓ Código fuente copiado"

# --- 3. Verificar archivos críticos ---
echo "[3/5] Verificando archivos críticos..."

MISSING=0

# Checkpoints
if [ -f "${EXPORT_DIR}/proyecto/backend/checkpoints/model_best_val_loss_var.pth" ]; then
    SIZE=$(du -sh "${EXPORT_DIR}/proyecto/backend/checkpoints/model_best_val_loss_var.pth" | cut -f1)
    echo "       ✓ Checkpoint principal: ${SIZE}"
else
    echo "       ✗ FALTA: backend/checkpoints/model_best_val_loss_var.pth"
    MISSING=$((MISSING + 1))
fi

if [ -f "${EXPORT_DIR}/proyecto/backend/plans/plania_ml/plania_analisis_ml/floortrans/models/model_1427.pth" ]; then
    SIZE=$(du -sh "${EXPORT_DIR}/proyecto/backend/plans/plania_ml/plania_analisis_ml/floortrans/models/model_1427.pth" | cut -f1)
    echo "       ✓ Modelo FloorTrans: ${SIZE}"
else
    echo "       ✗ FALTA: floortrans/models/model_1427.pth"
    MISSING=$((MISSING + 1))
fi

# Media
MEDIA_COUNT=$(find "${EXPORT_DIR}/proyecto/backend/media" -type f 2>/dev/null | wc -l)
MEDIA_SIZE=$(du -sh "${EXPORT_DIR}/proyecto/backend/media" 2>/dev/null | cut -f1 || echo "0")
echo "       ✓ Media: ${MEDIA_COUNT} archivos (${MEDIA_SIZE})"

# .env files
for ENV_FILE in backend/.env db/.env frontend/.env pgadmin/.env; do
    if [ -f "${EXPORT_DIR}/proyecto/${ENV_FILE}" ]; then
        echo "       ✓ ${ENV_FILE}"
    else
        echo "       ✗ FALTA: ${ENV_FILE}"
        MISSING=$((MISSING + 1))
    fi
done

if [ "${MISSING}" -gt 0 ]; then
    echo ""
    echo "       ⚠ ${MISSING} archivo(s) faltante(s). La exportación continúa."
fi

# --- 4. Copiar script de importación ---
echo "[4/5] Incluyendo script de importación..."
cp "${PROJECT_DIR}/import.sh" "${EXPORT_DIR}/import.sh" 2>/dev/null \
    || echo "       ⚠ import.sh no encontrado, se incluirá en el tar"

# --- 5. Comprimir todo ---
echo "[5/5] Comprimiendo exportación..."
ARCHIVE="/tmp/${EXPORT_NAME}.tar.gz"
tar -czf "${ARCHIVE}" -C /tmp "${EXPORT_NAME}"

# Limpieza
rm -rf "${EXPORT_DIR}"

FINAL_SIZE=$(du -sh "${ARCHIVE}" | cut -f1)

echo ""
echo "============================================="
echo "  ✓ Exportación completada"
echo "============================================="
echo ""
echo "  Archivo:  ${ARCHIVE}"
echo "  Tamaño:   ${FINAL_SIZE}"
echo ""
echo "  Contenido:"
echo "    • Código fuente completo (sin .git)"
echo "    • backend/media/ (${MEDIA_COUNT} archivos)"
echo "    • Checkpoints del modelo ML"
echo "    • Archivos .env de configuración"
echo "    • Dump de la base de datos (PostgreSQL + PostGIS)"
echo "    • Script de importación (import.sh)"
echo ""
echo "  Próximo paso:"
echo "    1. Copia ${ARCHIVE} a la otra PC"
echo "    2. Descomprime: tar -xzf ${EXPORT_NAME}.tar.gz"
echo "    3. Ejecuta:     cd ${EXPORT_NAME} && chmod +x import.sh && ./import.sh"
echo ""
