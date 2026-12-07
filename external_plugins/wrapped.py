"""Precomputed annual Drivers Hub summaries for the AIO frontend."""

import asyncio
import json
import time
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import Header, Request, Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from functions import auth, compress, convertQuotation, decompress, genrid, nfloat, nint


SCHEMA_VERSION = 1
CHUNK_SIZE = 500
SCHEDULE_HOUR_UTC = 0
SCHEDULE_MINUTE_UTC = 15


def _blank_stats():
    return {
        "totals": {"jobs": 0, "delivered": 0, "cancelled": 0, "distance": 0.0, "fuel": 0.0, "driving_time": 0, "cargo_mass": 0},
        "active_days": {},
        "monthly": [{"jobs": 0, "distance": 0.0, "driving_time": 0} for _ in range(12)],
        "cargo": {}, "source_cities": {}, "destination_cities": {}, "vehicles": {}, "games": {}, "job_types": {},
        "longest_job": None,
    }


def _counter_add(mapping, name, value=1, total=0):
    name = str(name or "N/A").strip() or "N/A"
    current = mapping.setdefault(name, {"count": 0, "value": 0})
    current["count"] += value
    current["value"] += total


def _top(mapping, limit=5):
    return [
        {"name": name, "count": values["count"], "value": values["value"]}
        for name, values in sorted(mapping.items(), key=lambda item: (-item[1]["count"], -item[1]["value"], item[0].lower()))[:limit]
    ]


def _job_details(raw, cargo_name):
    try:
        job = json.loads(decompress(raw)).get("data", {}).get("object", {})
    except Exception:
        job = {}
    if not isinstance(job, dict):
        job = {}
    if isinstance(job.get("bus"), dict) or str(cargo_name or "").startswith("Coach:"):
        job_type, vehicle = "coach", job.get("bus") or job.get("truck") or {}
    elif isinstance(job.get("car"), dict) or str(cargo_name or "").startswith("Car:"):
        job_type, vehicle = "car", job.get("car") or job.get("truck") or {}
    else:
        job_type, vehicle = "truck", job.get("truck") or {}
    brand = vehicle.get("brand", {}) if isinstance(vehicle, dict) else {}
    brand_name = brand.get("name") if isinstance(brand, dict) else None
    vehicle_name = " ".join(str(value).strip() for value in (brand_name, vehicle.get("name") if isinstance(vehicle, dict) else None) if value).strip() or "N/A"
    duration = max(0, nint(job.get("time_spent")))
    return job_type, vehicle_name, duration


def _add_job(stats, row):
    (logid, _userid, raw, timestamp, delivered, fuel, distance, unit, source_city, destination_city, cargo_name, cargo_mass) = row
    job_type, vehicle, duration = _job_details(raw, cargo_name)
    distance, fuel, cargo_mass = max(0.0, nfloat(distance)), max(0.0, nfloat(fuel)), max(0, nint(cargo_mass))
    delivered = bool(delivered)
    date = datetime.fromtimestamp(nint(timestamp), tz=timezone.utc)
    totals = stats["totals"]
    totals["jobs"] += 1
    totals["delivered" if delivered else "cancelled"] += 1
    totals["distance"] += distance
    totals["fuel"] += fuel
    totals["driving_time"] += duration
    if delivered:
        totals["cargo_mass"] += cargo_mass
    stats["active_days"][date.strftime("%Y-%m-%d")] = 1
    month = stats["monthly"][date.month - 1]
    month["jobs"] += 1
    month["distance"] += distance
    month["driving_time"] += duration
    _counter_add(stats["games"], "ETS2" if nint(unit) == 1 else "ATS")
    _counter_add(stats["job_types"], job_type, total=distance)
    _counter_add(stats["vehicles"], vehicle, total=distance)
    if delivered:
        _counter_add(stats["cargo"], cargo_name, total=cargo_mass)
        _counter_add(stats["source_cities"], source_city)
        _counter_add(stats["destination_cities"], destination_city)
        longest = stats["longest_job"]
        if longest is None or distance > longest["distance"]:
            stats["longest_job"] = {"logid": logid, "distance": distance, "cargo": cargo_name, "source_city": source_city, "destination_city": destination_city, "timestamp": timestamp}


