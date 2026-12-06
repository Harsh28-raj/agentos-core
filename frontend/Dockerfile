# AgentOS frontend: build the Vite app from the pnpm workspace, serve the static files with nginx.
# Build context is the repo root (docker-compose.yml); frontend/Dockerfile.dockerignore keeps it small.
FROM node:24-alpine AS build
WORKDIR /repo
RUN npm install -g pnpm@12.25.1
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml .npmrc ./
COPY packages ./packages
COPY frontend ./frontend
RUN pnpm install --frozen-lockfile --filter "frontend..."
# The API URL is compiled into the bundle (Vite env), so it is a build argument
ARG VITE_API_BASE_URL=http://localhost:10000
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
RUN pnpm --filter frontend build

FROM nginx:1.27-alpine
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /repo/frontend/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=3s CMD wget -qO- http://127.0.0.1/ >/dev/null || exit 1
