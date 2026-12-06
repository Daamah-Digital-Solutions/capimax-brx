"""Due-work dispatcher used by run_control_jobs. Each recurring feature registers a
`(name, is_due(now) -> bool, enqueue(now))` pair here; report schedules, the daily
snapshot and the nightly reconciliation plug in as they are built."""
from __future__ import annotations

from django.utils import timezone

RECURRING: list = []


def recurring(name):
    def deco(fn_pair):
        RECURRING.append((name, *fn_pair))
        return fn_pair
    return deco


def fire_due(now=None) -> int:
    now = now or timezone.now()
    fired = 0
    for _name, is_due, enqueue in list(RECURRING):
        if is_due(now):
            enqueue(now)
            fired += 1
    return fired
