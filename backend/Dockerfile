# Imagen específica con CUDA 12.8, cuDNN y herramientas de desarrollo
FROM nvidia/cuda:12.8.0-cudnn-devel-ubuntu24.04

# Evitar preguntas interactivas durante la instalación
ENV DEBIAN_FRONTEND=noninteractive

# Instalar Python y dependencias del sistema
RUN apt-get update && apt-get install -y \
    python3 \
    python3-full \
    python3-venv \
    python3-pip \
    git \
    wget \
    curl \
    build-essential \
    cmake \
    pkg-config \
    libsm6 \
    libxext6 \
    libxrender-dev \
    libglib2.0-0 \
    libgl1 \
    libopencv-dev \
    ocl-icd-libopencl1 \
    opencl-headers \
    clinfo \
    && rm -rf /var/lib/apt/lists/*

# Solo crear enlace para python (pip no es necesario)
RUN ln -sf /usr/bin/python3 /usr/bin/python

# Verificación básica de CUDA
RUN echo "=== CUDA Verification ===" && \
    nvcc --version && \
    echo "CUDA tools installed successfully"

# Crear directorio de trabajo
WORKDIR /app

# Crear entorno virtual usando python3 explícitamente
RUN python3 -m venv /app/.venv

# Copiar requirements.txt
COPY requirements.txt .

# Instalar dependencias usando el pip del entorno virtual
RUN /app/.venv/bin/pip install --upgrade pip && \
    /app/.venv/bin/pip install --no-cache-dir -r requirements.txt

# Configurar entorno por defecto
ENV VIRTUAL_ENV=/app/.venv
ENV PATH="/app/.venv/bin:$PATH"
ENV CUDA_HOME=/usr/local/cuda
ENV LD_LIBRARY_PATH=/usr/local/cuda/lib64:/usr/local/cuda/extras/CUPTI/lib64:$LD_LIBRARY_PATH


# Script de inicio
RUN echo 'source /app/.venv/bin/activate' >> /root/.bashrc

# Comando por defecto
CMD ["/bin/bash", "-c", "source /app/.venv/bin/activate && /bin/bash"]