FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24

# alsa-lib est appelée depuis Python : rien à compiler.
RUN apk add --no-cache alsa-lib

COPY requirements.txt /tmp/
RUN pip3 install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt

COPY launchpad_bridge /app/launchpad_bridge

ARG BUILD_VERSION=dev
ENV APP_VERSION=${BUILD_VERSION} PYTHONPATH=/app PYTHONUNBUFFERED=1

# S6 overlay ne transmet pas les variables d'environnement (dont SUPERVISOR_TOKEN)
# à la commande : with-contenv les rétablit.
CMD ["with-contenv", "python3", "-m", "launchpad_bridge"]
