"""SQLAlchemy models. SQLite by default, Postgres via DATABASE_URL."""

from __future__ import annotations

import os
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    event,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker
from sqlalchemy.types import TypeDecorator


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Timestamps are always stored as UTC and always come back timezone-aware (UTC).

    SQLite has no timezone type and silently drops tzinfo, so an aware Europe/Dublin
    value and an aware UTC value used to be stored as two different wall clocks.
    Naive input is rejected so nothing ambiguous reaches the database. Render with
    ``.astimezone(Europe/Dublin)`` at the edge.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime: pass a timezone-aware value")
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class Base(DeclarativeBase):
    pass


class Herd(Base):
    __tablename__ = "herds"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    herd_no: Mapped[str] = mapped_column(String(20))
    owner_name: Mapped[str] = mapped_column(String(80))
    phone: Mapped[str] = mapped_column(String(32), index=True)
    county: Mapped[str] = mapped_column(String(40), default="Limerick")
    vet_name: Mapped[str] = mapped_column(String(80), default="")
    vet_phone: Mapped[str] = mapped_column(String(32), default="")
    supplier: Mapped[str] = mapped_column(String(160), default="")  # usual medicine supplier (Art 108(2)(d))
    brief_hour: Mapped[int] = mapped_column(Integer, default=7)
    demo: Mapped[bool] = mapped_column(Boolean, default=True)
    # per-visitor demo herds: the browser's cookie key (None = the phone line's own herd)
    session_key: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True, unique=True)
    last_seen: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    animals: Mapped[list[Animal]] = relationship(back_populates="herd", cascade="all, delete-orphan")


