"""Data access functions. Everything returns plain dicts so callers never touch ORM sessions."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from geo.db import models as m
from geo.db.session import session_scope
from geo.util import utcnow
from geo.validation import ValidationError


def _d(obj, *skip: str) -> dict:
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns if c.name not in skip}


# ---------------------------------------------------------------- projects
def create_project(clean: dict) -> dict:
    with session_scope() as s:
        p = m.Project(**clean)
        s.add(p)
        s.flush()
        return _d(p)


def update_project(project_id: int, clean: dict) -> dict:
    with session_scope() as s:
        p = s.get(m.Project, project_id)
        if not p:
            raise LookupError("Project not found.")
        for k, v in clean.items():
            setattr(p, k, v)
        p.updated_at = utcnow()
        s.flush()
        return _d(p)


def delete_project(project_id: int) -> None:
    with session_scope() as s:
        # explicit deletes keep this portable even when SQLite foreign keys are off
        for model in (m.Observation, m.Citation, m.BrandMention, m.Report, m.AnalysisResultRecord, m.DiscoveredSource):
            s.execute(delete(model).where(model.project_id == project_id))
        p = s.get(m.Project, project_id)
        if not p:
            raise LookupError("Project not found.")
        s.delete(p)


def get_project(project_id: int) -> Optional[dict]:
    with session_scope() as s:
        p = s.get(m.Project, project_id)
        if not p:
            return None
        out = _d(p)
        out["competitors"] = [_d(c) for c in sorted(p.competitors, key=lambda c: c.name.lower())]
        out["prompts"] = [_d(x) for x in sorted(p.prompts, key=lambda x: x.id)]
        return out


def list_projects() -> list[dict]:
    with session_scope() as s:
        rows = s.scalars(select(m.Project).order_by(m.Project.name)).all()
        out = []
        for p in rows:
            d = _d(p)
            d["competitor_count"] = len(p.competitors)
            d["prompt_count"] = len(p.prompts)
            last = s.scalar(select(func.max(m.AnalysisRun.started_at)).where(m.AnalysisRun.project_id == p.id))
            d["last_run_at"] = last
            out.append(d)
        return out


# ---------------------------------------------------------------- competitors and prompts
def add_competitor(project_id: int, clean: dict) -> dict:
    with session_scope() as s:
        if not s.get(m.Project, project_id):
            raise LookupError("Project not found.")
        c = m.Competitor(project_id=project_id, **clean)
        s.add(c)
        try:
            s.flush()
        except IntegrityError:
            raise ValidationError(f"{clean['name']} is already a competitor in this project.") from None
        return _d(c)


def update_competitor(competitor_id: int, clean: dict) -> dict:
    with session_scope() as s:
        c = s.get(m.Competitor, competitor_id)
        if not c:
            raise LookupError("Competitor not found.")
        for k, v in clean.items():
            setattr(c, k, v)
        try:
            s.flush()
        except IntegrityError:
            raise ValidationError("A competitor with that name already exists in this project.") from None
        return _d(c)


def delete_competitor(competitor_id: int) -> None:
    with session_scope() as s:
        c = s.get(m.Competitor, competitor_id)
        if c:
            s.delete(c)


def add_prompt(project_id: int, text: str) -> dict:
    with session_scope() as s:
        if not s.get(m.Project, project_id):
            raise LookupError("Project not found.")
        p = m.Prompt(project_id=project_id, text=text, active=True)
        s.add(p)
        try:
            s.flush()
        except IntegrityError:
            raise ValidationError("That prompt already exists in this project.") from None
        return _d(p)


def update_prompt(prompt_id: int, text: Optional[str] = None, active: Optional[bool] = None) -> dict:
    with session_scope() as s:
        p = s.get(m.Prompt, prompt_id)
        if not p:
            raise LookupError("Prompt not found.")
        if text is not None:
            p.text = text
        if active is not None:
            p.active = active
        try:
            s.flush()
        except IntegrityError:
            raise ValidationError("That prompt already exists in this project.") from None
        return _d(p)


def delete_prompt(prompt_id: int) -> None:
    with session_scope() as s:
        p = s.get(m.Prompt, prompt_id)
        if p:
            s.delete(p)


# ---------------------------------------------------------------- runs
def create_run(project_id: int, kind: str, trigger: str = "manual", params: Optional[dict] = None) -> int:
    with session_scope() as s:
        r = m.AnalysisRun(project_id=project_id, kind=kind, trigger=trigger, params=params or {}, status="running")
        s.add(r)
        s.flush()
        return r.id


def update_run(run_id: int, **fields: Any) -> None:
    with session_scope() as s:
        r = s.get(m.AnalysisRun, run_id)
        if r:
            for k, v in fields.items():
                setattr(r, k, v)


def finish_run(run_id: int, status: str, summary: Optional[dict] = None, error: str = "") -> None:
    update_run(run_id, status=status, summary=summary or {}, error=error[:2000], finished_at=utcnow(), progress=1.0)


def get_run(run_id: int) -> Optional[dict]:
    with session_scope() as s:
        r = s.get(m.AnalysisRun, run_id)
        return _d(r) if r else None


def list_runs(project_id: Optional[int] = None, kind: Optional[str] = None, limit: int = 50, status: Optional[str] = None) -> list[dict]:
    with session_scope() as s:
        q = select(m.AnalysisRun).order_by(m.AnalysisRun.started_at.desc(), m.AnalysisRun.id.desc()).limit(limit)
        if project_id:
            q = q.where(m.AnalysisRun.project_id == project_id)
        if kind:
            q = q.where(m.AnalysisRun.kind == kind)
        if status:
            q = q.where(m.AnalysisRun.status == status)
        return [_d(r) for r in s.scalars(q).all()]


def delete_run(run_id: int) -> None:
    with session_scope() as s:
        for model in (m.Observation, m.Citation, m.BrandMention):
            s.execute(delete(model).where(model.run_id == run_id))
        s.execute(delete(m.AnalysisResultRecord).where(m.AnalysisResultRecord.run_id == run_id))
        r = s.get(m.AnalysisRun, run_id)
        if r:
            s.delete(r)


# ---------------------------------------------------------------- answers
def save_answer(run_id: int, project_id: int, prompt_id: Optional[int], prompt_text: str, provider: str, model: str,
                method: str, status: str, answer_text: str, error: str, usage: dict, raw_meta: dict, latency_ms: int,
                collected_at: datetime, citations: list[dict], mentions: list[dict]) -> int:
    with session_scope() as s:
        a = m.AIAnswer(run_id=run_id, project_id=project_id, prompt_id=prompt_id, prompt_text=prompt_text, provider=provider,
                       model=model, collection_method=method, status=status, answer_text=answer_text, error=error[:1000],
                       usage=usage, raw_meta=raw_meta, latency_ms=latency_ms, collected_at=collected_at)
        s.add(a)
        s.flush()
        for c in citations:
            s.add(m.Citation(answer_id=a.id, run_id=run_id, project_id=project_id, origin="ai_provider", **c))
        for mm in mentions:
            s.add(m.BrandMention(answer_id=a.id, run_id=run_id, project_id=project_id, **mm))
        return a.id


def answers_for_runs(run_ids: list[int], include_text: bool = True) -> list[dict]:
    """Answers with their citations and mentions, shaped for metrics and display."""
    if not run_ids:
        return []
    with session_scope() as s:
        answers = s.scalars(select(m.AIAnswer).where(m.AIAnswer.run_id.in_(run_ids)).order_by(m.AIAnswer.id)).all()
        ids = [a.id for a in answers]
        cites: dict[int, list] = {}
        ments: dict[int, list] = {}
        if ids:
            for c in s.scalars(select(m.Citation).where(m.Citation.answer_id.in_(ids)).order_by(m.Citation.rank)).all():
                cites.setdefault(c.answer_id, []).append(_d(c))
            for mm in s.scalars(select(m.BrandMention).where(m.BrandMention.answer_id.in_(ids))).all():
                ments.setdefault(mm.answer_id, []).append(_d(mm))
        out = []
        for a in answers:
            d = _d(a) if include_text else _d(a, "answer_text", "raw_meta")
            d["citations"] = cites.get(a.id, [])
            d["mentions"] = ments.get(a.id, [])
            out.append(d)
        return out


def set_mention_override(mention_id: int, value: str) -> None:
    allowed = {"", "absent", "mentioned", "listed", "recommended", "discouraged"}
    if value not in allowed:
        raise ValidationError("Invalid classification.")
    with session_scope() as s:
        mm = s.get(m.BrandMention, mention_id)
        if not mm:
            raise LookupError("Mention not found.")
        mm.user_override = value


# ---------------------------------------------------------------- observations
def replace_observations(project_id: int, run_id: int, rows: list[dict], observed_at: datetime) -> None:
    with session_scope() as s:
        s.execute(delete(m.Observation).where(m.Observation.run_id == run_id))
        for r in rows:
            s.add(m.Observation(project_id=project_id, run_id=run_id, observed_at=observed_at, **r))


def observations(project_id: int, scope: Optional[str] = None, metric: Optional[str] = None, limit: int = 20000) -> list[dict]:
    with session_scope() as s:
        q = select(m.Observation).where(m.Observation.project_id == project_id).order_by(m.Observation.observed_at, m.Observation.id).limit(limit)
        if scope:
            q = q.where(m.Observation.scope == scope)
        if metric:
            q = q.where(m.Observation.metric == metric)
        return [_d(o) for o in s.scalars(q).all()]


# ---------------------------------------------------------------- sources
def save_sources(project_id: int, origin: str, provider: str, query: str, hits: list[dict]) -> int:
    added = 0
    with session_scope() as s:
        existing = {(x.url, x.origin) for x in s.scalars(select(m.DiscoveredSource).where(m.DiscoveredSource.project_id == project_id)).all()}
        for h in hits:
            if (h["url"], origin) in existing:
                continue
            s.add(m.DiscoveredSource(project_id=project_id, origin=origin, provider=provider, query=query[:600], url=h["url"],
                                     title=h.get("title", ""), snippet=h.get("snippet", ""), domain=h.get("domain", "")))
            existing.add((h["url"], origin))
            added += 1
    return added


def list_sources(project_id: int, origin: Optional[str] = None) -> list[dict]:
    with session_scope() as s:
        q = select(m.DiscoveredSource).where(m.DiscoveredSource.project_id == project_id).order_by(m.DiscoveredSource.discovered_at.desc(), m.DiscoveredSource.id.desc())
        if origin:
            q = q.where(m.DiscoveredSource.origin == origin)
        return [_d(x) for x in s.scalars(q).all()]


def set_source_selected(source_id: int, selected: bool) -> None:
    with session_scope() as s:
        x = s.get(m.DiscoveredSource, source_id)
        if x:
            x.selected = selected


def delete_source(source_id: int) -> None:
    with session_scope() as s:
        x = s.get(m.DiscoveredSource, source_id)
        if x:
            s.delete(x)


# ---------------------------------------------------------------- reports and analysis results
def save_report(project_id: int, kind: str, filename: str, pdf: bytes, run_id: Optional[int] = None,
                period_start: Optional[datetime] = None, period_end: Optional[datetime] = None) -> dict:
    with session_scope() as s:
        r = m.Report(project_id=project_id, run_id=run_id, kind=kind, filename=filename, pdf=pdf, size_bytes=len(pdf),
                     period_start=period_start, period_end=period_end)
        s.add(r)
        s.flush()
        return _d(r, "pdf")


def list_reports(project_id: Optional[int] = None, limit: int = 100) -> list[dict]:
    with session_scope() as s:
        q = select(m.Report).order_by(m.Report.created_at.desc(), m.Report.id.desc()).limit(limit)
        if project_id:
            q = q.where(m.Report.project_id == project_id)
        return [_d(r, "pdf") for r in s.scalars(q).all()]


def get_report(report_id: int, with_pdf: bool = True) -> Optional[dict]:
    with session_scope() as s:
        r = s.get(m.Report, report_id)
        return (_d(r) if with_pdf else _d(r, "pdf")) if r else None


def delete_report(report_id: int) -> None:
    with session_scope() as s:
        r = s.get(m.Report, report_id)
        if r:
            s.delete(r)


def save_analysis_result(project_id: int, run_id: Optional[int], query: str, cqs: Optional[float], band: str,
                         pillars: dict, metrics: list, details: dict) -> int:
    with session_scope() as s:
        r = m.AnalysisResultRecord(project_id=project_id, run_id=run_id, query=query[:600], cqs=cqs, band=band,
                                   pillars=pillars, metrics=metrics, details=details)
        s.add(r)
        s.flush()
        return r.id


def list_analysis_results(project_id: int, limit: int = 50) -> list[dict]:
    with session_scope() as s:
        q = select(m.AnalysisResultRecord).where(m.AnalysisResultRecord.project_id == project_id) \
            .order_by(m.AnalysisResultRecord.created_at.desc(), m.AnalysisResultRecord.id.desc()).limit(limit)
        return [_d(r) for r in s.scalars(q).all()]


def counts() -> dict:
    with session_scope() as s:
        return {"projects": s.scalar(select(func.count(m.Project.id))) or 0, "runs": s.scalar(select(func.count(m.AnalysisRun.id))) or 0,
                "answers": s.scalar(select(func.count(m.AIAnswer.id))) or 0, "reports": s.scalar(select(func.count(m.Report.id))) or 0}


def fail_stale_runs(older_than_minutes: int = 90) -> int:
    """Mark runs still 'running' after a restart or crash as failed so they do not block new runs."""
    from datetime import timedelta

    cutoff = utcnow() - timedelta(minutes=older_than_minutes)
    with session_scope() as s:
        rows = s.scalars(select(m.AnalysisRun).where(m.AnalysisRun.status == "running", m.AnalysisRun.started_at < cutoff)).all()
        for r in rows:
            r.status, r.error, r.finished_at = "failed", "The run was interrupted (server restart or timeout).", utcnow()
        return len(rows)


def running_run(project_id: int, kind: str, within_minutes: int = 90) -> Optional[dict]:
    from datetime import timedelta

    cutoff = utcnow() - timedelta(minutes=within_minutes)
    with session_scope() as s:
        r = s.scalar(select(m.AnalysisRun).where(m.AnalysisRun.project_id == project_id, m.AnalysisRun.kind == kind,
                                                 m.AnalysisRun.status == "running", m.AnalysisRun.started_at >= cutoff).limit(1))
        return _d(r) if r else None
