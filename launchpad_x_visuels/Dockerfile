# Un seul programme à lancer : l'image de base de Home Assistant, avec S6 overlay, serait
# plus lourde, plus lente à arrêter, et rend parfois un code d'erreur à l'arrêt.
FROM alpine:3.24

WORKDIR /app
COPY package.json package-lock.json ./
RUN apk add --no-cache nodejs \
    && apk add --no-cache --virtual .construction npm \
    && npm ci --omit=dev --ignore-scripts --no-audit --no-fund \
    && apk del .construction \
    && rm -rf /root/.npm

COPY app.mjs meteo.mjs visuels.mjs ./

ARG BUILD_VERSION=dev
ENV APP_VERSION=${BUILD_VERSION}

CMD ["node", "/app/app.mjs"]