class Animal(Base):
    __tablename__ = "animals"
    id: Mapped[int] = mapped_column(primary_key=True)
    herd_id: Mapped[int] = mapped_column(ForeignKey("herds.id"), index=True)
    tag: Mapped[str | None] = mapped_column(String(24), nullable=True)
    mgmt_no: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    name: Mapped[str | None] = mapped_column(String(40), nullable=True)
    sex: Mapped[str] = mapped_column(String(1))  # F / M
    breed: Mapped[str] = mapped_column(String(24))
    category: Mapped[str] = mapped_column(String(16))  # cow heifer calf bull bullock
    dob: Mapped[date] = mapped_column(Date)
    lactating: Mapped[bool] = mapped_column(Boolean, default=False)
    dairy: Mapped[bool] = mapped_column(Boolean, default=False)
    dam_id: Mapped[int | None] = mapped_column(ForeignKey("animals.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="active")
    tagged_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    registered_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    herd: Mapped[Herd] = relationship(back_populates="animals")


class Call(Base):
    __tablename__ = "calls"
    id: Mapped[int] = mapped_column(primary_key=True)
    herd_id: Mapped[int | None] = mapped_column(ForeignKey("herds.id"), nullable=True)
    call_sid: Mapped[str] = mapped_column(String(64), index=True)
    from_number: Mapped[str] = mapped_column(String(32), default="")
    direction: Mapped[str] = mapped_column(String(10), default="inbound")
    channel: Mapped[str] = mapped_column(String(12), default="phone")  # phone | simulator
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    outcome: Mapped[str] = mapped_column(String(40), default="")
    handoff: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class Turn(Base):
    __tablename__ = "turns"
    id: Mapped[int] = mapped_column(primary_key=True)
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id"), index=True)
    role: Mapped[str] = mapped_column(String(10))  # caller | agent | tool | system
    text: Mapped[str] = mapped_column(Text)
    heard_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    interrupted: Mapped[bool] = mapped_column(Boolean, default=False)
    via: Mapped[str] = mapped_column(String(10), default="speech")  # speech | dtmf
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    nlu_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    brain: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Event(Base):
    """One herd record: calving, treatment, death, etc. Voided rows stay for audit."""

    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    herd_id: Mapped[int] = mapped_column(ForeignKey("herds.id"), index=True)
    call_id: Mapped[int | None] = mapped_column(ForeignKey("calls.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(16))
    animal_id: Mapped[int | None] = mapped_column(ForeignKey("animals.id"), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    voided: Mapped[bool] = mapped_column(Boolean, default=False)
    seconds_to_record: Mapped[float | None] = mapped_column(Float, nullable=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    supersedes_id: Mapped[int | None] = mapped_column(ForeignKey("events.id"), nullable=True)
    confirmed_via: Mapped[str] = mapped_column(String(10), default="speech")  # speech | dtmf | seed
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Treatment(Base):
    """Animal Remedies Register row.

    Fields follow Regulation (EU) 2019/6 Art 108(2) (a)-(i) plus the DAFM register
    fields (person who administered, date withdrawal expires). Withdrawal is stored
    as END dates (Bord Bia), and the period is stored even when it is zero.
    """

    __tablename__ = "treatments"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"), index=True)
    herd_id: Mapped[int] = mapped_column(ForeignKey("herds.id"), index=True)
    animal_id: Mapped[int] = mapped_column(ForeignKey("animals.id"))
    medicine_id: Mapped[str] = mapped_column(String(40))
    product_name: Mapped[str] = mapped_column(String(120))
    licence: Mapped[str] = mapped_column(String(24))
    quantity_ml: Mapped[float | None] = mapped_column(Float, nullable=True)  # the dose amount, in `unit`; None = to complete
    unit: Mapped[str] = mapped_column(String(12), default="ml")  # ml | tube | bolus | spray (by product form)
    administered_at: Mapped[datetime] = mapped_column(UTCDateTime())  # (a) first administration
    course_days: Mapped[int] = mapped_column(Integer, default=1)  # (i) duration of treatment
    last_dose_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    administered_by: Mapped[str] = mapped_column(String(80))
    prescribing_vet: Mapped[str] = mapped_column(String(80))  # (g)
    prescribing_vet_contact: Mapped[str] = mapped_column(String(80), default="")
    supplier: Mapped[str] = mapped_column(String(160), default="")  # (d) blank = to complete
    evidence_of_acquisition: Mapped[str] = mapped_column(String(160), default="")  # (e) blank = to complete
    meat_withdrawal_days: Mapped[int | None] = mapped_column(Integer, nullable=True, default=0)  # (h) even if zero; None = check label
    milk_withdrawal_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    meat_clear_on: Mapped[date | None] = mapped_column(Date, nullable=True)  # None: product not in the table
    milk_status: Mapped[str] = mapped_column(String(16))  # withdrawal | zero | not_authorised | dry_cow | check_label
    milk_clear_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    basis: Mapped[str] = mapped_column(String(200))
    spc_url: Mapped[str] = mapped_column(String(300))
    voided: Mapped[bool] = mapped_column(Boolean, default=False)


class Sms(Base):
    __tablename__ = "sms"
    id: Mapped[int] = mapped_column(primary_key=True)
    herd_id: Mapped[int] = mapped_column(ForeignKey("herds.id"), index=True)
    call_id: Mapped[int | None] = mapped_column(ForeignKey("calls.id"), nullable=True)
    to: Mapped[str] = mapped_column(String(32))
    body: Mapped[str] = mapped_column(Text)
    segments: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))  # dry_run | sent | failed
    provider_sid: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class ScheduledCall(Base):
    __tablename__ = "scheduled_calls"
    id: Mapped[int] = mapped_column(primary_key=True)
    herd_id: Mapped[int] = mapped_column(ForeignKey("herds.id"), index=True)
    run_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="brief")
    script: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending placed dry_run failed
    provider_sid: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


def make_engine(url: str | None = None):
    url = url or os.environ.get("DATABASE_URL") or "sqlite:///./herdcall.db"
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    kwargs: dict = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if url in ("sqlite://", "sqlite:///:memory:"):
            from sqlalchemy.pool import StaticPool
            kwargs["poolclass"] = StaticPool
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _):  # pragma: no cover - trivial
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()
    Base.metadata.create_all(engine)
    _add_missing_columns(engine)
    return engine


def _add_missing_columns(engine) -> None:
    """Tiny forward-only migration for columns added after a database was created."""
    from sqlalchemy import inspect, text

    have = {c["name"] for c in inspect(engine).get_columns("herds")}
    with engine.begin() as conn:
        if "session_key" not in have:
            conn.execute(text("ALTER TABLE herds ADD COLUMN session_key VARCHAR(48)"))
        if "last_seen" not in have:
            conn.execute(text("ALTER TABLE herds ADD COLUMN last_seen TIMESTAMP"))


def make_sessionmaker(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)
