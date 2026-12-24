#!/bin/sh
# Validate MapProxy config strictly, then launch Gunicorn.
set -eu

: "${CACHE_DIR:?CACHE_DIR must be set}"
: "${LOCK_DIR:?LOCK_DIR must be set}"
: "${GOVMAP_TILE_URL:?GOVMAP_TILE_URL must be set}"
: "${GOVMAP_STREETS_URL:?GOVMAP_STREETS_URL must be set}"
: "${GOVMAP_LABELS_URL:?GOVMAP_LABELS_URL must be set}"
: "${GOVMAP_CIR_URL:?GOVMAP_CIR_URL must be set}"
: "${GOVMAP_HISTORIC_URL:?GOVMAP_HISTORIC_URL must be set}"
: "${GOVMAP_TOPO25K_URL:?GOVMAP_TOPO25K_URL must be set}"
: "${GOVMAP_PARKS_WMS_URL:?GOVMAP_PARKS_WMS_URL must be set}"
: "${GOVMAP_PARKS_LAYERS:?GOVMAP_PARKS_LAYERS must be set}"
: "${GOVMAP_PARKS_LEGACY_LAYERS:?GOVMAP_PARKS_LEGACY_LAYERS must be set}"
: "${GOVMAP_REFERER:?GOVMAP_REFERER must be set}"
: "${GOVMAP_USER_AGENT:?GOVMAP_USER_AGENT must be set}"

mkdir -p "$CACHE_DIR" "$LOCK_DIR/tiles"

python /app/validate.py "${MAPPROXY_CONFIG:-/app/mapproxy.yaml}"

exec gunicorn \
  --bind "0.0.0.0:8080" \
  --workers "${GUNICORN_WORKERS:-2}" \
  --threads "${GUNICORN_THREADS:-8}" \
  --timeout "${GUNICORN_TIMEOUT:-60}" \
  --max-requests "${GUNICORN_MAX_REQUESTS:-10000}" \
  --max-requests-jitter "${GUNICORN_MAX_REQUESTS_JITTER:-1000}" \
  --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}" \
  --no-control-socket \
  --access-logfile - \
  --access-logformat '%(h)s %(l)s %(u)s %(t)s "%(m)s %(U)s %(H)s" %(s)s %(b)s "%(f)s" "%(a)s"' \
  --error-logfile - \
  config:application
