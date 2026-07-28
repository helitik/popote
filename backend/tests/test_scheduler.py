"""Créneaux des crons hebdo — fonctions pures (le tick complet part en LLM réel,
il se teste au gate via les déclencheurs manuels)."""

import datetime as dt
from zoneinfo import ZoneInfo

from app.services.scheduler import last_slot, now_local, plan_target_for_slot

PARIS = ZoneInfo("Europe/Paris")


def test_last_slot_same_week():
    # Un lundi 10:00, créneau vendredi 09:00 → le vendredi précédent.
    now = dt.datetime(2026, 7, 13, 10, 0)  # lundi
    slot = last_slot(now, "friday", 9)
    assert slot == dt.datetime(2026, 7, 10, 9, 0)

    # Un vendredi 10:00 → le créneau du jour même (déjà passé).
    now = dt.datetime(2026, 7, 10, 10, 0)
    assert last_slot(now, "friday", 9) == dt.datetime(2026, 7, 10, 9, 0)

    # Un vendredi 08:00 → le créneau n'est pas encore passé, c'est celui d'avant.
    now = dt.datetime(2026, 7, 10, 8, 0)
    assert last_slot(now, "friday", 9) == dt.datetime(2026, 7, 3, 9, 0)


def test_now_local_is_timezone_aware():
    """Le `now` par défaut du tick ne doit JAMAIS repasser naïf (cf. régression ci-dessous)."""
    assert now_local().tzinfo is not None
    assert now_local().utcoffset() is not None


def test_last_slot_keeps_the_timezone():
    """Aware en entrée → aware en sortie, sinon la comparaison SQL part en vrille."""
    now = dt.datetime(2026, 7, 17, 9, 5, tzinfo=PARIS)  # vendredi
    slot = last_slot(now, "friday", 9)
    assert slot == dt.datetime(2026, 7, 17, 9, 0, tzinfo=PARIS)
    assert slot.utcoffset() == dt.timedelta(hours=2)


def test_slot_compares_correctly_against_utc_timestamps():
    """Régression : le créneau vendredi 09:00 Paris = 07:00Z.

    `created_at` est un timestamptz écrit en UTC. Avec un créneau naïf, un appel
    fait à 09:05 Paris (07:05Z) était vu comme antérieur au créneau « 09:00 » —
    le cron relançait donc les propositions tous les 5 min pendant deux heures.
    """
    slot = last_slot(dt.datetime(2026, 7, 17, 9, 5, tzinfo=PARIS), "friday", 9)
    logged_at = dt.datetime(2026, 7, 17, 7, 5, tzinfo=dt.UTC)  # 09:05 à Paris
    assert logged_at >= slot

    # Et un appel de la veille reste bien antérieur au créneau.
    assert dt.datetime(2026, 7, 16, 23, 0, tzinfo=dt.UTC) < slot


def test_last_slot_is_wall_clock_across_dst():
    """Le créneau reste 09:00 locales de part et d'autre du changement d'heure."""
    # 2026-03-29 : passage à l'heure d'été en Europe. Un dimanche 12:00 →
    # le créneau du vendredi précédent, encore en heure d'hiver.
    slot = last_slot(dt.datetime(2026, 3, 29, 12, 0, tzinfo=PARIS), "friday", 9)
    assert slot == dt.datetime(2026, 3, 27, 9, 0, tzinfo=PARIS)
    assert slot.utcoffset() == dt.timedelta(hours=1)


def test_plan_target_is_monday_after_slot():
    # Créneau samedi 11/07 09:00 → semaine du lundi 13/07.
    assert plan_target_for_slot(dt.datetime(2026, 7, 11, 9, 0)) == dt.date(2026, 7, 13)
    # Créneau tombé un lundi → le lundi SUIVANT (jamais le jour même).
    assert plan_target_for_slot(dt.datetime(2026, 7, 13, 9, 0)) == dt.date(2026, 7, 20)
