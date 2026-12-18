"""MCP server entrypoint for stdio and Streamable HTTP.

Run: python -m src.travel_mcp
     python -m src.travel_mcp --http --port 8765

Serves the travel-mcp surface (read-only travel tools, no bank operations)
by default. Set TRAVEL_SURFACE=full (also: tbank|unified) to serve the legacy
unified T-Bank surface for backward compatibility.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, Response

from .install_page import INSTALL_PAGE_HOST, InstallPageRedirectRoute, install_page


def _select_surface() -> tuple[object, str]:
    surface = os.environ.get("TRAVEL_SURFACE", "travel").strip().lower()
    if surface in {"full", "tbank", "unified"}:
        from ..server import mcp as unified_mcp
        return unified_mcp, "tbank-mcp"
    from .app import mcp as travel_mcp
    return travel_mcp, "travel-mcp"


mcp, SERVICE_NAME = _select_surface()

_DARTS_APP_ROOT = Path(__file__).with_name("static") / "darts-app"


@mcp.custom_route("/", methods=["GET"], include_in_schema=False)
async def home(request: Request) -> Response:
    if SERVICE_NAME == "travel-mcp" and request.url.hostname == INSTALL_PAGE_HOST:
        return install_page()
    return await health(request)


@mcp.custom_route("/health", methods=["GET"], include_in_schema=False)
async def health(_request: Request) -> JSONResponse:
    """Expose the health endpoint used by the deployment platform."""
    return JSONResponse({"ok": True, "service": SERVICE_NAME})


@mcp.custom_route("/darts-app", methods=["GET"], include_in_schema=False)
async def darts_app_redirect(_request: Request) -> RedirectResponse:
    """Keep relative browser assets working when the trailing slash is omitted."""
    return RedirectResponse(url="/darts-app/", status_code=307)


@mcp.custom_route("/darts-app/{path:path}", methods=["GET"], include_in_schema=False)
async def darts_app(request: Request) -> Response:
    """Serve the Darts single-page application without changing the MCP surface."""
    root = _DARTS_APP_ROOT.resolve()
    requested_path = request.path_params.get("path", "")
    candidate = (root / requested_path).resolve()

    if not candidate.is_relative_to(root):
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    if candidate.is_file():
        return FileResponse(candidate)

    index = root / "index.html"
    if index.is_file() and not Path(requested_path).suffix:
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return JSONResponse({"detail": "Not Found"}, status_code=404)


_DEFAULT_HTTP_HOST = "127.0.0.1"
_DEFAULT_HTTP_PORT = 8765


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Travel MCP (stdio or Streamable HTTP)")
    transport = parser.add_mutually_exclusive_group()
    transport.add_argument(
        "--stdio",
        action="store_true",
        help="Serve over stdio (default unless TRAVEL_MCP_TRANSPORT=http)",
    )
    transport.add_argument(
        "--http",
        action="store_true",
        help="Serve Streamable HTTP on --host/--port (path /mcp)",
    )
    parser.add_argument("--host", default=os.environ.get("TRAVEL_MCP_HOST", _DEFAULT_HTTP_HOST))
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get(
            "PORT", os.environ.get("TRAVEL_MCP_PORT", str(_DEFAULT_HTTP_PORT))
        )),
    )
    return parser.parse_args(argv)


def _want_http(args: argparse.Namespace) -> bool:
    if args.http:
        return True
    if args.stdio:
        return False
    env = os.environ.get("TRAVEL_MCP_TRANSPORT", "stdio").strip().lower()
    return env in {"http", "streamable-http", "streamable_http"}


def _http_transport_security(bind_host: str) -> object | None:
    """Replace FastMCP's localhost-only Host check when we bind beyond loopback.

    FastMCP enables DNS-rebinding protection at construction time based on the
    default host (127.0.0.1). We later change ``settings.host`` for ``--http``,
    so the leftover allow-list still rejects Traefik's public Host header.
    """
    from mcp.server.transport_security import TransportSecuritySettings

    relax = os.environ.get("TRAVEL_MCP_RELAX_DNS_REBINDING", "").strip().lower()
    if relax in {"1", "true", "yes"}:
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)

    public = os.environ.get("TRAVEL_MCP_PUBLIC_HOST", "").strip()
    hosts = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    origins = [
        "http://127.0.0.1:*",
        "http://localhost:*",
        "http://[::1]:*",
    ]
    if bind_host not in {"127.0.0.1", "localhost", "::1"}:
        hosts.append(f"{bind_host}:*")
    if public:
        hosts.extend([public, f"{public}:*"])
        origins.extend(
            [
                f"https://{public}",
                f"https://{public}:*",
                f"http://{public}",
                f"http://{public}:*",
            ]
        )
    extra_origins = os.environ.get("TRAVEL_MCP_ALLOWED_ORIGINS", "").strip()
    if extra_origins:
        origins.extend(item.strip() for item in extra_origins.split(",") if item.strip())
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=hosts,
        allowed_origins=origins,
    )


def main(argv: list[str] | None = None) -> None:
    """Serve the registered MCP tools over stdio or Streamable HTTP."""
    args = _parse_args(argv)
    if _want_http(args):
        import uvicorn

        mcp.settings.host = args.host
        mcp.settings.port = args.port
        mcp.settings.transport_security = _http_transport_security(args.host)
        app = mcp.streamable_http_app()
        if SERVICE_NAME == "travel-mcp":
            app.router.routes.insert(0, InstallPageRedirectRoute(mcp.settings.streamable_http_path))
        uvicorn.run(app, host=args.host, port=args.port, log_level=mcp.settings.log_level.lower())
        return
    mcp.run()


if __name__ == "__main__":
    main()
