FROM python:3.10-slim-bullseye

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Instala numpy de forma binaria y compatible
RUN pip install numpy==1.21.0 --only-binary :all:

# Dependencias del sistema necesarias para la compilación de numpy y otras librerías
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gcc \
    gfortran \
    libopenblas-dev \
    liblapack-dev \
    libatlas-base-dev \
    libproj-dev \
    gdal-bin \
    libgeos-dev \
    libgdal-dev \
    libomp-dev \
    libhdf5-dev \
    libcurl4-openssl-dev \
    libssl-dev \
    && rm -rf /var/lib/apt/lists/* \
    && apt-get clean

# Copia requirements.txt al contenedor y actualiza pip
COPY requirements.txt .

# Asegúrate de tener la versión correcta de pip
RUN python -m pip install --upgrade pip

# Verifica que numpy esté instalado correctamente
RUN python -c "import numpy; print(numpy.__version__)"

# Instala las dependencias desde requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000
