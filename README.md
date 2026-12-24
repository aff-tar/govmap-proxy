# GovMap Tile Proxy

Portable, self-hosted [MapProxy](https://mapproxy.org/) (`8.1.1`) + Gunicorn Docker service that proxies and caches all 6 Israeli [GovMap](https://www.govmap.gov.il/) `EPSG:3857` XYZ basemaps plus national parks & nature reserves overlays behind loopback (`127.0.0.1`), ready for private Tailscale Serve exposure or a public reverse proxy (Caddy / Nginx / Traefik).

## Why a Proxy?

The 2025+ GovMap revamp serves basemaps directly in Web Mercator (`EPSG:3857`, north-west XYZ origin), so coordinate reprojection is no longer needed—however, direct tile requests without a matching browser `User-Agent` and `Referer: https://www.govmap.gov.il/` return `401`/`403`. This proxy:

- Injects the required upstream `User-Agent` and `Referer` headers.
- Caches tiles locally on disk with an optional size-capped eviction cron script (`scripts/cache-prune.sh`).
- Composites `govmap_combined` (orthophoto + transparent Hebrew road/label overlay) into a single XYZ layer.
- Parameterizes upstream layer URLs in `.env` so future GovMap layer ID rotations require zero YAML edits.
- Includes an optional, disabled-by-default token auth middleware (`ENABLE_AUTH=true`) and CORS preflight handling for public VPS deployments.

## Repository Layout

```text
.
├── .dockerignore
├── .env.example             # Parameterized settings template (no secrets)
├── .gitignore
├── Dockerfile               # python:3.12-slim-bookworm + MapProxy + Gunicorn
├── MIGRATION.md             # Checklist for moving from Tailscale to a public VPS
├── README.md
├── config.py                # WSGI entrypoint (/healthz, CORS preflight, optional auth)
├── docker-compose.yml       # Hardened loopback-only service definition
├── entrypoint.sh            # Env checks, strict config validation, Gunicorn launch
├── mapproxy.yaml            # 6 GovMap basemaps + 2 parks overlays (TMS XYZ + WMTS, demo disabled)
├── requirements.txt         # Pinned runtime Python dependencies
├── validate.py              # Strict MapProxy + auth config validator
└── scripts/
    ├── cache-prune.sh       # Oldest-first tile eviction above CACHE_MAX_BYTES
    └── e2e_test.py          # End-to-end check (/healthz, OPTIONS, all 8 layers)
```

## Quick Start

1. Copy `.env.example` to `.env` and prepare local data/log directories:

   ```bash
   cp .env.example .env && chmod 600 .env
   mkdir -p data/cache data/locks logs
   ```

2. Build and start the container (bound to `127.0.0.1:8091` by default):

   ```bash
   docker compose up -d --build
   ```

3. Expose privately over Tailscale Serve (tailnet-only, no Funnel):

   ```bash
   sudo tailscale serve --bg 8091
   sudo tailscale serve status
   sudo tailscale funnel status
   ```

4. *(Optional)* Add an hourly cache-pruning cron job (`CACHE_MAX_BYTES` defaults to `2147483648` / 2 GiB):

   ```bash
   (crontab -l 2>/dev/null; echo "17 * * * * $PWD/scripts/cache-prune.sh >> $PWD/logs/cache-prune.log 2>&1") | crontab -
   ```

## Available XYZ Endpoints

Replace `<host>` with `https://<node>.<tailnet>.ts.net` (or `http://127.0.0.1:8091` locally):

| Layer | Description | Format | Zoom Range | XYZ URL Template |
|---|---|---|---|---|
| `govmap_streets` | Streets & buildings | `image/png` | `7..19` | `<host>/tiles/govmap_streets/GLOBAL_WEBMERCATOR/{z}/{x}/{y}.png` |
| `govmap_ortho` | Aerial orthophoto | `image/jpeg` | `7..20` | `<host>/tiles/govmap_ortho/GLOBAL_WEBMERCATOR/{z}/{x}/{y}.jpeg` |
| `govmap_combined` | Orthophoto + roads/labels | `image/jpeg` | `7..19` | `<host>/tiles/govmap_combined/GLOBAL_WEBMERCATOR/{z}/{x}/{y}.jpeg` |
| `govmap_cir` | Color-infrared (CIR) | `image/jpeg` | `4..20` | `<host>/tiles/govmap_cir/GLOBAL_WEBMERCATOR/{z}/{x}/{y}.jpeg` |
| `govmap_historic` | Historic 1935 (1:100k) | `image/png` | `9..15` | `<host>/tiles/govmap_historic/GLOBAL_WEBMERCATOR/{z}/{x}/{y}.png` |
| `govmap_topo25k` | Topographic 1:25,000 | `image/png` | `14..18` | `<host>/tiles/govmap_topo25k/GLOBAL_WEBMERCATOR/{z}/{x}/{y}.png` |
| `govmap_parks` | Parks & reserves (detailed plans, transparent) | `image/png` | `0..20` | `<host>/tiles/govmap_parks/GLOBAL_WEBMERCATOR/{z}/{x}/{y}.png` |
| `govmap_parks_legacy` | Parks & reserves (legacy, transparent) | `image/png` | `0..20` | `<host>/tiles/govmap_parks_legacy/GLOBAL_WEBMERCATOR/{z}/{x}/{y}.png` |

## Verification & Maintenance

Run the end-to-end test suite (verifies `/healthz`, `OPTIONS` CORS preflight, HTTP `200`, `Content-Type`, pixel variance, `z=20`, and cache-hit latency):

```bash
python3 scripts/e2e_test.py https://<node>.<tailnet>.ts.net
```

### Snap-Packaged Docker Note

`docker-compose.yml` enables `security_opt: [no-new-privileges:true]` with default AppArmor. On Ubuntu hosts running **snap-packaged Docker**, `docker-default` AppArmor can deny `kill` signals from `snap.docker.dockerd` and `exec` under `no-new-privileges`. On such hosts, create a local gitignored `compose.override.yml`:

```yaml
services:
  mapproxy:
    security_opt: !override
      - apparmor:unconfined
```

### Moving to a Public VPS

See [MIGRATION.md](MIGRATION.md) for the step-by-step checklist (upstream geo-block check, Caddy/Nginx TLS + rate limiting + log redaction, `ENABLE_AUTH=true`, and tightening `CORS_ALLOW_ORIGIN`).
