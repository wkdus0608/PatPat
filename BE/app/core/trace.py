"""Per-request trace log: one JSON line in logs/trace.jsonl for every request that used the text AI.

A "request" is one background job (generate, draft, revision, journal, ...) or one synchronous AI call made
outside a job (area suggestion, Word layout). Each AI call inside it becomes a step with its input, output,
model, tokens, latency and error. Child names are replaced by their child id, the teacher id by a pseudonym,
and e-mail addresses and phone numbers are masked. API keys and request headers are never passed in here.
"""
import contextvars
import hashlib
import json
import logging
import re
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.database import Database
from app.core.timeutil import new_id

logger = logging.getLogger(__name__)

MAX_TEXT = 2000  # characters kept per string value
# Fields that are not needed to analyse a failure, or that hold more personal detail than the analysis needs.
DROPPED_KEYS = frozenset({"child_profiles", "characteristics", "birth_date", "gender", "recent_notices"})
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<!\d)01[016789][-\s.]?\d{3,4}[-\s.]?\d{4}(?!\d)|(?<!\d)0\d{1,2}-\d{3,4}-\d{4}(?!\d)")

_current: contextvars.ContextVar["Trace | None"] = contextvars.ContextVar("patpat_trace", default=None)


def resolve_commit(repo_dir: Path) -> str:
    try:
        out = subprocess.run(["git", "-C", str(repo_dir), "rev-parse", "--short", "HEAD"],
                             capture_output=True, text=True, timeout=5, check=True)
        return out.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def pseudonym(teacher_id: str | None) -> str | None:
    if not teacher_id:
        return None
    return "u_" + hashlib.sha256(teacher_id.encode()).hexdigest()[:6]


class Trace:
    def __init__(self, *, kind: str, teacher_id: str | None, ref_id: str | None, request_id: str | None = None,
                 input: Any = None):
        self.request_id = request_id or new_id()
        self.kind = kind
        self.teacher_id = teacher_id
        self.ref_id = ref_id
        self.input = input
        self.output: Any = None  # set by the owner of the scope (e.g. the job result)
        self.started_at = datetime.now().astimezone().isoformat(timespec="seconds")
        self._started = time.monotonic()
        self._steps: list[dict] = []
        self._lock = threading.Lock()

    def add_step(self, step: dict) -> None:
        with self._lock:
            self._steps.append(step)

    @property
    def steps(self) -> list[dict]:
        with self._lock:
            return list(self._steps)

    def elapsed_ms(self) -> int:
        return int((time.monotonic() - self._started) * 1000)


class Tracer:
    """Writes trace lines. With an empty path it does nothing (tests and tools that build Settings directly)."""

    def __init__(self, path: str, database: Database, *, commit: str, model: str, rules_hash: str):
        self.path = Path(path) if path else None
        self.database = database
        self.commit = commit
        self.model = model
        self.rules_hash = rules_hash
        self._write_lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self.path is not None

    # --- scopes --------------------------------------------------------------------------------------------------
    @contextmanager
    def scope(self, kind: str, *, teacher_id: str | None, ref_id: str | None = None, request_id: str | None = None,
              input: Any = None) -> Iterator[Trace | None]:
        """Collect the AI steps run inside this block and write one line when it ends (also on error)."""
        if not self.enabled:
            yield None
            return
        trace = Trace(kind=kind, teacher_id=teacher_id, ref_id=ref_id, request_id=request_id, input=input)
        token = _current.set(trace)
        try:
            yield trace
        except Exception as error:
            self._finish(trace, output=trace.output, error=getattr(error, "code", None) or type(error).__name__)
            raise
        else:
            self._finish(trace, output=trace.output, error=None)
        finally:
            _current.reset(token)

    @contextmanager
    def ensure(self, kind: str, *, teacher_id: str | None, ref_id: str | None = None) -> Iterator[None]:
        """Open a scope only when none is active, so a lone AI call outside a job still gets its own line."""
        if _current.get() is not None or not self.enabled:
            yield
            return
        with self.scope(kind, teacher_id=teacher_id, ref_id=ref_id):
            yield

    # --- steps -----------------------------------------------------------------------------------------------------
    def step(self, *, task: str, model: str, input: Any, output: Any, usage: Any, latency_ms: int,
             error: str | None) -> None:
        trace = _current.get()
        if trace is None:
            return
        trace.add_step({
            "task": task,
            "model": model or self.model,
            "input": input,
            "output": output,
            "input_tokens": getattr(usage, "input_tokens", 0),
            "output_tokens": getattr(usage, "output_tokens", 0),
            "cache_read_input_tokens": getattr(usage, "cache_read_input_tokens", 0),
            "latency_ms": latency_ms,
            "error": error,
        })

    # --- writing ---------------------------------------------------------------------------------------------------
    def _finish(self, trace: Trace, *, output: Any, error: str | None) -> None:
        try:
            steps = trace.steps
            step_errors = [step["error"] for step in steps if step["error"]]
            record = {
                "request_id": trace.request_id,
                "ts": trace.started_at,
                "kind": trace.kind,
                "ref_id": trace.ref_id,
                "user": pseudonym(trace.teacher_id),
                "input": trace.input if trace.input is not None else (steps[0]["input"] if steps else None),
                "steps": steps,
                "output": output,
                "commit": self.commit,
                "model": next((step["model"] for step in steps if step["model"]), self.model),
                "prompt_version": f"rules {self.rules_hash[:12]}",
                "latency_ms": trace.elapsed_ms(),
                "error": error or (step_errors[0] if step_errors else None),
            }
            record = self._clean(record, self._names(trace.teacher_id))
            line = json.dumps(record, ensure_ascii=False, default=str)
            with self._write_lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
        except Exception:  # tracing must never change the result of the request
            logger.exception("추적 기록을 남기지 못했습니다.")

    def _names(self, teacher_id: str | None) -> list[tuple[str, str]]:
        if not teacher_id:
            return []
        with self.database.connect() as connection:
            rows = connection.execute("SELECT child_id, name FROM children WHERE teacher_id=?", (teacher_id,)).fetchall()
        pairs = [(row["name"].strip(), row["child_id"]) for row in rows if row["name"] and len(row["name"].strip()) >= 2]
        return sorted(pairs, key=lambda pair: len(pair[0]), reverse=True)

    def _clean(self, value: Any, names: list[tuple[str, str]]) -> Any:
        if isinstance(value, dict):
            return {key: self._clean(item, names) for key, item in value.items() if key not in DROPPED_KEYS}
        if isinstance(value, (list, tuple)):
            return [self._clean(item, names) for item in value]
        if isinstance(value, str):
            for name, child_id in names:
                value = value.replace(name, f"<{child_id}>")
            value = _PHONE.sub("<전화번호>", _EMAIL.sub("<이메일>", value))
            return value if len(value) <= MAX_TEXT else value[:MAX_TEXT] + "…(생략)"
        return value


def carry(fn: Callable) -> Callable:
    """Run `fn` in a worker thread inside the caller's trace (thread pools do not copy context variables)."""
    trace = _current.get()

    def run(*args, **kwargs):
        token = _current.set(trace)
        try:
            return fn(*args, **kwargs)
        finally:
            _current.reset(token)

    return run
