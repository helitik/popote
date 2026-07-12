"""Créneaux des crons hebdo — fonctions pures (le tick complet part en LLM réel,
il se teste au gate via les déclencheurs manuels)."""

import datetime as dt

from app.services.scheduler import last_slot, plan_target_for_slot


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


def test_plan_target_is_monday_after_slot():
    # Créneau samedi 11/07 09:00 → semaine du lundi 13/07.
    assert plan_target_for_slot(dt.datetime(2026, 7, 11, 9, 0)) == dt.date(2026, 7, 13)
    # Créneau tombé un lundi → le lundi SUIVANT (jamais le jour même).
    assert plan_target_for_slot(dt.datetime(2026, 7, 13, 9, 0)) == dt.date(2026, 7, 20)
