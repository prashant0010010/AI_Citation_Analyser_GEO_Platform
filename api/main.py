"""Authenticated REST API for n8n and other automation.

Run with:  uvicorn api.main:app --host 0.0.0.0 --port $PORT
Authentication: send  Authorization: Bearer <GEO_API_KEY>  (or the X-API-Key header).
The API shares the database and the services with the Streamlit application.
"""
from __future__ import annotations

import hmac
from contextlib import asynccontextmanager
import logging
import time
import uuid
from collections import defaultdict, deque
from typing import Optional

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from config.settings import setup_logging
from geo import __version__, discovery, services
from geo.config import get_geo_settings
from geo.db import repo
from geo.db.session import DatabaseError, database_info, init_db
from geo.providers import REGISTRY, provider_statuses
from geo.util import iso
from geo.validation import REPORT_KINDS, ValidationError

setup_logging(False)
log = logging.getLogger("geo.api")

RATE_LIMIT_PER_MIN = 120
_hits: dict[str, deque] = defaultdict(deque)
_fail: dict[str, deque] = defaultdict(deque)


# ------------------------------------------------------------------ models
class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CollectIn(_In):
    providers: Optional[list[str]] = Field(None, max_length=10)
    prompt_ids: Optional[list[int]] = Field(None, max_length=200)
    use_web_search: Optional[bool] = None
    wait: bool = False


class AnalyzeIn(_In):
    collect_first: bool = False
    providers: Optional[list[str]] = Field(None, max_length=10)
    use_discovery: bool = False
    target_url: str = Field("", max_length=600)
    target_pasted: str = Field("", max_length=200_000)
    query: str = Field("", max_length=600)
    use_ai: bool = False
    wait: bool = False


class ReportIn(_In):
    kind: str = "on_demand"


class DiscoverIn(_In):
    query: str = Field(..., min_length=2, max_length=300)
    provider: Optional[str] = Field(None, max_length=20)
    count: int = Field(10, ge=1, le=20)


