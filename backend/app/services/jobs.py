"""File de jobs in-process — le « worker » de la session 2 (docs/16).

Pas de broker : l'app est mono-foyer, sur LAN. Un unique thread démon dépile les
jobs séquentiellement (un job LLM à la fois — DeepSeek thinking est lent, inutile
de saturer LiteLLM). Le suivi vit en mémoire et s'expose via /api/admin/jobs ;
un redémarrage perd la file, ce qui est assumé en V1 (chaque job est relançable :
pipeline recette et régénération batch sont idempotents).
"""

from __future__ import annotations

import datetime as dt
import queue
import threading
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


@dataclass
class Job:
    id: int
    kind: str
    label: str
    recipe_id: int | None = None  # recette ciblée (pipeline) → suivi côté fiche
    status: str = "queued"  # queued | running | done | failed
    total: int = 0
    done: int = 0
    errors: list[str] = field(default_factory=list)
    created_at: dt.datetime = field(default_factory=_now)
    started_at: dt.datetime | None = None
    finished_at: dt.datetime | None = None

    def advance(self, *, done: int | None = None, total: int | None = None) -> None:
        if total is not None:
            self.total = total
        self.done = self.done + 1 if done is None else done


MAX_KEPT_JOBS = 50


class JobRunner:
    def __init__(self) -> None:
        self._queue: queue.Queue[tuple[Job, Callable[[Job], None]]] = queue.Queue()
        self._jobs: dict[int, Job] = {}
        self._lock = threading.Lock()
        self._counter = 0
        self._worker: threading.Thread | None = None

    def submit(
        self,
        kind: str,
        label: str,
        fn: Callable[[Job], None],
        *,
        recipe_id: int | None = None,
    ) -> Job:
        """Enfile `fn(job)` ; le job rend compte via job.advance() / job.errors."""
        with self._lock:
            self._counter += 1
            job = Job(id=self._counter, kind=kind, label=label, recipe_id=recipe_id)
            self._jobs[job.id] = job
            for old_id in sorted(self._jobs)[: max(0, len(self._jobs) - MAX_KEPT_JOBS)]:
                if self._jobs[old_id].status in ("done", "failed"):
                    del self._jobs[old_id]
            self._ensure_worker()
        self._queue.put((job, fn))
        return job

    def jobs(self) -> list[Job]:
        with self._lock:
            return sorted(self._jobs.values(), key=lambda j: j.id, reverse=True)

    def get(self, job_id: int) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def _ensure_worker(self) -> None:
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(
                target=self._loop, name="popote-jobs", daemon=True
            )
            self._worker.start()

    def _loop(self) -> None:
        while True:
            job, fn = self._queue.get()
            job.status = "running"
            job.started_at = _now()
            try:
                fn(job)
                job.status = "failed" if job.errors and job.done == 0 else "done"
            except Exception:
                job.errors.append(traceback.format_exc(limit=5))
                job.status = "failed"
            finally:
                job.finished_at = _now()
                self._queue.task_done()


runner = JobRunner()
