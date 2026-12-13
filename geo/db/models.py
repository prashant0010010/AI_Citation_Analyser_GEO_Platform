"""SQLAlchemy models. Works on PostgreSQL (Supabase, Neon) and SQLite (local development)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String, Text,
                        TypeDecorator, UniqueConstraint)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

SCHEMA_VERSION = 1


class UTCDateTime(TypeDecorator):
    """Store naive UTC, return timezone-aware UTC. Behaves the same on SQLite and PostgreSQL."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

    def process_result_value(self, value, dialect):
        return value.replace(tzinfo=timezone.utc) if value is not None else None


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class SchemaInfo(Base):
    __tablename__ = "schema_info"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    applied_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now)


class AIProvider(Base):
    __tablename__ = "ai_providers"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(80))
    default_model: Mapped[str] = mapped_column(String(120), default="")
    notes: Mapped[str] = mapped_column(Text, default="")


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    website: Mapped[str] = mapped_column(String(500), default="")
    brand: Mapped[str] = mapped_column(String(120))
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    description: Mapped[str] = mapped_column(Text, default="")
    industry: Mapped[str] = mapped_column(String(120), default="")
    country: Mapped[str] = mapped_column(String(80), default="")
    market: Mapped[str] = mapped_column(String(120), default="")
    providers: Mapped[list] = mapped_column(JSON, default=list)  # preferred provider keys
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now, onupdate=_now)

    competitors: Mapped[list["Competitor"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    prompts: Mapped[list["Prompt"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    runs: Mapped[list["AnalysisRun"]] = relationship(back_populates="project", cascade="all, delete-orphan")


class Competitor(Base):
    __tablename__ = "competitors"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    domain: Mapped[str] = mapped_column(String(255), default="")
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now)
    project: Mapped[Project] = relationship(back_populates="competitors")
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_competitor_project_name"),)


class Prompt(Base):
    __tablename__ = "prompts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(String(600))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now)
    project: Mapped[Project] = relationship(back_populates="prompts")
    __table_args__ = (UniqueConstraint("project_id", "text", name="uq_prompt_project_text"),)


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))  # collection | full_analysis
    status: Mapped[str] = mapped_column(String(20), default="running")  # running | completed | partial | failed
    trigger: Mapped[str] = mapped_column(String(20), default="manual")  # manual | api | n8n | schedule
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now, index=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    project: Mapped[Project] = relationship(back_populates="runs")
    answers: Mapped[list["AIAnswer"]] = relationship(back_populates="run", cascade="all, delete-orphan")


class AIAnswer(Base):
    __tablename__ = "ai_answers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    prompt_id: Mapped[Optional[int]] = mapped_column(ForeignKey("prompts.id", ondelete="SET NULL"), nullable=True)
    prompt_text: Mapped[str] = mapped_column(String(600), default="")
    provider: Mapped[str] = mapped_column(String(40), index=True)
    model: Mapped[str] = mapped_column(String(120), default="")
    collection_method: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(20), default="ok")  # ok | error
    error: Mapped[str] = mapped_column(Text, default="")
    answer_text: Mapped[str] = mapped_column(Text, default="")
    usage: Mapped[dict] = mapped_column(JSON, default=dict)
    raw_meta: Mapped[dict] = mapped_column(JSON, default=dict)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    collected_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now, index=True)
    run: Mapped[AnalysisRun] = relationship(back_populates="answers")
    citations: Mapped[list["Citation"]] = relationship(back_populates="answer", cascade="all, delete-orphan")
    mentions: Mapped[list["BrandMention"]] = relationship(back_populates="answer", cascade="all, delete-orphan")


class Citation(Base):
    __tablename__ = "citations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    answer_id: Mapped[int] = mapped_column(ForeignKey("ai_answers.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[int] = mapped_column(Integer, index=True)
    project_id: Mapped[int] = mapped_column(Integer, index=True)
    rank: Mapped[int] = mapped_column(Integer, default=0)
    url: Mapped[str] = mapped_column(Text, default="")
    title: Mapped[str] = mapped_column(Text, default="")
    domain: Mapped[str] = mapped_column(String(255), default="", index=True)
    origin: Mapped[str] = mapped_column(String(30), default="ai_provider")  # always ai_provider for these rows
    is_target: Mapped[bool] = mapped_column(Boolean, default=False)
    is_competitor: Mapped[bool] = mapped_column(Boolean, default=False)
    competitor_name: Mapped[str] = mapped_column(String(120), default="")
    answer: Mapped[AIAnswer] = relationship(back_populates="citations")


class BrandMention(Base):
    __tablename__ = "brand_mentions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    answer_id: Mapped[int] = mapped_column(ForeignKey("ai_answers.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[int] = mapped_column(Integer, index=True)
    project_id: Mapped[int] = mapped_column(Integer, index=True)
    subject_type: Mapped[str] = mapped_column(String(12))  # target | competitor
    subject_name: Mapped[str] = mapped_column(String(120))
    competitor_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    mentioned: Mapped[bool] = mapped_column(Boolean, default=False)
    mention_type: Mapped[str] = mapped_column(String(20), default="absent")  # absent|mentioned|listed|recommended|discouraged
    count: Mapped[int] = mapped_column(Integer, default=0)
    first_position_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    list_rank: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    confidence: Mapped[str] = mapped_column(String(10), default="")  # low | medium | high
    reason: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    user_override: Mapped[str] = mapped_column(String(20), default="")  # manual correction of mention_type
    answer: Mapped[AIAnswer] = relationship(back_populates="mentions")

    @property
    def effective_type(self) -> str:
        return self.user_override or self.mention_type


class Observation(Base):
    """One computed visibility metric value for a run. The historical record used by trends."""

    __tablename__ = "observations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, index=True)
    run_id: Mapped[int] = mapped_column(Integer, index=True)
    observed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now, index=True)
    scope: Mapped[str] = mapped_column(String(12))  # project | provider | prompt
    scope_key: Mapped[str] = mapped_column(String(200), default="")
    metric: Mapped[str] = mapped_column(String(50))
    value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    numerator: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    denominator: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    __table_args__ = (Index("ix_obs_lookup", "project_id", "scope", "metric"),)


class DiscoveredSource(Base):
    """A source found by a search API or added by the user. Never an AI-provided citation."""

    __tablename__ = "discovered_sources"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    origin: Mapped[str] = mapped_column(String(30))  # search_discovered | user_provided
    provider: Mapped[str] = mapped_column(String(30), default="")
    query: Mapped[str] = mapped_column(String(600), default="")
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text, default="")
    snippet: Mapped[str] = mapped_column(Text, default="")
    domain: Mapped[str] = mapped_column(String(255), default="", index=True)
    selected: Mapped[bool] = mapped_column(Boolean, default=False)
    discovered_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now)
    __table_args__ = (UniqueConstraint("project_id", "url", "origin", name="uq_source_project_url_origin"),)


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(20))  # on_demand | weekly | monthly | classic_analysis
    period_start: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    period_end: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    filename: Mapped[str] = mapped_column(String(200))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    pdf: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now, index=True)


class AnalysisResultRecord(Base):
    """Stored output of the original analysis engine (CQS, pillars, 16 metrics) for a project."""

    __tablename__ = "analysis_results"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    query: Mapped[str] = mapped_column(String(600), default="")
    cqs: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    band: Mapped[str] = mapped_column(String(40), default="")
    pillars: Mapped[dict] = mapped_column(JSON, default=dict)
    metrics: Mapped[list] = mapped_column(JSON, default=list)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now, index=True)