# ------------------------------------------------------------------ security
def _client(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown"))[:64]


def require_key(request: Request, authorization: Optional[str] = Header(None), x_api_key: Optional[str] = Header(None)) -> None:
    expected = get_geo_settings().api_key
    if not expected or len(expected) < 16:
        raise HTTPException(503, "The API is disabled. Set GEO_API_KEY (at least 16 characters) on the server.")
    ip, now = _client(request), time.time()
    f = _fail[ip]
    while f and now - f[0] > 300:
        f.popleft()
    if len(f) >= 10:
        raise HTTPException(429, "Too many failed authentication attempts. Try again in a few minutes.")
    supplied = x_api_key or (authorization[7:].strip() if authorization and authorization.lower().startswith("bearer ") else "")
    if not supplied or not hmac.compare_digest(supplied.encode(), expected.encode()):
        f.append(now)
        raise HTTPException(401, "Invalid or missing API key.")
    h = _hits[ip]
    while h and now - h[0] > 60:
        h.popleft()
    if len(h) >= RATE_LIMIT_PER_MIN:
        raise HTTPException(429, "Rate limit exceeded.")
    h.append(now)


# ------------------------------------------------------------------ app
def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            init_db()
            n = repo.fail_stale_runs(90)
            if n:
                log.warning("Marked %d interrupted runs as failed", n)
        except DatabaseError as exc:
            log.error("Database not ready: %s", exc)
        yield

    app = FastAPI(title="GEO Monitoring API", version=__version__, lifespan=lifespan,
                  description="Automation API for the AI Citation Analyser and GEO Monitoring Platform.")
    s = get_geo_settings()
    if s.api_cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in s.api_cors_origins.split(",") if o.strip()],
                           allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type", "X-API-Key"])

    @app.middleware("http")
    async def _log(request: Request, call_next):
        rid = uuid.uuid4().hex[:10]
        request.state.rid = rid
        t0 = time.time()
        try:
            resp = await call_next(request)
        except Exception:
            log.exception("Unhandled error rid=%s %s %s", rid, request.method, request.url.path)
            return JSONResponse({"error": "Internal server error.", "request_id": rid}, status_code=500)
        log.info("rid=%s %s %s -> %s in %dms", rid, request.method, request.url.path, resp.status_code, (time.time() - t0) * 1000)
        resp.headers["X-Request-ID"] = rid
        return resp

    @app.exception_handler(HTTPException)
    async def _http(request: Request, exc: HTTPException):
        return JSONResponse({"error": exc.detail, "request_id": getattr(request.state, "rid", "")}, status_code=exc.status_code)

    @app.exception_handler(services.ServiceError)
    async def _svc(request: Request, exc: services.ServiceError):
        return JSONResponse({"error": str(exc), "request_id": getattr(request.state, "rid", "")}, status_code=exc.status)

    @app.exception_handler(ValidationError)
    async def _val(request: Request, exc: ValidationError):
        return JSONResponse({"error": str(exc), "request_id": getattr(request.state, "rid", "")}, status_code=422)

    @app.exception_handler(LookupError)
    async def _nf(request: Request, exc: LookupError):
        return JSONResponse({"error": str(exc), "request_id": getattr(request.state, "rid", "")}, status_code=404)

    @app.exception_handler(DatabaseError)
    async def _db(request: Request, exc: DatabaseError):
        return JSONResponse({"error": str(exc), "request_id": getattr(request.state, "rid", "")}, status_code=503)

    from fastapi.exceptions import RequestValidationError

    @app.exception_handler(RequestValidationError)
    async def _req(request: Request, exc: RequestValidationError):
        msgs = [f"{'.'.join(str(x) for x in e['loc'][1:])}: {e['msg']}" for e in exc.errors()][:5]
        return JSONResponse({"error": "Invalid request: " + "; ".join(msgs), "request_id": getattr(request.state, "rid", "")}, status_code=422)

    # ---------------------------------------------------------------- public
    @app.get("/health")
    def health():
        info = database_info()
        return {"status": "ok" if info["ok"] else "degraded", "version": __version__, "database": {"ok": info["ok"], "persistent": info.get("persistent", False)},
                "api_enabled": bool(s.api_key and len(s.api_key) >= 16)}

    # ---------------------------------------------------------------- authenticated
    def _project_or_404(pid: int) -> dict:
        p = repo.get_project(pid)
        if not p:
            raise HTTPException(404, "Project not found.")
        return p

    def _run_view(r: dict) -> dict:
        return {"run_id": r["id"], "project_id": r["project_id"], "kind": r["kind"], "status": r["status"], "trigger": r["trigger"],
                "progress": r["progress"], "started_at": iso(r["started_at"]), "finished_at": iso(r["finished_at"]), "summary": r["summary"], "error": r["error"],
                "done": r["status"] != "running"}

    @app.get("/v1/providers", dependencies=[Depends(require_key)])
    def providers():
        return {"providers": provider_statuses(), "search": get_geo_settings().search_configured()}

    @app.get("/v1/projects", dependencies=[Depends(require_key)])
    def projects():
        return {"projects": [{"id": p["id"], "name": p["name"], "brand": p["brand"], "website": p["website"], "prompt_count": p["prompt_count"],
                              "competitor_count": p["competitor_count"], "last_run_at": iso(p["last_run_at"])} for p in repo.list_projects()]}

    @app.get("/v1/projects/{pid}", dependencies=[Depends(require_key)])
    def project(pid: int):
        p = _project_or_404(pid)
        return {k: (iso(v) if k in ("created_at", "updated_at") else v) for k, v in {**p, "prompts": [{"id": x["id"], "text": x["text"], "active": x["active"]} for x in p["prompts"]],
                                                                                   "competitors": [{"id": c["id"], "name": c["name"], "domain": c["domain"]} for c in p["competitors"]]}.items()}

    def _bg_collect(plan: dict) -> None:
        try:
            services.execute_collection(plan)
        except Exception:
            log.exception("Background collection failed")

    @app.post("/v1/projects/{pid}/collect", dependencies=[Depends(require_key)], status_code=202)
    def collect(pid: int, body: CollectIn, bg: BackgroundTasks):
        _project_or_404(pid)
        busy = repo.running_run(pid, "collection")
        if busy:
            return JSONResponse({"error": "A collection is already running for this project.", "run_id": busy["id"], "status": "running"}, status_code=409)
        plan = services.prepare_collection(pid, body.providers, body.prompt_ids, "api", body.use_web_search)
        if body.wait:
            res = services.execute_collection(plan)
            return JSONResponse(_run_view(repo.get_run(res["run_id"])), status_code=200)
        bg.add_task(_bg_collect, plan)
        return {"run_id": plan["run_id"], "status": "running", "poll": f"/v1/runs/{plan['run_id']}"}

    def _bg_analyze(pid: int, run_id: int, body: AnalyzeIn) -> None:
        try:
            services.run_full_analysis(pid, body.collect_first, body.providers, body.use_discovery, body.target_url, body.target_pasted,
                                       body.query, "api", body.use_ai, run_id=run_id)
        except services.ServiceError:
            pass  # the failure is stored on the run
        except Exception:
            log.exception("Background analysis failed")

    @app.post("/v1/projects/{pid}/analyze", dependencies=[Depends(require_key)], status_code=202)
    def analyze(pid: int, body: AnalyzeIn, bg: BackgroundTasks):
        _project_or_404(pid)
        busy = repo.running_run(pid, "full_analysis")
        if busy:
            return JSONResponse({"error": "An analysis is already running for this project.", "run_id": busy["id"], "status": "running"}, status_code=409)
        if body.providers:
            bad = [p for p in body.providers if p not in REGISTRY]
            if bad:
                raise HTTPException(422, f"Unknown provider: {', '.join(bad)}.")
        if body.wait:
            res = services.run_full_analysis(pid, body.collect_first, body.providers, body.use_discovery, body.target_url, body.target_pasted,
                                             body.query, "api", body.use_ai)
            return JSONResponse(_run_view(repo.get_run(res["run_id"])), status_code=200)
        run_id = repo.create_run(pid, "full_analysis", "api", {"collect_first": body.collect_first, "use_discovery": body.use_discovery})
        bg.add_task(_bg_analyze, pid, run_id, body)
        return {"run_id": run_id, "status": "running", "poll": f"/v1/runs/{run_id}"}

    @app.get("/v1/runs/{run_id}", dependencies=[Depends(require_key)])
    def run(run_id: int):
        r = repo.get_run(run_id)
        if not r:
            raise HTTPException(404, "Run not found.")
        return _run_view(r)

    @app.get("/v1/projects/{pid}/metrics", dependencies=[Depends(require_key)])
    def metrics(pid: int, run_id: Optional[int] = Query(None)):
        _project_or_404(pid)
        snap = services.snapshot(pid, run_id)
        if not snap["metrics"]:
            raise HTTPException(404, "No completed collection run exists for this project yet.")
        return {"run_id": snap["run"]["id"], "run_started_at": iso(snap["run"]["started_at"]), "metrics": snap["metrics"], "by_provider": snap["by_provider"],
                "previous": snap["previous"], "findings": snap["findings"], "actions": snap["actions"]}

    @app.get("/v1/projects/{pid}/history", dependencies=[Depends(require_key)])
    def history(pid: int, scope: str = Query("project", pattern="^(project|provider|prompt|competitor)$"), metric: Optional[str] = Query(None, max_length=50)):
        _project_or_404(pid)
        rows = repo.observations(pid, scope=scope, metric=metric)
        return {"observations": [{"run_id": o["run_id"], "observed_at": iso(o["observed_at"]), "scope": o["scope"], "scope_key": o["scope_key"],
                                  "metric": o["metric"], "value": o["value"]} for o in rows]}

    @app.post("/v1/projects/{pid}/sources/discover", dependencies=[Depends(require_key)])
    def discover(pid: int, body: DiscoverIn):
        _project_or_404(pid)
        try:
            hits = discovery.discover(body.query, body.provider, body.count)
        except discovery.DiscoveryError as exc:
            raise HTTPException(409, str(exc)) from None
        added = repo.save_sources(pid, "search_discovered", hits[0].provider if hits else "", body.query, [h.__dict__ for h in hits])
        return {"found": len(hits), "stored_new": added, "origin": "search_discovered",
                "sources": [{"title": h.title, "url": h.url, "domain": h.domain} for h in hits]}

    @app.post("/v1/projects/{pid}/reports", dependencies=[Depends(require_key)], status_code=201)
    def make_report(pid: int, body: ReportIn):
        if body.kind not in REPORT_KINDS:
            raise HTTPException(422, f"kind must be one of: {', '.join(REPORT_KINDS)}.")
        _project_or_404(pid)
        rec = services.generate_report(pid, body.kind)
        return {"report_id": rec["id"], "filename": rec["filename"], "kind": rec["kind"], "size_bytes": rec["size_bytes"],
                "created_at": iso(rec["created_at"]), "download": f"/v1/reports/{rec['id']}/download"}

    @app.get("/v1/projects/{pid}/reports", dependencies=[Depends(require_key)])
    def reports(pid: int):
        _project_or_404(pid)
        return {"reports": [{"report_id": r["id"], "filename": r["filename"], "kind": r["kind"], "size_bytes": r["size_bytes"], "created_at": iso(r["created_at"]),
                             "download": f"/v1/reports/{r['id']}/download"} for r in repo.list_reports(pid)]}

    @app.get("/v1/reports/{rid}/download", dependencies=[Depends(require_key)])
    def download(rid: int):
        r = repo.get_report(rid)
        if not r:
            raise HTTPException(404, "Report not found.")
        return Response(r["pdf"], media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{r["filename"]}"'})

    return app


app = create_app()
