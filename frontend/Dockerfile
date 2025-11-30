# Frontend Dockerfile
FROM node:20-alpine

WORKDIR /app

# instalar deps primero para cache
COPY package.json package-lock.json* ./
RUN npm ci || npm install
RUN npm install react-router-dom
RUN npm install @svgdotjs/svg.js @svgdotjs/svg.draggable.js
# copiar el resto
COPY . .

# Vite en modo dev exponiendo host
EXPOSE 5173

# VITE_API_URL llega por env/compose
ENV HOST=0.0.0.0
CMD ["npm","run","dev","--","--host","0.0.0.0","--port","5173"]
