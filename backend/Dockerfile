# --- Etapa 1: Builder ---
FROM nvidia/cuda:12.8.0-cudnn-devel-ubuntu24.04 AS builder
ENV DEBIAN_FRONTEND=noninteractive

# Paquetes base
RUN apt-get update && apt-get install -y \
    python3 python3-venv python3-pip \
    build-essential cmake git \
    && rm -rf /var/lib/apt/lists/*

# venv fuera del código para que no lo tape el volumen
RUN python3 -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

WORKDIR /build

# Recomendado para pip
RUN pip install --upgrade pip setuptools wheel

# (Opcional pero recomendado) CUDA wheels de PyTorch.
# Si quieres GPU, instala torch/vision desde el índice CUDA de PyTorch (ajusta cu124 si fuera necesario).

# Copia requirements y instala
COPY requirements.txt /build/requirements.txt

# Instala primero torch/vision con CUDA (si están en requirements, coméntalos allí)
RUN pip3 install torch torchvision --index-url https://download.pytorch.org/whl/cu128


# Resto de dependencias
RUN pip install --no-cache-dir -r /build/requirements.txt

# --- Etapa 2: Runtime ---
FROM nvidia/cuda:12.8.0-cudnn-runtime-ubuntu24.04
ENV DEBIAN_FRONTEND=noninteractive

# Dependencias de runtime + GIS (GDAL/GEOS/PROJ)
RUN apt-get update && apt-get install -y \
    python3 \
    libsm6 libxext6 libglib2.0-0 libgl1 \
    gdal-bin libgdal-dev \
    libgeos-dev \
    proj-bin proj-data libproj-dev \
    && rm -rf /var/lib/apt/lists/*

# Asegura symlinks no versionados que Django suele buscar
# (si ya existen, no hace nada)
RUN set -eux; \
  if [ ! -e /usr/lib/x86_64-linux-gnu/libgdal.so ]; then \
    ln -s "$(ldconfig -p | awk '/libgdal\.so[^ ]*/{print $4; exit}')" /usr/lib/x86_64-linux-gnu/libgdal.so; \
  fi; \
  if [ ! -e /usr/lib/x86_64-linux-gnu/libgeos_c.so ]; then \
    ln -s "$(ldconfig -p | awk '/libgeos_c\.so[^ ]*/{print $4; exit}')" /usr/lib/x86_64-linux-gnu/libgeos_c.so; \
  fi

# Vars de entorno que usan Django/pyproj
ENV VIRTUAL_ENV=/opt/venv
ENV PATH="/opt/venv/bin:$PATH"
ENV CUDA_HOME=/usr/local/cuda
ENV LD_LIBRARY_PATH=/usr/local/cuda/lib64:/usr/local/cuda/extras/CUPTI/lib64:$LD_LIBRARY_PATH

# Rutas de datos y libs GIS (ajustan búsquedas internas)
ENV GDAL_LIBRARY_PATH=/usr/lib/x86_64-linux-gnu/libgdal.so
ENV GEOS_LIBRARY_PATH=/usr/lib/x86_64-linux-gnu/libgeos_c.so
ENV GDAL_DATA=/usr/share/gdal
ENV PROJ_LIB=/usr/share/proj

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY . /app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=5 \
  CMD python -c "import socket; s=socket.socket(); s.settimeout(3); s.connect(('127.0.0.1',8000)); s.close()"

CMD ["gunicorn", "--bind", "0.0.0.0:8000", "app.wsgi:application"]
