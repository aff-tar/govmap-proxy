"""WSGI entrypoint: MapProxy app + optional (disabled-by-default) auth gate.

ENABLE_AUTH=false (default) -> every request passes straight to MapProxy.
ENABLE_AUTH=true            -> requests must present AUTH_TOKEN via ONE of:
    * header  Authorization: Bearer <token>
    * header  X-Auth-Token: <token>
    * query   ?token=<token>   (works with plain XYZ URL templates in apps)
/healthz and CORS preflight (OPTIONS) are always handled without auth.
"""
import hmac
import os
from urllib.parse import parse_qsl, parse_qs, urlencode

from mapproxy.wsgiapp import make_wsgi_app

_TRUE = {"1", "true", "yes", "on"}


def _env_flag(name: str, default: str = "false") -> bool:
    return os.environ.get(name, default).strip().lower() in _TRUE


class HealthAndAuthMiddleware:
    """Tiny WSGI wrapper: /healthz, CORS preflight, and optional token check."""

    def __init__(self, app, enabled: bool, token: str):
        self.app = app
        self.enabled = enabled
        clean_token = token.strip()
        if enabled and not clean_token:
            raise RuntimeError("ENABLE_AUTH=true but AUTH_TOKEN is empty")
        self.token = clean_token.encode()

    def _supplied_token(self, environ) -> str:
        auth = environ.get("HTTP_AUTHORIZATION", "")
        if auth[:7].lower() == "bearer ":
            return auth[7:].strip()
        if environ.get("HTTP_X_AUTH_TOKEN"):
            return environ["HTTP_X_AUTH_TOKEN"].strip()
        qs = parse_qs(environ.get("QUERY_STRING", ""))
        return (qs.get("token") or [""])[0].strip()

    @staticmethod
    def _cors_headers() -> list[tuple[str, str]]:
        origin = os.environ.get("CORS_ALLOW_ORIGIN", "*").strip()
        if not origin:
            return []
        headers = [("Access-Control-Allow-Origin", origin)]
        if origin != "*":
            headers.append(("Vary", "Origin"))
        return headers

    @staticmethod
    def _strip_token_param(environ) -> None:
        raw_qs = environ.get("QUERY_STRING", "")
        if "token" not in raw_qs:
            return
        pairs = [(k, v) for k, v in parse_qsl(raw_qs, keep_blank_values=True) if k != "token"]
        environ["QUERY_STRING"] = urlencode(pairs)

    def __call__(self, environ, start_response):
        if environ.get("PATH_INFO") == "/healthz":
            start_response("200 OK", [
                ("Content-Type", "text/plain"),
                ("Cache-Control", "no-store"),
            ])
            return [b"ok\n"]

        if environ.get("REQUEST_METHOD") == "OPTIONS":
            headers = [
                ("Cache-Control", "no-store"),
                ("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS"),
                ("Access-Control-Allow-Headers", "Authorization, X-Auth-Token"),
                ("Access-Control-Max-Age", "86400"),
                *self._cors_headers(),
            ]
            start_response("204 No Content", headers)
            return []

        if self.enabled:
            supplied = self._supplied_token(environ).encode()
            if not hmac.compare_digest(supplied, self.token):
                start_response("401 Unauthorized", [
                    ("Content-Type", "text/plain"),
                    ("Cache-Control", "no-store"),
                    ("WWW-Authenticate", 'Bearer realm="govmap-proxy"'),
                    *self._cors_headers(),
                ])
                return [b"unauthorized\n"]

        self._strip_token_param(environ)
        return self.app(environ, start_response)


_mapproxy_app = make_wsgi_app(os.environ.get("MAPPROXY_CONFIG", "/app/mapproxy.yaml"))

application = HealthAndAuthMiddleware(
    _mapproxy_app,
    enabled=_env_flag("ENABLE_AUTH"),
    token=os.environ.get("AUTH_TOKEN", ""),
)
