"""Strict MapProxy configuration and auth validation (fails on errors & warnings).

Usage: python validate.py [/app/mapproxy.yaml]
Runs automatically from entrypoint.sh before Gunicorn starts.
"""
import os
import sys
import warnings

from mapproxy.config.loader import ConfigurationError, load_configuration

_TRUE = {"1", "true", "yes", "on"}


def main(path: str) -> int:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            conf = load_configuration(mapproxy_conf=path, ignore_warnings=False)
            conf.configured_services()
        except ConfigurationError as exc:
            print(f"[validate] INVALID {path}: {exc}", file=sys.stderr)
            return 1

    if caught:
        for w in caught:
            print(f"[validate] WARNING: {w.message}", file=sys.stderr)
        return 1

    for src_name, src_conf in (conf.configuration.get("sources") or {}).items():
        url = (src_conf or {}).get("url") or ((src_conf or {}).get("req") or {}).get("url")
        if url is not None and (not str(url).strip() or "${" in str(url)):
            print(f"[validate] ERROR: invalid or unexpanded url on source '{src_name}': {url!r}", file=sys.stderr)
            return 1

    if os.environ.get("ENABLE_AUTH", "false").strip().lower() in _TRUE:
        if not os.environ.get("AUTH_TOKEN", "").strip():
            print("[validate] ERROR: ENABLE_AUTH=true but AUTH_TOKEN is empty", file=sys.stderr)
            return 1

    print(f"[validate] OK: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "/app/mapproxy.yaml"))
