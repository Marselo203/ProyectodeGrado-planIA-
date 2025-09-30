# Usa una imagen base de NVIDIA CUDA que sea compatible con TensorFlow 2.15.0
# y que incluya Python. nvidia/cuda:11.8.0-cudnn8-devel-ubuntu22.04
# suele incluir más herramientas de desarrollo, incluyendo Python o al menos facilita su instalación.
# Otra opción: una imagen de Python con CUDA, como nvcr.io/nvidia/tensorflow:23.09-tf2-py3 (ver nota abajo)
# O simplemente instalamos Python como en la imagen slim-bullseye
FROM nvidia/cuda:11.8.0-cudnn8-runtime-ubuntu22.04

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
ENV SEG_MODEL_DIR=/app/models/segmodel

# Primero, asegúrate de que Python y pip estén instalados en la imagen base de CUDA.
# La imagen 'runtime' podría no traer 'python' o 'pip' de forma predeterminada,
# o podría no estar en el PATH como esperamos.
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 \
    python3-pip \
    # Agrega otras dependencias del sistema que necesites, como las que ya tenías:
    build-essential gcc gfortran \
    libopenblas-dev liblapack-dev libatlas-base-dev \
    libproj-dev gdal-bin libgeos-dev libgdal-dev \
    libomp-dev libhdf5-dev libcurl4-openssl-dev libssl-dev \
    libgl1 libglib2.0-0 \
    libcairo2 \
    libpango-1.0-0 libpangocairo-1.0-0 \
    libgdk-pixbuf-2.0-0 \
    librsvg2-2 \
    fonts-dejavu-core \
    libffi-dev \
    wget unzip \
    && rm -rf /var/lib/apt/lists/*

# Asegúrate de usar 'python3' y 'pip3' explícitamente si es necesario,
# o crea enlaces simbólicos si 'python' no apunta a 'python3'.
# En Ubuntu 22.04, `python` no existe por defecto, solo `python3`.
RUN update-alternatives --install /usr/bin/python python /usr/bin/python3 1 \
    && update-alternatives --install /usr/bin/pip pip /usr/bin/pip3 1

# Ahora que Python y pip están confirmados, procede con la instalación de dependencias.
COPY requirements.txt .
RUN python -m pip install --upgrade pip setuptools wheel
RUN pip install --no-cache-dir -r requirements.txt

COPY models/ /app/models/
COPY . .

EXPOSE 8000