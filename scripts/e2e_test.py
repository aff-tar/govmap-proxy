#!/usr/bin/env python3
"""End-to-end tile check for all 6 GovMap layers, /healthz, and CORS OPTIONS:
  python3 scripts/e2e_test.py <base_url> [lat lon] [want_cors]
Verifies HTTP 200, Content-Type, CORS headers, pixel variance, cache-hit latency,
z=20 support, and that govmap_combined differs from govmap_ortho.
"""
import io
import math
import sys
import time
import urllib.error
import urllib.request

from PIL import Image, ImageChops, ImageStat

if len(sys.argv) < 2:
    print(f"Usage: {sys.argv[0]} <base_url> [lat lon] [want_cors]", file=sys.stderr)
    sys.exit(2)

BASE = sys.argv[1].rstrip("/")
LAT, LON = (float(sys.argv[2]), float(sys.argv[3])) if len(sys.argv) > 3 else (32.82, 34.99)
WANT_CORS = sys.argv[4] if len(sys.argv) > 4 else "*"
R = 6378137.0
ORIGIN = math.pi * R

LAYERS = [
    ("govmap_streets",  "png",  "image/png",  (14, 16)),
    ("govmap_ortho",    "jpeg", "image/jpeg", (14, 16, 20)),
    ("govmap_combined", "jpeg", "image/jpeg", (14, 16)),
    ("govmap_cir",      "jpeg", "image/jpeg", (14, 16, 20)),
    ("govmap_historic", "png",  "image/png",  (14,)),
    ("govmap_topo25k",  "png",  "image/png",  (14, 16)),
]


def xyz(lat, lon, z):
    n = 2 ** z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return x, y


def bbox3857(z, x, y):
    size = 2 * ORIGIN / 2 ** z
    minx = -ORIGIN + x * size
    maxy = ORIGIN - y * size
    return minx, maxy - size, minx + size, maxy


def fetch(url, method="GET", headers=None):
    t = time.perf_counter()
    req = urllib.request.Request(url, method=method, headers=headers or {})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=60) as r:
            body = r.read()
            hdrs = {k.lower(): v for k, v in r.headers.items()}
            return r.status, hdrs, body, (time.perf_counter() - t) * 1000
    except urllib.error.HTTPError as exc:
        hdrs = {k.lower(): v for k, v in exc.headers.items()}
        return exc.code, hdrs, exc.read(), (time.perf_counter() - t) * 1000
    except urllib.error.URLError as exc:
        return 0, {}, str(exc).encode(), (time.perf_counter() - t) * 1000


ok = True

# 1. /healthz
hs, hh, hb, hms = fetch(f"{BASE}/healthz")
h_good = hs == 200 and hb.strip() == b"ok"
ok &= h_good
print(f"healthz          status={hs} body={hb.strip()!r} {hms:.0f}ms  {'PASS' if h_good else 'FAIL'}")

# 2. CORS preflight OPTIONS (must return 204, empty body, preflight headers)
x14, y14 = xyz(LAT, LON, 14)
opt_url = f"{BASE}/tiles/govmap_ortho/GLOBAL_WEBMERCATOR/14/{x14}/{y14}.jpeg"
os_, oh, ob, oms = fetch(
    opt_url,
    method="OPTIONS",
    headers={"Origin": "https://example.invalid", "Access-Control-Request-Method": "GET"},
)
o_good = (
    os_ == 204
    and ob == b""
    and oh.get("access-control-allow-origin") == WANT_CORS
    and "GET" in oh.get("access-control-allow-methods", "")
    and "Authorization" in oh.get("access-control-allow-headers", "")
)
ok &= o_good
print(f"options_preflight status={os_} bytes={len(ob)} cors={oh.get('access-control-allow-origin')!r} {oms:.0f}ms  {'PASS' if o_good else 'FAIL'}")