def _finish(stats):
    totals = stats["totals"]
    totals["distance"] = round(totals["distance"], 2)
    totals["fuel"] = round(totals["fuel"], 2)
    totals["active_days"] = len(stats.pop("active_days"))
    for month in stats["monthly"]:
        month["distance"] = round(month["distance"], 2)
    for key in ("cargo", "source_cities", "destination_cities", "vehicles", "games", "job_types"):
        stats[key] = _top(stats[key], 5 if key not in ("games", "job_types") else 10)
    return stats


async def _open(app, dhrid):
    await app.db.new_conn(dhrid, extra_time=10, db_name=app.config.db_name)


async def _init_schema(app):
    dhrid = genrid()
    try:
        await _open(app, dhrid)
        await app.db.execute(dhrid, "CREATE TABLE IF NOT EXISTS wrapped_schema (version INT PRIMARY KEY)")
        await app.db.execute(dhrid, "CREATE TABLE IF NOT EXISTS wrapped_snapshot (scope VARCHAR(16) NOT NULL, userid INT NOT NULL, year INT NOT NULL, payload LONGTEXT NOT NULL, source_max_logid BIGINT NOT NULL, generated_at BIGINT NOT NULL, PRIMARY KEY (scope, userid, year))")
        await app.db.execute(dhrid, "CREATE TABLE IF NOT EXISTS wrapped_share (userid INT PRIMARY KEY, token CHAR(36) NOT NULL UNIQUE, enabled TINYINT NOT NULL DEFAULT 0)")
        await app.db.execute(dhrid, "CREATE TABLE IF NOT EXISTS wrapped_generation (year INT PRIMARY KEY, status VARCHAR(16) NOT NULL, last_logid BIGINT NOT NULL DEFAULT 0, state LONGTEXT, updated_at BIGINT NOT NULL, error TEXT)")
        await app.db.execute(dhrid, f"INSERT IGNORE INTO wrapped_schema VALUES ({SCHEMA_VERSION})")
        await app.db.commit(dhrid)
    finally:
        await app.db.close_conn(dhrid)


async def startup(app):
    await _init_schema(app)
    app.state.wrapped_scheduler = asyncio.create_task(_scheduler(app))


def _year_visible(year, now=None):
    now = now or datetime.now(timezone.utc)
    return year < now.year or (year == now.year and now.month == 12)


def _next_schedule_delay():
    now = datetime.now(timezone.utc)
    scheduled = now.replace(hour=SCHEDULE_HOUR_UTC, minute=SCHEDULE_MINUTE_UTC, second=0, microsecond=0)
    if scheduled <= now:
        scheduled += timedelta(days=1)
    return max(1, (scheduled - now).total_seconds())


