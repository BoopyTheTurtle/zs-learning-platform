# Stage 1 builds the bundle. Stage 2 ships the static server, the bundle, and its configuration.
# The server is replaceable: any static server with reverse proxy support serves the same
# bundle and routes (ADR-0009). Developers run `npm run dev` on the host instead.

FROM node:24.13.0-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Demo profile buttons are off in a build. A demo image sets: --build-arg VITE_DEMO_PROFILES=1
ARG VITE_DEMO_PROFILES=
ENV VITE_DEMO_PROFILES=$VITE_DEMO_PROFILES
RUN npm run build

# This image runs nginx as a non-root user (uid 101).
FROM nginxinc/nginx-unprivileged:1.30.2-alpine
# The entrypoint renders the template with these seven variables only. Compose overrides the URLs.
# KNOWLEDGE_BODY_LIMIT_BYTES is knowledge's upload ceiling (KNOWLEDGE_MAX_UPLOAD_BYTES_OFFICE,
# 100 MB) plus its 1 MB form overhead. PROXY_TIMEOUT_S is the services' gateway timeout
# (CORE_GATEWAY_TIMEOUT_S, 300 s) plus a margin. Change either together with the service's
# setting; scripts/verify-closed-mode.sh compares them. FRAME_ANCESTORS lists the origins that
# may show the app in a frame (a learning platform that launches it, #258); 'none' by default.
ENV CORE_URL=http://core:8001 \
    KNOWLEDGE_URL=http://knowledge:8002 \
    GATEWAY_URL=http://ai-gateway:8003 \
    KNOWLEDGE_BODY_LIMIT_BYTES=105906176 \
    PROXY_TIMEOUT_S=330 \
    FRAME_ANCESTORS="'none'" \
    NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1 \
    NGINX_ENVSUBST_FILTER="^(CORE_URL|KNOWLEDGE_URL|GATEWAY_URL|KNOWLEDGE_BODY_LIMIT_BYTES|PROXY_TIMEOUT_S|FRAME_ANCESTORS|NGINX_LOCAL_RESOLVERS)$"
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 5173
