"""
DF-19 — background & scheduled jobs.

Large files (exports, report packs, funding packs), snapshots, reconciliations and document
archiving run as `ControlJob`s so the panel never waits on them:

* `enqueue()` stores the job and, once the transaction commits, starts it immediately in a
  background thread (so a small export is usually ready in seconds).
* `manage.py run_control_jobs` (cron, every minute on the server) picks up anything still
  queued — e.g. after a restart — re-queues jobs stuck "running" for too long, and fires the
  due report schedules, the daily snapshot and the nightly reconciliation.
* Claiming uses `SELECT … FOR UPDATE SKIP LOCKED`, so the thread and the cron can never run
  the same job twice.

Handlers register with `@handler(kind)` and receive the job; they set `job.file`,
`job.row_count`, `job.result` and may call `progress(job, n)`.
"""
from __future__ import annotations

import logging
import threading
import traceback
from datetime import timedelta

from django.conf import settings
from django.db import close_old_connections, connection, transaction
from django.utils import timezone

from .models import ControlJob

log = logging.getLogger(__name__)

HANDLERS: dict[str, callable] = {}
STUCK_AFTER = timedelta(minutes=10)   # no heartbeat for this long → the worker died
HEARTBEAT_EVERY = 60  # seconds
MAX_ATTEMPTS = 3


DONE_HOOKS: dict[str, callable] = {}
FAILED_HOOKS: dict[str, callable] = {}


def handler(kind):
    def deco(fn):
        HANDLERS[kind] = fn
        return fn
    return deco


def on_done(kind):
    """Runs once a job of this kind is recorded as done by the run that owns it (never by a superseded one)."""
    def deco(fn):
        DONE_HOOKS[kind] = fn
        return fn
    return deco


def on_failed(kind):
    """Runs once a job of this kind is recorded as failed (by its run, or after the worker stopped three times)."""
    def deco(fn):
        FAILED_HOOKS[kind] = fn
        return fn
    return deco


def _after(job):
    hook = (DONE_HOOKS if job.status == ControlJob.Status.DONE else FAILED_HOOKS).get(job.kind)
    if hook is None:
        return
    try:
        hook(job)
    except Exception:  # noqa: BLE001 — a notice never changes the job's outcome
        log.exception("Control job %s: after-%s hook failed", job.pk, job.status)


def _load_handlers():
    # Handlers live next to the features they serve; importing registers them.
    from . import job_handlers  # noqa: F401


FILE_KINDS = ("export", "funding_pack", "scheduled_report")


def _modes_for(user) -> dict:
    """How a file built now for `user` shows each data category — kept with the job so a later
    download is refused if the person's role no longer sees that much."""
    from .exports import ExportError, export_grant
    from .permissions import file_modes, grant_for

    g = grant_for(user)
    if g is None:
        return {}
    try:
        return file_modes(export_grant(g))
    except ExportError:
        return file_modes(g)


def enqueue(kind, *, params=None, user=None, title="", start_now=True) -> ControlJob:
    params = dict(params or {})
    if kind in FILE_KINDS and user is not None:
        params["_modes"] = _modes_for(user)
    job = ControlJob.objects.create(kind=kind, params=params, requested_by=user, title=title[:255])
    if start_now and getattr(settings, "CONTROL_JOBS_THREAD", True):
        transaction.on_commit(lambda: _kick(job.pk), robust=True)
    return job


def _kick(job_id):
    def target():
        try:
            run_job(job_id)
        finally:
            connection.close()

    threading.Thread(target=target, name=f"control-job-{job_id}", daemon=True).start()


def progress(job, percent):
    percent = max(0, min(100, int(percent)))
    if percent != job.progress:
        job.progress = percent
        ControlJob.objects.filter(pk=job.pk).update(progress=percent)


