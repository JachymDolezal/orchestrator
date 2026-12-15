# Built from the repository root (it needs packages/orchestrator-ui):
#   docker build -f demo-dashboard/Dockerfile .
FROM node:22-alpine AS build
WORKDIR /app/demo-dashboard
COPY packages/orchestrator-ui /app/packages/orchestrator-ui
COPY demo-dashboard/package.json demo-dashboard/package-lock.json ./
RUN npm ci
COPY demo-dashboard ./
# The VITE_* values are public and baked into the bundle at build time.
ARG VITE_ORCHESTRATOR_URL=http://localhost:8000
ARG VITE_OIDC_ISSUER=http://localhost:8080/realms/orchestrator
ARG VITE_OIDC_CLIENT_ID=dashboard
ENV VITE_ORCHESTRATOR_URL=$VITE_ORCHESTRATOR_URL VITE_OIDC_ISSUER=$VITE_OIDC_ISSUER VITE_OIDC_CLIENT_ID=$VITE_OIDC_CLIENT_ID
RUN npm run build

FROM nginx:1.27-alpine
COPY --from=build /app/demo-dashboard/dist /usr/share/nginx/html
# A single-page app: every path serves index.html (the login redirect returns to /).
RUN printf 'server {\n  listen 80;\n  root /usr/share/nginx/html;\n  location / { try_files $uri /index.html; }\n}\n' > /etc/nginx/conf.d/default.conf
