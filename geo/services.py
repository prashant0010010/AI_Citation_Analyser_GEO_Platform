"""Application services: collection runs, full analysis, snapshots and reports.

Both the Streamlit interface and the FastAPI backend call these functions, so
behaviour is identical wherever a run is started.
"""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Callable, Optional

from geo.config import GeoSettings, get_geo_settings
from geo.db import repo
from geo.monitoring import detect, insights, metrics as mx
from geo.providers import REGISTRY, ProviderError, build_provider
from geo.providers.base import domain_of
from geo.util import utcnow
from geo.validation import ValidationError

log = logging.getLogger("geo.services")
ProgressFn = Callable[[float, str], None]


class ServiceError(Exception):
    """A failure with a message that is safe to show or return from the API."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ------------------------------------------------------------------ helpers
def _subjects(project: dict) -> list[detect.Subject]:
    target_aliases = [a for a in project.get("aliases", []) if " " in a or "." not in a]
    subs = [detect.Subject(name=project["brand"], kind="target", aliases=target_aliases, domain=project.get("website", ""))]
    for c in project.get("competitors", []):
        subs.append(detect.Subject(name=c["name"], kind="competitor", aliases=c.get("aliases", []), domain=c.get("domain", ""), competitor_id=c["id"]))
    return subs


def _target_domains(project: dict) -> list[str]:
    return [a for a in project.get("aliases", []) if "." in a and " " not in a]


def analyse_response(project: dict, resp) -> tuple[list[dict], list[dict]]:
    """Turn a ProviderResponse into citation rows and mention rows."""
    comps = project.get("competitors", [])
    cites = []
    for i, c in enumerate(resp.citations, 1):
        dom = domain_of(c.url, c.domain_hint)
        is_t, comp = detect.classify_citation(c.url, dom, project.get("website", ""), _target_domains(project), comps)
        cites.append({"rank": i, "url": c.url[:2000], "title": c.title[:500], "domain": dom, "is_target": is_t,
                      "is_competitor": bool(comp), "competitor_name": comp})
    mentions = []
    for r in detect.analyse_text(resp.text, _subjects(project)):
        mentions.append({"subject_type": r.subject_type, "subject_name": r.subject_name, "competitor_id": r.competitor_id,
                         "mentioned": r.mentioned, "mention_type": r.mention_type, "count": r.count,
                         "first_position_pct": r.first_position_pct, "list_rank": r.list_rank, "confidence": r.confidence,
                         "reason": r.reason, "evidence": r.evidence})
    return cites, mentions


def reanalyse_stored_answers(project_id: int, run_id: int) -> int:
    """Re-run detection on stored answers, for example after editing aliases. Keeps manual overrides out of scope."""
    project = repo.get_project(project_id)
    if not project:
        raise ServiceError("Project not found.", 404)
    answers = repo.answers_for_runs([run_id])
    from geo.db.session import session_scope
    from geo.db import models as m
    from sqlalchemy import delete

    class _R:  # minimal ProviderResponse stand-in
        def __init__(self, a):
            from geo.providers.base import Citation
            self.text = a["answer_text"]
            self.citations = [Citation(url=c["url"], title=c["title"], domain_hint=c["domain"]) for c in a["citations"]]
    n = 0
    with session_scope() as s:
        for a in answers:
            if a["status"] != "ok":
                continue
            cites, ments = analyse_response(project, _R(a))
            s.execute(delete(m.Citation).where(m.Citation.answer_id == a["id"]))
            s.execute(delete(m.BrandMention).where(m.BrandMention.answer_id == a["id"]))
            for c in cites:
                s.add(m.Citation(answer_id=a["id"], run_id=run_id, project_id=project_id, origin="ai_provider", **c))
            for mm in ments:
                s.add(m.BrandMention(answer_id=a["id"], run_id=run_id, project_id=project_id, **mm))
            n += 1
    _store_observations(project_id, run_id)
    return n


def _competitor_names(project: dict) -> list[str]:
    return [c["name"] for c in project.get("competitors", [])]


def _store_observations(project_id: int, run_id: int) -> dict:
    project = repo.get_project(project_id)
    answers = repo.answers_for_runs([run_id], include_text=False)
    names = _competitor_names(project)
    repo.replace_observations(project_id, run_id, mx.build_observations(answers, names), utcnow())
    return mx.compute(answers, names)


def resolve_providers(project: dict, requested: Optional[list[str]], settings: GeoSettings) -> list[str]:
    wanted = [p.lower() for p in (requested or project.get("providers") or [])] or list(REGISTRY)
    unknown = [p for p in wanted if p not in REGISTRY]
    if unknown:
        raise ServiceError(f"Unknown provider: {', '.join(unknown)}.")
    usable = [p for p in wanted if settings.provider_configured(p)]
    if not usable:
        names = ", ".join(REGISTRY[p].display_name for p in wanted)
        raise ServiceError(f"No API key is configured for the selected providers ({names}). Add keys in Streamlit secrets or environment variables.", 409)
    return usable


# ------------------------------------------------------------------ collection
def prepare_collection(project_id: int, providers: Optional[list[str]] = None, prompt_ids: Optional[list[int]] = None,
                       trigger: str = "manual", use_web_search: Optional[bool] = None, settings: Optional[GeoSettings] = None) -> dict:
    """Validate and create the run record. Returns the plan used by execute_collection."""
    s = settings or get_geo_settings()
    project = repo.get_project(project_id)
    if not project:
        raise ServiceError("Project not found.", 404)
    prompts = [p for p in project["prompts"] if p["active"] and (not prompt_ids or p["id"] in prompt_ids)]
    if not prompts:
        raise ServiceError("This project has no active prompts. Add at least one prompt first.", 409)
    provs = resolve_providers(project, providers, s)
    web = s.use_web_search if use_web_search is None else use_web_search
    params = {"providers": provs, "prompt_ids": [p["id"] for p in prompts], "use_web_search": web,
              "models": {p: s.provider_model(p) for p in provs}}
    run_id = repo.create_run(project_id, "collection", trigger, params)
    return {"run_id": run_id, "project": project, "prompts": prompts, "providers": provs, "web": web, "settings": s}


def execute_collection(plan: dict, progress: Optional[ProgressFn] = None) -> dict:
    run_id, project, prompts, provs, web, s = plan["run_id"], plan["project"], plan["prompts"], plan["providers"], plan["web"], plan["settings"]
    total = len(prompts) * len(provs)
    state = {"done": 0, "ok": 0, "failed": 0}
    lock = threading.Lock()

    def record(provider: str, prompt: dict, resp=None, err: str = "", model: str = "", method: str = "") -> None:
        with lock:
            try:
                if resp is not None:
                    cites, ments = analyse_response(project, resp)
                    repo.save_answer(run_id, project["id"], prompt["id"], prompt["text"], provider, resp.model, resp.collection_method, "ok",
                                     resp.text, "", resp.usage, resp.raw_meta, resp.latency_ms, resp.collected_at, cites, ments)
                    state["ok"] += 1
                else:
                    repo.save_answer(run_id, project["id"], prompt["id"], prompt["text"], provider, model, method, "error", "", err,
                                     {}, {}, 0, utcnow(), [], [])
                    state["failed"] += 1
            except Exception as exc:  # a storage problem must not kill the other providers
                log.exception("Could not store an answer")
                state["failed"] += 1
                err = f"Storage error ({type(exc).__name__})"
            state["done"] += 1
            frac = state["done"] / total
            repo.update_run(run_id, progress=round(frac * 0.95, 3))
            if progress:
                progress(frac * 0.95, f"{REGISTRY[provider].display_name}: {state['done']} of {total} answers")

    def worker(pkey: str) -> None:
        try:
            prov = build_provider(pkey, s, use_web_search=web)
        except ProviderError as exc:
            for pr in prompts:
                record(pkey, pr, err=str(exc))
            return
        stop_reason = ""
        for pr in prompts:
            if stop_reason:
                record(pkey, pr, err=stop_reason, model=prov.model, method=prov.collection_method)
                continue
            try:
                resp = prov.ask(pr["text"])
                record(pkey, pr, resp=resp)
            except ProviderError as exc:
                record(pkey, pr, err=str(exc), model=prov.model, method=prov.collection_method)
                if exc.kind in ("auth", "config"):
                    stop_reason = f"Skipped after an earlier failure: {exc}"
            except Exception as exc:
                log.exception("Unexpected provider failure")
                record(pkey, pr, err=f"Unexpected error ({type(exc).__name__})", model=prov.model, method=prov.collection_method)

    try:
        with ThreadPoolExecutor(max_workers=len(provs)) as pool:
            list(pool.map(worker, provs))
        agg = _store_observations(project["id"], run_id)
        status = "failed" if state["ok"] == 0 else ("completed" if state["failed"] == 0 else "partial")
        summary = {"answers_ok": state["ok"], "answers_failed": state["failed"], "providers": provs,
                   "mention_rate": agg["mention_rate"], "recommendation_rate": agg["recommendation_rate"],
                   "citation_rate": agg["citation_rate"], "share_of_mentions": agg["share_of_mentions"],
                   "unique_cited_domains": agg["unique_cited_domains"]}
        err = "" if status != "failed" else "Every answer request failed. Open the run to see the provider messages."
        repo.finish_run(run_id, status, summary, err)
    except Exception as exc:
        log.exception("Collection run crashed")
        repo.finish_run(run_id, "failed", {}, f"Run stopped unexpectedly ({type(exc).__name__}).")
        status, summary = "failed", {}
    if progress:
        progress(1.0, f"Run {status}")
    return {"run_id": run_id, "status": status, "summary": summary}


def run_collection(project_id: int, providers: Optional[list[str]] = None, prompt_ids: Optional[list[int]] = None,
                   trigger: str = "manual", use_web_search: Optional[bool] = None, progress: Optional[ProgressFn] = None,
                   settings: Optional[GeoSettings] = None) -> dict:
    plan = prepare_collection(project_id, providers, prompt_ids, trigger, use_web_search, settings)
    return execute_collection(plan, progress)


# ------------------------------------------------------------------ snapshots
def latest_collection_run(project_id: int) -> Optional[dict]:
    runs = [r for r in repo.list_runs(project_id, "collection", 30) if r["status"] in ("completed", "partial")]
    return runs[0] if runs else None


def snapshot(project_id: int, run_id: Optional[int] = None) -> dict:
    """Everything a dashboard or report needs for one collection run (default: the latest)."""
    project = repo.get_project(project_id)
    if not project:
        raise ServiceError("Project not found.", 404)
    runs = [r for r in repo.list_runs(project_id, "collection", 200) if r["status"] in ("completed", "partial")]
    run = next((r for r in runs if r["id"] == run_id), None) if run_id else (runs[0] if runs else None)
    names = _competitor_names(project)
    out = {"project": project, "run": run, "runs": runs, "metrics": None, "by_provider": {}, "by_prompt": {}, "previous": None, "previous_run": None,
           "answers": [], "findings": [], "actions": []}
    if not run:
        return out
    answers = repo.answers_for_runs([run["id"]])
    out["answers"] = answers
    out["metrics"] = mx.compute(answers, names)
    out["by_provider"] = mx.compute_by(answers, "provider", names)
    out["by_prompt"] = mx.compute_by(answers, "prompt_text", names)
    older = [r for r in runs if r["started_at"] < run["started_at"] or (r["started_at"] == run["started_at"] and r["id"] < run["id"])]
    if older:
        out["previous_run"] = older[0]
        out["previous"] = mx.compute(repo.answers_for_runs([older[0]["id"]], include_text=False), names)
    out["findings"], out["actions"] = insights.build_findings(out["metrics"], out["by_provider"], out["by_prompt"], project["brand"], out["previous"])
    return out


def period_snapshot(project_id: int, start: datetime, end: datetime) -> dict:
    """Metrics over every collection run that started in [start, end]."""
    project = repo.get_project(project_id)
    runs = [r for r in repo.list_runs(project_id, "collection", 500) if r["status"] in ("completed", "partial") and start <= r["started_at"] <= end]
    names = _competitor_names(project)
    answers = repo.answers_for_runs([r["id"] for r in runs])
    return {"runs": runs, "metrics": mx.compute(answers, names), "by_provider": mx.compute_by(answers, "provider", names),
            "by_prompt": mx.compute_by(answers, "prompt_text", names), "answers": answers}


# ------------------------------------------------------------------ full analysis (original engine)
def _answer_citation_lines(a: dict) -> list[str]:
    lines = []
    for c in a["citations"]:
        host_is_redirect = "vertexaisearch.cloud.google.com" in (c["url"] or "")
        if host_is_redirect and c["domain"]:
            lines.append(f"{c['title'] or c['domain']} - https://{c['domain']}")
        elif c["url"]:
            lines.append(f"{c['title']} - {c['url']}" if c["title"] else c["url"])
    return lines


def build_classic_session(project: dict, answers: list[dict], target_url: str = "", target_pasted: str = "",
                          extra_urls: Optional[list[str]] = None, query: str = "", max_queries: int = 5, use_ai: bool = False):
    """Create an original AnalysisSession from a project and collected answers."""
    from models.schemas import AIAnswer, AnalysisSession, Competitor

    sess = AnalysisSession()
    p = sess.project
    prompts = [x["text"] for x in project["prompts"] if x["active"]]
    q = (query or (prompts[0] if prompts else "")).strip()
    p.query = q
    p.extra_queries = [x for x in prompts if x != q][: max_queries - 1]
    p.entity, p.website = project["brand"], project.get("website", "")
    p.industry, p.market = project.get("industry", ""), project.get("market") or project.get("country", "")
    p.competitors = [Competitor(name=c["name"], domain=c.get("domain", "")) for c in project["competitors"]]
    p.target_url = target_url or p.website
    p.target_pasted = target_pasted or ""
    p.external_urls = list(extra_urls or [])
    sess.answers = [AIAnswer(label=f"{REGISTRY[a['provider']].display_name} ({a['model']}), {a['collection_method']}", query=a["prompt_text"],
                             text=a["answer_text"], citations=_answer_citation_lines(a)) for a in answers if a["status"] == "ok"]
    sess.use_ai = use_ai
    return sess


def run_full_analysis(project_id: int, collect_first: bool = False, providers: Optional[list[str]] = None, use_discovery: bool = False,
                      target_url: str = "", target_pasted: str = "", query: str = "", trigger: str = "manual", use_ai: bool = False,
                      progress: Optional[ProgressFn] = None, settings: Optional[GeoSettings] = None, run_id: Optional[int] = None) -> dict:
    """Run the original analysis engine over the project and the latest collected AI answers."""
    from collectors.source_collector import collect_all
    from config.settings import get_settings as get_classic_settings
    from core.pipeline import AnalysisError, analyse
    from geo import discovery
    from reporting.pdf_report import build_pdf, report_filename

    s = settings or get_geo_settings()
    project = repo.get_project(project_id)
    if not project:
        raise ServiceError("Project not found.", 404)
    if run_id is None:
        run_id = repo.create_run(project_id, "full_analysis", trigger, {"collect_first": collect_first, "use_discovery": use_discovery, "query": query})

    def tick(f: float, msg: str) -> None:
        repo.update_run(run_id, progress=round(min(f, 0.99), 3))
        if progress:
            progress(f, msg)

    try:
        coll_run = None
        if collect_first:
            tick(0.02, "Collecting AI answers")
            res = run_collection(project_id, providers, None, trigger, None, lambda f, m: tick(0.02 + f * 0.4, m), s)
            coll_run = repo.get_run(res["run_id"])
            if res["status"] == "failed":
                raise ServiceError("The AI answer collection failed, so the analysis could not use answers. " + (coll_run or {}).get("error", ""))
        else:
            coll_run = latest_collection_run(project_id)
        answers = repo.answers_for_runs([coll_run["id"]]) if coll_run else []

        extra: list[str] = []
        notes: list[str] = []
        chosen = [x["url"] for x in repo.list_sources(project_id) if x["selected"]]
        extra.extend(chosen)
        if use_discovery:
            tick(0.45, "Discovering sources")
            qtxt = query or next((x["text"] for x in project["prompts"] if x["active"]), project["brand"])
            try:
                hits = discovery.discover(f"{qtxt}", count=10, settings=s)
                repo.save_sources(project_id, "search_discovered", hits[0].provider if hits else "", qtxt, [h.__dict__ for h in hits])
                own = domain_of(project.get("website", ""))
                added = 0
                for h in hits:
                    if h.domain and h.domain != own and discovery.allowed_by_robots(h.url):
                        extra.append(h.url)
                        added += 1
                    if added >= 6:
                        break
                notes.append(f"{added} search-discovered pages were added as external sources (robots.txt respected).")
            except discovery.DiscoveryError as exc:
                notes.append(f"Source discovery was skipped: {exc}")
        extra = list(dict.fromkeys(extra))[:12]

        sess = build_classic_session(project, answers, target_url, target_pasted, extra, query, use_ai=use_ai)
        if not sess.project.query:
            raise ServiceError("The project needs at least one active prompt to use as the analysis query.", 409)
        classic = get_classic_settings()
        tick(0.5, "Collecting target and source pages")
        collect_all(sess, classic, lambda f, m: tick(0.5 + f * 0.2, m))
        tick(0.72, "Running the 16 metric analysis")
        try:
            results = analyse(sess, classic, lambda f, m: tick(0.72 + f * 0.25, m))
        except AnalysisError as exc:
            raise ServiceError(f"{exc} Provide a target URL that can be fetched, or paste the page content.", 422) from None

        sc = results.scoring
        pillars = {k: {"name": v["name"], "score": v["score"]} for k, v in sc["pillars"].items()}
        mets = [{"id": mm.id, "key": mm.key, "name": mm.name, "pillar": mm.pillar, "score": mm.score, "status": mm.status} for mm in results.metrics]
        details = {"intent": results.intent, "semantic_backend": results.semantic_backend, "warnings": results.warnings + notes,
                   "provisional": sc["provisional"], "answers_used": len(sess.answers), "sources_requested": len(extra),
                   "sources_read": sum(1 for d in sess.external_docs if d.ok), "ai_status": results.ai_status,
                   "queries": [{"query": q.query, "overall": q.overall} for q in results.query_set],
                   "top_recommendations": [{"metric": r.metric_name, "priority": r.priority, "action": r.action[:2]} for r in results.recommendations[:8]],
                   "collection_run_id": coll_run["id"] if coll_run else None}
        rid = repo.save_analysis_result(project_id, run_id, sess.project.query, sc["overall"], sc["band"], pillars, mets, details)
        try:
            pdf = build_pdf(sess)
            repo.save_report(project_id, "classic_analysis", report_filename(sess), pdf, run_id)
        except Exception:
            log.exception("Classic PDF could not be generated")
            notes.append("The classic PDF could not be generated for this run.")
        summary = {"analysis_result_id": rid, "cqs": sc["overall"], "band": sc["band"], "pillars": {k: v["score"] for k, v in pillars.items()},
                   "metrics_available": sc["metrics_available"], "answers_used": len(sess.answers)}
        repo.finish_run(run_id, "completed", summary)
        tick(1.0, "Analysis complete")
        return {"run_id": run_id, "status": "completed", "summary": summary, "session": sess}
    except ServiceError as exc:
        repo.finish_run(run_id, "failed", {}, str(exc))
        raise
    except Exception as exc:
        log.exception("Full analysis crashed")
        repo.finish_run(run_id, "failed", {}, f"The analysis stopped unexpectedly ({type(exc).__name__}).")
        raise ServiceError(f"The analysis stopped unexpectedly ({type(exc).__name__}).", 500) from None


# ------------------------------------------------------------------ reports
def generate_report(project_id: int, kind: str = "on_demand", settings: Optional[GeoSettings] = None) -> dict:
    from geo.reporting.monitoring_pdf import build_monitoring_pdf, report_filename

    project = repo.get_project(project_id)
    if not project:
        raise ServiceError("Project not found.", 404)
    end = utcnow()
    names = _competitor_names(project)
    if kind in ("weekly", "monthly"):
        days = 7 if kind == "weekly" else 30
        start = end - timedelta(days=days)
        cur = period_snapshot(project_id, start, end)
        prev = period_snapshot(project_id, start - timedelta(days=days), start - timedelta(seconds=1))
        if not cur["metrics"]["answers_valid"]:
            raise ServiceError(f"No collected answers in the last {days} days. Run a collection first.", 409)
        data = {"metrics": cur["metrics"], "by_provider": cur["by_provider"], "by_prompt": cur["by_prompt"], "answers": cur["answers"],
                "previous": prev["metrics"] if prev["metrics"]["answers_valid"] else None, "runs": cur["runs"], "period_label": f"Last {days} days"}
        data["run"] = cur["runs"][0] if cur["runs"] else None
    else:
        start = None
        snap = snapshot(project_id)
        if not snap["metrics"] or not snap["metrics"]["answers_valid"]:
            raise ServiceError("No collected answers yet. Run a collection first.", 409)
        data = {**snap, "period_label": "Latest run"}
        data["runs"] = snap["runs"]
    findings, actions = insights.build_findings(data["metrics"], data["by_provider"], data["by_prompt"], project["brand"], data.get("previous"))
    obs = repo.observations(project_id, scope="project")
    analysis = (repo.list_analysis_results(project_id, 1) or [None])[0]
    pdf = build_monitoring_pdf(project, data, findings, actions, obs, analysis, kind, start, end)
    fname = report_filename(project, kind, end)
    rec = repo.save_report(project_id, kind, fname, pdf, (data.get("run") or {}).get("id"), start, end)
    return rec
