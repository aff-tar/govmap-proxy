# GovMap basemaps -> Web Mercator XYZ tile proxy (MapProxy + Gunicorn)
# Portable: no Tailscale / host-specific paths baked in. All deployment
# settings come from environment variables (see .env.example).
FROM python:3.12-slim-bookworm

ARG MAPPROXY_VERSION=8.1.1
ARG GUNICORN_VERSION=27.0.1

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN groupadd -g 1000 mapproxy \
 && useradd -u 1000 -g 1000 -m -s /usr/sbin/nologin mapproxy

# Prebuilt PyPI wheels (Pillow, PyYAML, pyproj) bundle their native C/PROJ libs.
COPY requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt \
      "MapProxy==${MAPPROXY_VERSION}" "gunicorn==${GUNICORN_VERSION}" \
 && rm /tmp/requirements.txt

WORKDIR /app
COPY config.py validate.py entrypoint.sh mapproxy.yaml /app/
RUN chmod 0755 /app/entrypoint.sh

# Unprivileged default; compose overrides with PUID:PGID for bind mounts.
USER mapproxy
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; r=urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:8080/healthz',timeout=4); sys.exit(0 if r.status==200 else 1)"

ENTRYPOINT ["/app/entrypoint.sh"]
