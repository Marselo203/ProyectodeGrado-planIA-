FROM python:3.10-slim-bullseye

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
ENV SEG_MODEL_DIR=/app/models/segmodel

COPY models/ /app/models/

# Dependencias del sistema
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential gcc gfortran \
    libopenblas-dev liblapack-dev libatlas-base-dev \
    libproj-dev gdal-bin libgeos-dev libgdal-dev \
    libomp-dev libhdf5-dev libcurl4-openssl-dev libssl-dev \
    libgl1 libglib2.0-0 \
    # --- CairoSVG deps ---
    libcairo2 \
    libpango-1.0-0 libpangocairo-1.0-0 \
    libgdk-pixbuf-2.0-0 \
    librsvg2-2 \
    fonts-dejavu-core \
    # opcional si llegara a pedirlo:
    libffi-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN python -m pip install --upgrade pip setuptools wheel
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000