# 3. All 6 layers (cold + warm)
z14_imgs = {}
for layer, ext, want_ct, zooms in LAYERS:
    for z in zooms:
        x, y = xyz(LAT, LON, z)
        url = f"{BASE}/tiles/{layer}/GLOBAL_WEBMERCATOR/{z}/{x}/{y}.{ext}"
        hdr = {"Origin": "https://example.invalid"}
        s1, h1, b1, ms1 = fetch(url, headers=hdr)
        s2, h2, b2, ms2 = fetch(url, headers=hdr)
        stddev = 0.0
        size = None
        if s1 == 200 and b1:
            try:
                img = Image.open(io.BytesIO(b1)).convert("RGB")
                size = img.size
                if z == 14:
                    z14_imgs[layer] = img
                stddev = sum(ImageStat.Stat(img).stddev) / 3
            except Exception:
                size = None
        ct1, ct2 = h1.get("content-type"), h2.get("content-type")
        cors1, cors2 = h1.get("access-control-allow-origin"), h2.get("access-control-allow-origin")
        good = (
            s1 == 200 and s2 == 200
            and ct1 == want_ct and ct2 == want_ct
            and cors1 == WANT_CORS and cors2 == WANT_CORS
            and size == (256, 256) and stddev > 5 and b1 == b2
        )
        ok &= good
        bb = bbox3857(z, x, y)
        print(f"{layer:16s} z={z} x={x} y={y}  {'PASS' if good else 'FAIL'}")
        print(f"  status={s1}/{s2} type={ct1} cors={cors1!r} bytes={len(b1)} stddev={stddev:.1f} 1st={ms1:.0f}ms 2nd={ms2:.0f}ms")
        if layer == "govmap_ortho":
            print(f"  EPSG:3857 bbox minx={bb[0]:.3f} miny={bb[1]:.3f} maxx={bb[2]:.3f} maxy={bb[3]:.3f}")

if "govmap_ortho" in z14_imgs and "govmap_combined" in z14_imgs:
    diff = ImageChops.difference(z14_imgs["govmap_ortho"], z14_imgs["govmap_combined"])
    mad = sum(ImageStat.Stat(diff).mean) / 3
    diff_ok = mad > 1.0
    ok &= diff_ok
    print(f"combined_vs_ortho z=14 mean_abs_diff={mad:.2f}  {'PASS' if diff_ok else 'FAIL'}")

# 4. National parks & nature reserves overlays at Mount Carmel (32.73, 35.01)
for park_layer in ("govmap_parks", "govmap_parks_legacy"):
    for z in (13, 14):
        px, py = xyz(32.73, 35.01, z)
        purl = f"{BASE}/tiles/{park_layer}/GLOBAL_WEBMERCATOR/{z}/{px}/{py}.png"
        hdr = {"Origin": "https://example.invalid"}
        s1, h1, b1, ms1 = fetch(purl, headers=hdr)
        s2, h2, b2, ms2 = fetch(purl, headers=hdr)
        stddev = 0.0
        size = None
        mode = None
        if s1 == 200 and b1:
            try:
                im = Image.open(io.BytesIO(b1))
                mode = im.mode
                size = im.size
                stddev = sum(ImageStat.Stat(im.convert("RGB")).stddev) / 3
            except Exception:
                size = None
        good = (
            s1 == 200 and s2 == 200
            and h1.get("content-type") == "image/png"
            and h1.get("access-control-allow-origin") == WANT_CORS
            and size == (256, 256) and stddev > 5 and b1 == b2
        )
        ok &= good
        print(f"{park_layer:21s} z={z} x={px} y={py}  {'PASS' if good else 'FAIL'}")
        print(f"  status={s1}/{s2} type={h1.get('content-type')} mode={mode} bytes={len(b1)} stddev={stddev:.1f} 1st={ms1:.0f}ms 2nd={ms2:.0f}ms")

sys.exit(0 if ok else 1)
