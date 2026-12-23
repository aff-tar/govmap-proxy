# MIGRATION — moving off the home Tailscale host to public hosting

The container, `mapproxy.yaml`, `docker-compose.yml`, and `config.py` are
host-agnostic. Only `.env`, `compose.override.yml` (host-local, not copied),
and the ingress layer change.

## Step 1 — Confirm the new host can reach GovMap (do this FIRST)
Non-Israeli datacenter IPs may be geo-blocked or rate-limited by GovMap's
CloudFront. From the target host:

    curl -sSI -A 'Mozilla/5.0' -H 'Referer: https://www.govmap.gov.il/' \
      https://basemaps.govmap.gov.il/tms/orto2026me/14/9784/6609.jpg

Expect `HTTP/2 200` + `content-type: image/jpeg`. A 403/timeout means pick
an Israeli region (e.g. AWS `il-central-1`) or keep it at home.

## Step 2 — Copy the project, prepare data dir, and set new `.env` values
    rsync -a --exclude .env --exclude compose.override.yml --exclude data/ --exclude logs/ \
      ~/govmap-proxy/ newhost:~/govmap-proxy/
    # optional: also copy data/cache to pre-warm
    cd ~/govmap-proxy
    cp .env.example .env && chmod 600 .env
    mkdir -p data/cache data/locks logs
    chown "${PUID:-1000}:${PGID:-1000}" data data/cache data/locks

Edit `.env` on the new host:
- `HOST_DATA_DIR` — local disk path (never NFS/SMB: lock files need local FS)
- `CACHE_MAX_BYTES`, `PUID`/`PGID` (owner of `HOST_DATA_DIR`)
- `CORS_ALLOW_ORIGIN` — tighten to the exact app origin if known
- `ENABLE_AUTH=true` + `AUTH_TOKEN=$(openssl rand -hex 32)`
- `DOCKER_SUBNET`/`DOCKER_GATEWAY` + `FORWARDED_ALLOW_IPS` if the subnet collides
  (if Caddy/Nginx runs in a container on the same Docker network, include that
  container's IP or subnet in `FORWARDED_ALLOW_IPS`).

Then build/start and add the hourly cache-prune cron job:

    docker compose up -d --build
    (crontab -l 2>/dev/null; echo "17 * * * * $HOME/govmap-proxy/scripts/cache-prune.sh >> $HOME/govmap-proxy/logs/cache-prune.log 2>&1") | crontab -

When rotating any `GOVMAP_*_URL` in `.env` later (or recovering from transient
upstream errors), wipe the affected cache and recreate:

    rm -rf ~/govmap-proxy/data/cache/* && docker compose up -d --force-recreate

## Step 3 — Put a public reverse proxy in front of `127.0.0.1:${BIND_PORT}`
Keep `BIND_ADDR=127.0.0.1`; the proxy owns TLS. It must pass `Host`,
`X-Forwarded-Host`, `X-Forwarded-Proto`, `X-Forwarded-For` (and `X-Script-Name`
if mounted under a subpath, e.g. `/govmap`), strip untrusted `X-Script-Name`
from clients, add rate limiting and access control, and avoid logging
`?token=` query strings or secret path prefixes.

Caddy example (`Caddyfile`):

    tiles.example.com {
        log {
            output file /var/log/caddy/tiles.log
            format filter {
                wrap json
                fields {
                    request>uri query {
                        replace token REDACTED
                    }
                }
            }
        }
        @allowed path /tiles/* /wmts/*
        reverse_proxy @allowed 127.0.0.1:8091 {
            header_up X-Forwarded-Host {host}
            header_up -X-Script-Name
        }
        respond 404
        # rate limiting needs the caddy-ratelimit plugin
    }

Nginx (subpath) snippet:

    limit_req_zone $binary_remote_addr zone=tiles:10m rate=30r/s;
    # Use $uri (path without query string) in access_log if ?token= is enabled.
    log_format noquery '$remote_addr - [$time_local] "$request_method $uri $server_protocol" $status $body_bytes_sent';

    location ~ ^/govmap/((?:tiles|wmts)/.*)$ {
        access_log /var/log/nginx/tiles.log noquery;
        limit_req zone=tiles burst=200 nodelay;
        proxy_pass http://127.0.0.1:8091/$1$is_args$args;
        proxy_set_header Host $http_host;
        proxy_set_header X-Forwarded-Host $http_host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Script-Name /govmap;
    }

Access-control options (check which ones Mapeak supports):
- **Token in URL** (`ENABLE_AUTH=true`, URL `...{y}.jpeg?token=XYZ`) — works
  with any app that accepts a plain XYZ template. Most compatible; use the
  log redaction above so tokens are not written to proxy logs.
- **Basic Auth** at the proxy — only if Mapeak sends `user:pass@` or headers.
- **Secret path prefix** at the proxy (`/s3cr3t/tiles/...` + `X-Script-Name`) —
  also redact or disable path logging if treated as a secret.
- **IP allowlist** — only for fixed client IPs.

Finally set `CORS_ALLOW_ORIGIN` to the real origin (or keep `*` for
native/mobile apps that don't send Origin).

## Step 4 — Tear down the old home deployment
    sudo tailscale serve reset
    cd ~/govmap-proxy && docker compose down
    crontab -e   # remove the cache-prune line
