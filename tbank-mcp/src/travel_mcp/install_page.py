"""The Travel MCP landing page and browser redirect."""
from pathlib import Path

from starlette.datastructures import Headers, URL
from starlette.requests import Request
from starlette.responses import FileResponse, RedirectResponse
from starlette.routing import Match, Route
from starlette.types import Scope


INSTALL_PAGE_HOST = "travel-mcp.ru"
_INSTALL_PAGE = Path(__file__).with_name("static") / "install.html"


def _accepts_html(headers: Headers) -> bool:
    accepts_html = False
    for header in headers.getlist("accept"):
        for entry in header.lower().split(","):
            media_type, *parameters = (part.strip() for part in entry.split(";"))
            if media_type == "text/event-stream":
                return False
            if media_type == "text/html":
                quality = next((part[2:] for part in parameters if part.startswith("q=")), "1")
                try:
                    accepts_html |= 0 < float(quality) <= 1
                except ValueError:
                    continue
    return accepts_html


def install_page() -> FileResponse:
    return FileResponse(_INSTALL_PAGE, media_type="text/html", headers={"Cache-Control": "no-cache"})


async def _redirect_to_install_page(_request: Request) -> RedirectResponse:
    return RedirectResponse(
        "/", status_code=302, headers={"Vary": "Accept", "Cache-Control": "no-store"}
    )


class InstallPageRedirectRoute(Route):
    def __init__(self, path: str) -> None:
        super().__init__(path, _redirect_to_install_page, methods=["GET"], include_in_schema=False)

    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        match, child_scope = super().matches(scope)
        if (
            match is Match.FULL
            and URL(scope=scope).hostname == INSTALL_PAGE_HOST
            and _accepts_html(Headers(scope=scope))
        ):
            return match, child_scope
        return Match.NONE, {}
