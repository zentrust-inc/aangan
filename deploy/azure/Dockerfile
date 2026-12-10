FROM node:22-bookworm-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=secret,id=npm_ca \
    if [ -f /run/secrets/npm_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/npm_ca; fi; \
    npm ci --no-audit --no-fund
COPY tools/demo_build.mjs tools/demo_build.mjs
COPY register/ register/
COPY forms/library/ forms/library/
COPY codes/labs.csv codes/vitals.csv codes/
RUN npm run build
RUN chmod -R a+rX register/static

FROM nginx:1.28-alpine
COPY deploy/azure/default.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/register/static/ /usr/share/nginx/html/