async def _scheduler_cycle(app):
    dhrid = genrid()
    try:
        await _open(app, dhrid)
        await app.db.execute(dhrid, "SELECT MIN(timestamp) FROM dlog WHERE logid>=0")
        row = await app.db.fetchone(dhrid)
        if not row or not row[0]:
            return
        first_year = datetime.fromtimestamp(nint(row[0]), tz=timezone.utc).year
        now = datetime.now(timezone.utc)
        last_year = now.year if now.month == 12 else now.year - 1
        await app.db.execute(dhrid, "SELECT year,generated_at FROM wrapped_snapshot WHERE scope='company' AND userid=-1")
        snapshots = {nint(item[0]): nint(item[1]) for item in await app.db.fetchall(dhrid)}
    finally:
        await app.db.close_conn(dhrid)

    today = int(now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    for year in range(first_year, last_year + 1):
        generated_at = snapshots.get(year, 0)
        final_boundary = int(datetime(year + 1, 1, 1, tzinfo=timezone.utc).timestamp())
        finalization_ready = int(now.timestamp()) >= final_boundary + 86400
        due = (
            (not generated_at and (year == now.year or finalization_ready))
            or (year == now.year and generated_at < today)
            or (year < now.year and generated_at < final_boundary and finalization_ready)
        )
        if due:
            # Every backend worker runs this scheduler. If another worker owns
            # the first due year, it also owns this cycle; do not fan out over
            # later years in parallel.
            if not await _generate(app, year):
                return


async def _scheduler(app):
    await asyncio.sleep(5)
    while True:
        try:
            await _scheduler_cycle(app)
        except asyncio.CancelledError:
            raise
        except Exception:
            pass
        await asyncio.sleep(_next_schedule_delay())


async def _load_generation(app, dhrid, year):
    await app.db.execute(dhrid, f"SELECT status, last_logid, state, updated_at FROM wrapped_generation WHERE year = {year}")
    row = await app.db.fetchone(dhrid)
    if row and row[2]:
        try:
            return row[0], nint(row[1]), json.loads(decompress(row[2])), nint(row[3])
        except Exception:
            pass
    return None, 0, {"company": _blank_stats(), "drivers": {}}, 0


async def _save_generation(app, dhrid, year, status, last_logid, state, error=""):
    encoded = convertQuotation(compress(json.dumps(state, separators=(",", ":")))) if state is not None else ""
    await app.db.execute(dhrid, f"REPLACE INTO wrapped_generation(year,status,last_logid,state,updated_at,error) VALUES ({year},'{status}',{last_logid},'{encoded}',{int(time.time())},'{convertQuotation(error)}')")
    await app.db.commit(dhrid)


async def _publish(app, year, last_logid, company_payload, driver_payloads):
    dhrid = genrid()
    try:
        await _open(app, dhrid)
        await app.db.execute(dhrid, f"DELETE FROM wrapped_snapshot WHERE year={year}")
        now = int(time.time())
        company_json = convertQuotation(compress(json.dumps(company_payload, separators=(",", ":"))))
        await app.db.execute(dhrid, f"INSERT INTO wrapped_snapshot VALUES ('company',-1,{year},'{company_json}',{last_logid},{now})")
        for userid, payload in driver_payloads.items():
            encoded = convertQuotation(compress(json.dumps(payload, separators=(",", ":"))))
            await app.db.execute(dhrid, f"INSERT INTO wrapped_snapshot VALUES ('driver',{nint(userid)},{year},'{encoded}',{last_logid},{now})")
        await app.db.commit(dhrid)
    finally:
        await app.db.close_conn(dhrid)


async def _generate(app, year):
    dhrid = genrid()
    last_logid, state = 0, None
    locked = False
    succeeded = False
    try:
        await _open(app, dhrid)
        lock_name = convertQuotation(f"wrapped:{app.config.abbr}:{year}")
        await app.db.execute(dhrid, f"SELECT GET_LOCK('{lock_name}',0)")
        lock = await app.db.fetchone(dhrid)
        if not lock or lock[0] != 1:
            return False
        locked = True
        _status, last_logid, state, _updated = await _load_generation(app, dhrid, year)
        await _save_generation(app, dhrid, year, "running", last_logid, state)
        start = int(datetime(year, 1, 1, tzinfo=timezone.utc).timestamp())
        end = int(datetime(year + 1, 1, 1, tzinfo=timezone.utc).timestamp())
        while True:
            await app.db.execute(dhrid, f"SELECT d.logid,d.userid,d.data,d.timestamp,d.isdelivered,d.fuel,d.distance,d.unit,m.source_city,m.destination_city,m.cargo_name,m.cargo_mass FROM dlog d LEFT JOIN dlog_meta m ON m.logid=d.logid WHERE d.logid>{last_logid} AND d.logid>=0 AND d.timestamp>={start} AND d.timestamp<{end} ORDER BY d.logid ASC LIMIT {CHUNK_SIZE}")
            rows = await app.db.fetchall(dhrid)
            if not rows:
                break
            for row in rows:
                userid = nint(row[1])
                if userid >= 0:
                    driver = state["drivers"].setdefault(str(userid), _blank_stats())
                    _add_job(driver, row)
                _add_job(state["company"], row)
                last_logid = max(last_logid, nint(row[0]))
            await _save_generation(app, dhrid, year, "running", last_logid, state)
            await asyncio.sleep(0.05)

        await app.db.execute(dhrid, "SELECT userid,name,avatar FROM user WHERE userid>=0")
        profiles = {str(row[0]): {"userid": row[0], "name": row[1], "avatar": row[2]} for row in await app.db.fetchall(dhrid)}
        finished_drivers = {}
        for userid, stats in state["drivers"].items():
            payload = {"scope": "driver", "year": year, "profile": profiles.get(userid, {"userid": nint(userid), "name": "Unknown", "avatar": ""}), **_finish(stats)}
            finished_drivers[userid] = payload
        company = _finish(state["company"])
        company["top_drivers"] = [
            {**profiles.get(userid, {"userid": nint(userid), "name": "Unknown", "avatar": ""}), "jobs": payload["totals"]["jobs"], "distance": payload["totals"]["distance"]}
            for userid, payload in sorted(finished_drivers.items(), key=lambda item: (-item[1]["totals"]["distance"], -item[1]["totals"]["jobs"]))[:5]
        ]
        company_payload = {"scope": "company", "year": year, "company": app.config.name, **company}

        # Aggregates have been finalized and are no longer resumable in their
        # working representation. A publication failure therefore rebuilds.
        state, last_processed_logid = None, last_logid
        last_logid = 0
        if company_payload["totals"]["jobs"]:
            await _publish(app, year, last_processed_logid, company_payload, finished_drivers)
        await _save_generation(app, dhrid, year, "complete", last_processed_logid, None)
        succeeded = True
    except Exception as exc:
        try:
            await _save_generation(app, dhrid, year, "failed", last_logid, state, str(exc))
        except Exception:
            pass
    finally:
        if locked:
            try:
                await app.db.execute(dhrid, f"SELECT RELEASE_LOCK('{lock_name}')")
            except Exception:
                pass
        await app.db.close_conn(dhrid)
    return succeeded


async def _authorize(request, authorization, response):
    await _open(request.app, request.state.dhrid)
    result = await auth(authorization, request)
    if result["error"]:
        response.status_code = result.pop("code")
        return None, result
    return result, None


def _member_userid(authorization, response):
    userid = authorization.get("userid")
    if userid in [None, -1]:
        response.status_code = 403
        return None
    return nint(userid)


async def _snapshot(app, dhrid, scope, userid, year):
    if not _year_visible(year):
        return None
    await app.db.execute(dhrid, f"SELECT payload,generated_at FROM wrapped_snapshot WHERE scope='{scope}' AND userid={userid} AND year={year}")
    row = await app.db.fetchone(dhrid)
    if not row:
        return None
    payload = json.loads(decompress(row[0]))
    payload["generated_at"] = row[1]
    payload["final"] = year < datetime.now(timezone.utc).year and row[1] >= int(datetime(year + 1, 1, 1, tzinfo=timezone.utc).timestamp())
    return payload


async def get_years(request: Request, response: Response, authorization: str = Header(None)):
    au, error = await _authorize(request, authorization, response)
    if error:
        return error
    userid = _member_userid(au, response)
    if userid is None:
        return {"error": "A personal Wrapped is only available to members."}
    await request.app.db.execute(request.state.dhrid, f"SELECT year FROM wrapped_snapshot WHERE scope='driver' AND userid={userid} ORDER BY year DESC")
    years = [row[0] for row in await request.app.db.fetchall(request.state.dhrid) if _year_visible(nint(row[0]))]
    return {"years": years}


async def get_driver(request: Request, response: Response, year: int, authorization: str = Header(None)):
    au, error = await _authorize(request, authorization, response)
    if error:
        return error
    userid = _member_userid(au, response)
    if userid is None:
        return {"error": "A personal Wrapped is only available to members."}
    payload = await _snapshot(request.app, request.state.dhrid, "driver", userid, year)
    if payload is None:
        response.status_code = 404
        return {"error": "Wrapped snapshot not found."}
    return payload


async def get_company_years(request: Request):
    await _open(request.app, request.state.dhrid)
    await request.app.db.execute(request.state.dhrid, "SELECT year FROM wrapped_snapshot WHERE scope='company' AND userid=-1 ORDER BY year DESC")
    return {"years": [row[0] for row in await request.app.db.fetchall(request.state.dhrid) if _year_visible(nint(row[0]))]}


async def get_company(request: Request, response: Response, year: int, authorization: str = Header(None)):
    await _open(request.app, request.state.dhrid)
    payload = await _snapshot(request.app, request.state.dhrid, "company", -1, year)
    if payload is None:
        response.status_code = 404
        return {"error": "Wrapped snapshot not found."}
    if request.app.config.privacy:
        au = await auth(authorization, request, check_member=False)
        if au["error"]:
            payload["top_drivers"] = []
            return payload
    longest_job = payload.get("longest_job")
    if isinstance(longest_job, dict) and nint(longest_job.get("logid")) >= 0:
        await request.app.db.execute(request.state.dhrid, f"SELECT d.userid,u.name,u.avatar FROM dlog d LEFT JOIN user u ON u.userid=d.userid WHERE d.logid={nint(longest_job['logid'])} LIMIT 1")
        longest_driver = await request.app.db.fetchone(request.state.dhrid)
        if longest_driver:
            longest_job["driver"] = {
                "userid": nint(longest_driver[0]),
                "name": longest_driver[1] or "",
                "avatar": longest_driver[2] or "",
                "unavailable": longest_driver[1] is None,
            }
    driver_ids = [nint(driver.get("userid")) for driver in payload.get("top_drivers", []) if nint(driver.get("userid")) >= 0]
    if driver_ids:
        await request.app.db.execute(request.state.dhrid, f"SELECT userid,name,avatar FROM user WHERE userid IN ({','.join(str(value) for value in driver_ids)})")
        profiles = {row[0]: {"name": row[1], "avatar": row[2]} for row in await request.app.db.fetchall(request.state.dhrid)}
        payload["top_drivers"] = [
            {**driver, **profiles.get(driver["userid"], {"name": "", "avatar": ""}), "unavailable": driver["userid"] not in profiles}
            for driver in payload["top_drivers"]
        ]
    return payload


async def get_share(request: Request, response: Response, authorization: str = Header(None)):
    au, error = await _authorize(request, authorization, response)
    if error:
        return error
    userid = _member_userid(au, response)
    if userid is None:
        return {"error": "A personal Wrapped is only available to members."}
    await request.app.db.execute(request.state.dhrid, f"SELECT token,enabled FROM wrapped_share WHERE userid={userid}")
    row = await request.app.db.fetchone(request.state.dhrid)
    return {"public": bool(row and row[1]), "token": row[0] if row and row[1] else None}


async def patch_share(request: Request, response: Response, authorization: str = Header(None)):
    au, error = await _authorize(request, authorization, response)
    if error:
        return error
    userid = _member_userid(au, response)
    if userid is None:
        return {"error": "A personal Wrapped is only available to members."}
    data = await request.json()
    enabled = 1 if data.get("public") is True else 0
    await request.app.db.execute(request.state.dhrid, f"SELECT token FROM wrapped_share WHERE userid={userid}")
    row = await request.app.db.fetchone(request.state.dhrid)
    token = row[0] if row else str(uuid.uuid4())
    await request.app.db.execute(request.state.dhrid, f"REPLACE INTO wrapped_share VALUES ({userid},'{token}',{enabled})")
    await request.app.db.commit(request.state.dhrid)
    return {"public": bool(enabled), "token": token if enabled else None}


async def get_public_years(request: Request, response: Response, token: str):
    await _open(request.app, request.state.dhrid)
    await request.app.db.execute(request.state.dhrid, f"SELECT s.userid FROM wrapped_share s JOIN user u ON u.userid=s.userid WHERE s.token='{convertQuotation(token)}' AND s.enabled=1")
    row = await request.app.db.fetchone(request.state.dhrid)
    if not row:
        response.status_code = 404
        return {"error": "Shared Wrapped not found."}
    await request.app.db.execute(request.state.dhrid, f"SELECT year FROM wrapped_snapshot WHERE scope='driver' AND userid={row[0]} ORDER BY year DESC")
    return {"years": [value[0] for value in await request.app.db.fetchall(request.state.dhrid) if _year_visible(nint(value[0]))]}


async def get_public(request: Request, response: Response, token: str, year: int):
    await _open(request.app, request.state.dhrid)
    await request.app.db.execute(request.state.dhrid, f"SELECT s.userid FROM wrapped_share s JOIN user u ON u.userid=s.userid WHERE s.token='{convertQuotation(token)}' AND s.enabled=1")
    row = await request.app.db.fetchone(request.state.dhrid)
    payload = await _snapshot(request.app, request.state.dhrid, "driver", row[0], year) if row else None
    if payload is None:
        response.status_code = 404
        return {"error": "Shared Wrapped not found."}
    return payload


def init(config: dict, print_log: bool = False):
    routes = [
        APIRoute("/wrapped/years", get_years, methods=["GET"], response_class=JSONResponse),
        APIRoute("/wrapped/driver/{year}", get_driver, methods=["GET"], response_class=JSONResponse),
        APIRoute("/wrapped/company/years", get_company_years, methods=["GET"], response_class=JSONResponse),
        APIRoute("/wrapped/company/{year}", get_company, methods=["GET"], response_class=JSONResponse),
        APIRoute("/wrapped/share", get_share, methods=["GET"], response_class=JSONResponse),
        APIRoute("/wrapped/share", patch_share, methods=["PATCH"], response_class=JSONResponse),
        APIRoute("/wrapped/shared/{token}/years", get_public_years, methods=["GET"], response_class=JSONResponse),
        APIRoute("/wrapped/shared/{token}/{year}", get_public, methods=["GET"], response_class=JSONResponse),
    ]
    return (True, routes, {"wrapped_scheduler": None}, {"startup": startup})
