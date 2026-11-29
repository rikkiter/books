FROM node:24.21.0-alpine AS build
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
ARG VITE_YANDEX_CLIENT_ID=
ARG VITE_WEB_ORIGIN=https://listai-dev.duckdns.org
ENV VITE_YANDEX_CLIENT_ID=$VITE_YANDEX_CLIENT_ID VITE_WEB_ORIGIN=$VITE_WEB_ORIGIN
RUN npm run build

FROM caddy:2.11.9-alpine
COPY --from=build /frontend/dist /srv
COPY backend/Caddyfile /etc/caddy/Caddyfile
