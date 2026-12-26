FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM caddy:2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv

EXPOSE 80 443 443/udp

# A private listener, because the public site only answers for SITE_ADDRESS.
# Checked every 2 s while starting (the default is 5 s), so that `up` finishes sooner.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --start-interval=2s --retries=3 \
  CMD ["wget", "-qO", "/dev/null", "http://127.0.0.1:8081/"]
