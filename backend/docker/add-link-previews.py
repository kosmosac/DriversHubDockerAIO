#!/usr/bin/env python3
from pathlib import Path


path = Path("src/external_plugins/client-config.py")
source = path.read_text(encoding="utf-8")

if "async def get_link_preview(" in source:
    print("Link preview endpoint already present; no backend changes required.")
    raise SystemExit(0)

import_marker = "import uuid\nfrom urllib.parse import urlparse\n"
response_marker = "from fastapi.responses import JSONResponse\n"
if source.count(import_marker) != 1 or source.count(response_marker) != 1:
    raise RuntimeError("Unsupported client-config imports.")

source = source.replace(
    import_marker,
    "import html\nimport re\nimport uuid\nfrom datetime import datetime, timezone\nfrom urllib.parse import urlparse\n",
)
source = source.replace(
    response_marker,
    "from fastapi.responses import HTMLResponse, JSONResponse\n",
)

marker = "\ndef init(config: dict, print_log: bool = False):"
if source.count(marker) != 1:
    raise RuntimeError("Unsupported client-config plugin structure.")

addition = r'''

def _preview_number(value, language):
    formatted = f"{round(float(value or 0)):,}"
    return formatted.replace(",", ".") if language == "de" else formatted


def _preview_tags(title, description, page_url, site_name, image_url):
    esc = lambda value: html.escape(str(value), quote=True)
    tags = [
        f"<title>{esc(title)}</title>",
        f'<meta name="description" content="{esc(description)}">',
        f'<meta property="og:title" content="{esc(title)}">',
        f'<meta property="og:description" content="{esc(description)}">',
        f'<meta property="og:type" content="website">',
        f'<meta property="og:url" content="{esc(page_url)}">',
        f'<meta property="og:site_name" content="{esc(site_name)}">',
        f'<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{esc(title)}">',
        f'<meta name="twitter:description" content="{esc(description)}">',
    ]
    if image_url:
        tags.extend([
            f'<meta property="og:image" content="{esc(image_url)}">',
            f'<meta property="og:image:alt" content="{esc(site_name)}">',
            f'<meta name="twitter:image" content="{esc(image_url)}">',
        ])
    return "-->\n" + "\n".join(tags) + "\n<!--"


async def get_link_preview(request: Request, response: Response, preview_path: str = ""):
    app = request.app
    dhrid = request.state.dhrid
    await app.db.new_conn(dhrid, db_name=app.config.db_name)

    raw_config = app.redis.get("client-config:meta")
    if raw_config is None:
        await app.db.execute(dhrid, "SELECT sval FROM settings WHERE skey = 'client-config/meta'")
        rows = await app.db.fetchall(dhrid)
        raw_config = rows[0][0] if rows else "{}"
    client_config = json.loads(raw_config)

    language = str(getattr(app.config, "language", "en") or "en").lower().split("-")[0]
    site_name = str(client_config.get("name") or app.config.name or "Drivers Hub")
    frontend = urlparse(app.config.frontend_urls.member)
    frontend_origin = f"{frontend.scheme or 'https'}://{frontend.netloc}"
    route_path = "/" + str(preview_path or "").lstrip("/")
    page_url = frontend_origin + route_path

    if language == "de":
        title = f"{site_name} Drivers Hub"
        description = f"Aufträge, Statistiken, Events und weitere Informationen der {site_name}."
    else:
        title = f"{site_name} Drivers Hub"
        description = f"Jobs, statistics, events and more from {site_name}."

    await app.db.execute(dhrid, "SELECT akey FROM ext_assets WHERE akey IN ('client-config/banner','client-config/logo') AND aval != ''")
    assets = {row[0] for row in await app.db.fetchall(dhrid)}
    asset = "banner" if "client-config/banner" in assets else "logo" if "client-config/logo" in assets else None
    image_url = ""
    if asset:
        key = client_config.get(f"{asset}_key", "")
        image_url = f"https://{app.config.domain}{app.config.prefix}/client/assets/{asset}"
        if key:
            image_url += f"?key={key}"

    if route_path.rstrip("/") == "/ext/wrapped":
        title = f"{site_name} Wrapped"
        description = f"Der Jahresrückblick der {site_name}." if language == "de" else f"The annual review of {site_name}."

    shared = re.fullmatch(r"/ext/wrapped/shared/([0-9a-fA-F-]{36})/?", route_path)
    if shared and "wrapped" in getattr(app, "loaded_external_plugins", []):
        token = convertQuotation(shared.group(1))
        try:
            await app.db.execute(dhrid, f"SELECT s.userid,u.name FROM wrapped_share s JOIN user u ON u.userid=s.userid WHERE s.token='{token}' AND s.enabled=1")
            owner = await app.db.fetchone(dhrid)
            if owner:
                now = datetime.now(timezone.utc)
                max_year = now.year if now.month == 12 else now.year - 1
                await app.db.execute(dhrid, f"SELECT year,payload FROM wrapped_snapshot WHERE scope='driver' AND userid={owner[0]} AND year<={max_year} ORDER BY year DESC LIMIT 1")
                snapshot = await app.db.fetchone(dhrid)
                if snapshot:
                    payload = json.loads(decompress(snapshot[1]))
                    totals = payload.get("totals", {})
                    driver = str(payload.get("profile", {}).get("name") or owner[1] or "Driver")
                    year = int(snapshot[0])
                    if language == "de":
                        title = f"Fahrerjahr {year} von {driver}"
                        description = f"{_preview_number(totals.get('distance'), language)} km · {_preview_number(totals.get('jobs'), language)} Aufträge · {site_name}"
                    else:
                        title = f"{driver}'s driving year {year}"
                        description = f"{_preview_number(totals.get('distance'), language)} km · {_preview_number(totals.get('jobs'), language)} jobs · {site_name}"
        except Exception:
            # Missing or not-yet-initialized Wrapped tables fall back to the
            # generic VTC preview without breaking the Hub document.
            pass

    response.headers["Cache-Control"] = "public, max-age=300"
    return HTMLResponse(_preview_tags(title, description, page_url, site_name, image_url), headers=response.headers)
'''

source = source.replace(marker, addition + marker)

route_marker = '        APIRoute("/client/config/global", get_client_global_config, methods=["GET"], response_class=JSONResponse),\n'
if source.count(route_marker) != 1:
    raise RuntimeError("Unable to locate client-config routes.")
source = source.replace(
    route_marker,
    route_marker + '        APIRoute("/client/link-preview/{preview_path:path}", get_link_preview, methods=["GET"], response_class=HTMLResponse),\n',
)

path.write_text(source, encoding="utf-8")
print("Added server-rendered link preview metadata.")
