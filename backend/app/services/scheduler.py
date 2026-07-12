"""Crons hebdo in-process (session 3) — propositions et planning.

Pas de crontab système : un thread démon vérifie toutes les 5 minutes si le
créneau hebdo est passé sans avoir été honoré, et enfile alors le job dans le
JobRunner. Idempotent et tolérant aux coupures :
- propositions : « déjà fait » = un appel `proposal` réussi dans ai_call_log
  depuis le dernier créneau (un déclenchement manuel compte) ;
- planning : « déjà fait » = la semaine cible (le lundi qui suit le créneau)
  existe en base — générée par le cron ou à la main, peu importe.
Au démarrage, le premier tick rattrape un créneau manqué (serveur éteint).
"""

from __future__ import annotations

import datetime as dt
import logging
import threading

from sqlalchemy import select

from app.config import get_settings
from app.db.base import SessionLocal
from app.db.models import AiCallLog, AiFunction
from app.services.jobs import runner
from app.services.proposals import enqueue_proposals
from app.services.week_plan import enqueue_week_plan, get_plan

log = logging.getLogger("popote.scheduler")

TICK_SECONDS = 300
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def last_slot(now: dt.datetime, day_name: str, hour: int) -> dt.datetime:
    """Dernière occurrence (≤ now) du créneau hebdo `day_name hour:00`."""
    day_index = _DAYS.index(day_name.strip().lower())
    candidate = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    candidate -= dt.timedelta(days=(now.weekday() - day_index) % 7)
    if candidate > now:
        candidate -= dt.timedelta(days=7)
    return candidate


def plan_target_for_slot(slot: dt.datetime) -> dt.date:
    """Le lundi qui suit le créneau : le samedi 09:00 génère la semaine de lundi."""
    slot_date = slot.date()
    return slot_date + dt.timedelta(days=(7 - slot_date.weekday()) % 7 or 7)


def _job_pending(kind: str) -> bool:
    return any(j.kind == kind and j.status in ("queued", "running") for j in runner.jobs())


def _proposals_done_since(slot: dt.datetime) -> bool:
    with SessionLocal() as db:
        return (
            db.scalar(
                select(AiCallLog.id)
                .where(
                    AiCallLog.function == AiFunction.proposal,
                    AiCallLog.error.is_(None),
                    AiCallLog.created_at >= slot,
                )
                .limit(1)
            )
            is not None
        )


def tick(now: dt.datetime | None = None) -> list[str]:
    """Un passage de cron — retourne les jobs déclenchés (visible en test/log)."""
    settings = get_settings()
    now = now or dt.datetime.now()
    triggered: list[str] = []

    slot = last_slot(now, settings.popote_proposals_cron_day, settings.popote_proposals_cron_hour)
    if not _proposals_done_since(slot) and not _job_pending("proposals"):
        enqueue_proposals()
        triggered.append("proposals")

    slot = last_slot(now, settings.popote_week_plan_cron_day, settings.popote_week_plan_cron_hour)
    target = plan_target_for_slot(slot)
    with SessionLocal() as db:
        plan_missing = get_plan(db, target) is None
    if plan_missing and not _job_pending("week_plan"):
        enqueue_week_plan(start_date=target)
        triggered.append("week_plan")

    if triggered:
        log.info("cron hebdo : jobs déclenchés %s", triggered)
    return triggered


def _loop() -> None:
    while True:
        try:
            tick()
        except Exception:  # le scheduler ne meurt jamais sur un tick raté
            log.exception("tick de cron en échec")
        threading.Event().wait(TICK_SECONDS)


_started = False


def start_scheduler() -> None:
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_loop, name="popote-cron", daemon=True).start()