def _claim(job_id=None):
    with transaction.atomic():
        qs = ControlJob.objects.select_for_update(skip_locked=True).filter(status=ControlJob.Status.QUEUED)
        if job_id is not None:
            qs = qs.filter(pk=job_id)
        job = qs.order_by("created_at").first()
        if job is None:
            return None
        job.status = ControlJob.Status.RUNNING
        job.started_at = job.heartbeat_at = timezone.now()
        job.attempts += 1
        job.error = ""
        job.save(update_fields=["status", "started_at", "heartbeat_at", "attempts", "error"])
        return job


class _Heartbeat:
    """Touches heartbeat_at every minute while a job runs (separate thread + connection)."""

    def __init__(self, job):
        self.job_id, self.attempt = job.pk, job.attempts
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"control-hb-{job.pk}", daemon=True)

    def _run(self):
        try:
            while not self._stop.wait(HEARTBEAT_EVERY):
                ControlJob.objects.filter(pk=self.job_id, attempts=self.attempt,
                                          status=ControlJob.Status.RUNNING).update(heartbeat_at=timezone.now())
        finally:
            connection.close()

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join(timeout=5)


def _execute(job):
    _load_handlers()
    from .datasets.base import LANG

    LANG.set("en")  # a job starts neutral; each file reads its rows in its own language (exports.collect)
    fn = HANDLERS.get(job.kind)
    try:
        if fn is None:
            raise RuntimeError(f"No handler for job kind '{job.kind}'.")
        from . import audit

        with _Heartbeat(job), audit.acting_as(job.requested_by, "system"):
            fn(job)
    except Exception as exc:  # recorded on the job, never raised to the caller
        log.exception("Control job %s failed", job.pk)
        job.status = ControlJob.Status.FAILED
        job.error = f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=6)}"[:4000]
    else:
        job.status = ControlJob.Status.DONE
        job.progress = 100
    job.finished_at = timezone.now()
    # Compare-and-set: only the run that owns the current attempt may finish the job (a run
    # that was presumed dead and superseded must not overwrite the newer run's result).
    owned = ControlJob.objects.filter(pk=job.pk, attempts=job.attempts, status=ControlJob.Status.RUNNING).update(
        status=job.status, progress=job.progress, error=job.error, finished_at=job.finished_at,
        file=job.file.name if job.file else "", file_name=job.file_name, row_count=job.row_count,
        result=job.result, title=job.title,
    )
    if not owned:
        log.warning("Control job %s attempt %s finished after being superseded — result discarded",
                    job.pk, job.attempts)
    else:
        _after(job)
    return job


def run_job(job_id):
    if not connection.in_atomic_block:  # a worker refreshes its connection; never inside a transaction
        close_old_connections()
    job = _claim(job_id)
    return _execute(job) if job else None


def requeue_stuck() -> int:
    cutoff = timezone.now() - STUCK_AFTER
    from django.db.models import Q

    stuck = ControlJob.objects.filter(status=ControlJob.Status.RUNNING).filter(
        Q(heartbeat_at__lt=cutoff) | Q(heartbeat_at__isnull=True, started_at__lt=cutoff))
    n = 0
    for job in stuck:
        if job.attempts >= MAX_ATTEMPTS:
            job.status = ControlJob.Status.FAILED
            job.error = (job.error or "") + "\nStopped: the worker stopped responding three times."
            job.finished_at = timezone.now()
        else:
            job.status = ControlJob.Status.QUEUED
        # only if the run did not finish it in the meantime (it may have been slow, not dead)
        moved = ControlJob.objects.filter(pk=job.pk, status=ControlJob.Status.RUNNING, attempts=job.attempts).update(
            status=job.status, error=job.error, finished_at=job.finished_at)
        if not moved:
            continue
        if job.status == ControlJob.Status.FAILED:
            _load_handlers()
            _after(job)
        n += 1
    return n


def run_pending(limit=50) -> int:
    done = 0
    while done < limit:
        job = _claim()
        if job is None:
            break
        _execute(job)
        done += 1
    return done
