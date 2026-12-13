"""Engine creation, automatic schema initialisation and session handling."""
from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from config.settings import BASE_DIR, is_real_key
from geo.config import DEFAULT_MODELS, get_geo_settings
from geo.db import models as m

log = logging.getLogger("geo.db")
_lock = threading.Lock()
_engines: dict[str, Engine] = {}
_initialised: set[str] = set()
DEFAULT_SQLITE = "sqlite:///" + str(BASE_DIR / "data" / "geo_local.db")


class DatabaseError(Exception):
    pass


def normalise_url(url: str) -> str:
    """Accept the strings Supabase and Neon hand out and return a SQLAlchemy URL."""
    url = (url or "").strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


def resolve_url(url: Optional[str] = None) -> str:
    raw = url or get_geo_settings().database_url
    if not is_real_key(raw) or "YOUR" in raw.upper() and "@" not in raw:
        return DEFAULT_SQLITE
    return normalise_url(raw)


def get_engine(url: Optional[str] = None) -> Engine:
    final = resolve_url(url)
    with _lock:
        if final in _engines:
            return _engines[final]
        kwargs: dict = {"future": True}
        if final.startswith("sqlite"):
            if ":memory:" in final or final == "sqlite://":
                kwargs.update(connect_args={"check_same_thread": False}, poolclass=StaticPool)
            else:
                path = make_url(final).database
                if path:
                    Path(path).parent.mkdir(parents=True, exist_ok=True)
                kwargs.update(connect_args={"check_same_thread": False})
        else:
            ca = {"connect_timeout": 15}
            if "sslmode" not in final:
                ca["sslmode"] = "require"
            kwargs.update(pool_size=3, max_overflow=2, pool_pre_ping=True, pool_recycle=240, connect_args=ca)
        try:
            eng = create_engine(final, **kwargs)
        except Exception as exc:  # message may contain the URL, so never echo it
            raise DatabaseError(f"The database URL could not be used ({type(exc).__name__}). Check DATABASE_URL.") from None
        if final.startswith("sqlite"):
            from sqlalchemy import event

            @event.listens_for(eng, "connect")
            def _fk(dbapi_con, _):  # enforce cascades on SQLite
                dbapi_con.execute("PRAGMA foreign_keys=ON")
        _engines[final] = eng
        return eng


def init_db(engine: Optional[Engine] = None) -> Engine:
    """Create every table that does not exist and seed reference data. Safe to call repeatedly."""
    eng = engine or get_engine()
    key = str(eng.url)
    if key in _initialised:
        return eng
    try:
        m.Base.metadata.create_all(eng)
        with Session(eng) as s:
            if s.scalar(select(m.SchemaInfo).limit(1)) is None:
                s.add(m.SchemaInfo(id=1, version=m.SCHEMA_VERSION))
            seeds = {
                "openai": ("OpenAI", "Responses API with the web search tool when enabled."),
                "gemini": ("Google Gemini", "generateContent with Grounding with Google Search when enabled."),
                "anthropic": ("Anthropic Claude", "Messages API with the web search tool when enabled."),
                "perplexity": ("Perplexity", "Sonar API. Search is built in and always on."),
            }
            for k, (name, notes) in seeds.items():
                if s.get(m.AIProvider, k) is None:
                    s.add(m.AIProvider(key=k, display_name=name, default_model=DEFAULT_MODELS[k], notes=notes))
            s.commit()
    except DatabaseError:
        raise
    except Exception as exc:
        raise DatabaseError(f"The database could not be initialised ({type(exc).__name__}). "
                            "Check DATABASE_URL, the password and that the host allows connections.") from None
    _initialised.add(key)
    return eng


@contextmanager
def session_scope(engine: Optional[Engine] = None) -> Iterator[Session]:
    eng = init_db(engine)
    factory = sessionmaker(bind=eng, expire_on_commit=False, future=True)
    s = factory()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def database_info(engine: Optional[Engine] = None) -> dict:
    """Status for the Settings page. Never includes the connection string."""
    try:
        eng = init_db(engine)
    except DatabaseError as exc:
        return {"ok": False, "error": str(exc), "backend": "unavailable", "persistent": False}
    backend = eng.url.get_backend_name()
    persistent = backend != "sqlite"
    with session_scope(eng) as s:
        ver = s.scalar(select(m.SchemaInfo.version).limit(1))
    return {"ok": True, "backend": backend, "persistent": persistent, "schema_version": ver, "host": eng.url.host or "local file"}
