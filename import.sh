#!/usr/bin/env bash
# =============================================================================
# import.sh — Restaura el proyecto planIA en una nueva PC
# Uso:  tar -xzf plania-export-YYYY-MM-DD.tar.gz
#       cd plania-export-YYYY-MM-DD
#       chmod +x import.sh && ./import.sh
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_SRC="${SCRIPT_DIR}/proyecto"
DUMP_FILE="${SCRIPT_DIR}/db_dump.sql"

# Directorio destino (por defecto: ~/plania/ProyectodeGrado-planIA-)
DEFAULT_DEST="${HOME}/plania/ProyectodeGrado-planIA-"

echo "============================================="
echo "  planIA — Importación en nueva PC"
echo "============================================="
echo ""

# --- 0. Verificar requisitos ---
echo "[0/6] Verificando requisitos..."

REQS_OK=true

if ! command -v docker &>/dev/null; then
    echo "       ✗ Docker no está instalado"
    echo "         Instala Docker: https://docs.docker.com/get-docker/"
    REQS_OK=false
fi

if ! docker compose version &>/dev/null; then
    echo "       ✗ Docker Compose v2 no está disponible"
    REQS_OK=false
fi

if ! docker info 2>/dev/null | grep -qi "runtimes.*nvidia\|nvidia" && \
   ! command -v nvidia-smi &>/dev/null; then
    echo "       ⚠ NVIDIA Container Toolkit no detectado"
    echo "         El backend necesita GPU. Instala: https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html"
    echo "         (continuando de todas formas...)"
fi

if [ ! -d "${PROJECT_SRC}" ]; then
    echo "       ✗ No se encuentra la carpeta 'proyecto/'"
    echo "         Asegúrate de ejecutar este script desde la carpeta descomprimida"
    exit 1
fi

if [ "${REQS_OK}" = false ]; then
    echo ""
    echo "       Instala los requisitos faltantes y vuelve a ejecutar."
    exit 1
fi

echo "       ✓ Requisitos verificados"

# --- 1. Elegir directorio destino ---
echo ""
echo "[1/6] ¿Dónde instalar el proyecto?"
echo "       Destino por defecto: ${DEFAULT_DEST}"
read -rp "       Presiona Enter para usar el default, o escribe otra ruta: " CUSTOM_DEST

DEST_DIR="${CUSTOM_DEST:-${DEFAULT_DEST}}"

if [ -d "${DEST_DIR}" ]; then
    echo "       ⚠ El directorio ${DEST_DIR} ya existe."
    read -rp "       ¿Sobreescribir? (s/N): " OVERWRITE
    if [[ ! "${OVERWRITE}" =~ ^[sS]$ ]]; then
        echo "       Cancelado."
        exit 0
    fi
fi

# --- 2. Copiar archivos del proyecto ---
echo "[2/6] Copiando proyecto a ${DEST_DIR}..."
mkdir -p "$(dirname "${DEST_DIR}")"

rsync -a --progress "${PROJECT_SRC}/" "${DEST_DIR}/"
echo "       ✓ Proyecto copiado"

# --- 3. Inicializar repositorio git ---
echo "[3/6] Inicializando repositorio git..."
cd "${DEST_DIR}"

if [ ! -d .git ]; then
    git init
    git add -A
    git commit -m "Importación inicial desde exportación planIA"
    echo "       ✓ Repositorio git inicializado"
else
    echo "       ✓ Repositorio git ya existe"
fi

# --- 4. Verificar archivos críticos ---
echo "[4/6] Verificando integridad..."

ALL_OK=true

# Checkpoints
if [ -f "backend/checkpoints/model_best_val_loss_var.pth" ]; then
    echo "       ✓ Checkpoint principal encontrado"
else
    echo "       ✗ FALTA: backend/checkpoints/model_best_val_loss_var.pth"
    echo "         El pipeline ML no funcionará sin este archivo."
    ALL_OK=false
fi

# .env files
for ENV_FILE in backend/.env db/.env frontend/.env pgadmin/.env; do
    if [ -f "${ENV_FILE}" ]; then
        echo "       ✓ ${ENV_FILE}"
    else
        echo "       ✗ FALTA: ${ENV_FILE} — deberás crearlo manualmente"
        ALL_OK=false
    fi
done

# Media
MEDIA_COUNT=$(find backend/media -type f 2>/dev/null | wc -l)
echo "       ✓ Media: ${MEDIA_COUNT} archivos"

# --- 5. Construir y levantar contenedores ---
echo "[5/6] Construyendo contenedores Docker..."
echo "       (esto puede tardar varios minutos la primera vez)"
echo ""

docker compose build

echo ""
echo "       ✓ Imágenes construidas"

echo "       Levantando servicios..."
docker compose up -d

# Esperar a que la DB esté lista
echo "       Esperando a que PostgreSQL esté listo..."
RETRIES=30
until docker compose exec -T db pg_isready -U "${POSTGRES_USER:-marselo}" 2>/dev/null || [ $RETRIES -eq 0 ]; do
    RETRIES=$((RETRIES - 1))
    sleep 2
done

if [ $RETRIES -eq 0 ]; then
    echo "       ✗ PostgreSQL no respondió a tiempo"
    echo "         Revisa: docker compose logs db"
    exit 1
fi

echo "       ✓ PostgreSQL listo"

# --- 6. Restaurar base de datos ---
echo "[6/6] Restaurando base de datos..."

if [ -f "${DUMP_FILE}" ]; then
    # Cargar credenciales
    if [ -f "db/.env" ]; then
        set -a
        source "db/.env"
        set +a
    fi

    DB_NAME="${POSTGRES_DB:-app_db}"
    DB_USER="${POSTGRES_USER:-marselo}"

    # Restaurar el dump
    docker compose exec -T db psql -U "${DB_USER}" -d "${DB_NAME}" < "${DUMP_FILE}" 2>/dev/null

    echo "       ✓ Base de datos restaurada desde dump"
else
    echo "       ⚠ No se encontró db_dump.sql"
    echo "         Se ejecutarán solo las migraciones de Django (datos vacíos)"
    docker compose exec -T backend python manage.py migrate
    echo "       ✓ Migraciones aplicadas (base de datos vacía)"
    echo ""
    echo "       Para crear un superusuario:"
    echo "         docker compose exec backend python manage.py createsuperuser"
fi

# --- Resumen final ---
echo ""
echo "============================================="
echo "  ✓ Importación completada"
echo "============================================="
echo ""
echo "  Proyecto instalado en: ${DEST_DIR}"
echo ""
echo "  Servicios activos:"
echo "    • Frontend:    http://localhost:5173"
echo "    • Backend API: http://localhost:8000"
echo "    • Django Admin: http://localhost:8000/admin/"
echo "    • pgAdmin:     http://localhost:5050"
echo ""

if [ "${ALL_OK}" = false ]; then
    echo "  ⚠ Hay archivos faltantes (ver arriba). Revisa antes de usar."
    echo ""
fi

echo "  Comandos útiles:"
echo "    docker compose logs -f          # Ver logs de todos los servicios"
echo "    docker compose down             # Detener servicios"
echo "    docker compose up -d            # Iniciar servicios"
echo "    docker compose exec backend python manage.py createsuperuser"
echo ""
