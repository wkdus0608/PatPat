"""Every AI call goes through here so token usage, latency, and failures are recorded."""
import logging
import time
from dataclasses import replace

from app.ai.text_privacy import TextPrivacy
from app.ai.types import AIClient, AIError, AIRequest, AIResult, AIUsage
from app.core.database import Database
from app.core.trace import Tracer
from app.core.timeutil import new_id, now_iso

logger = logging.getLogger(__name__)


class AIGateway:
    def __init__(self, client: AIClient, database: Database, rules_hash: str, tracer: Tracer | None = None):
        self.client = client
        self.database = database
        self.rules_hash = rules_hash
        self.tracer = tracer

    @property
    def model(self) -> str:
        return getattr(self.client, "model", "")

    def call(self, request: AIRequest, *, teacher_id: str, session_id: str | None = None,
             protect_text: bool = False, visible_child: str | None = None) -> AIResult:
        if self.tracer is None:
            return self._call(request, teacher_id, session_id, protect_text, visible_child)
        # A call outside a job (e.g. area suggestion) is its own request in the trace log.
        with self.tracer.ensure(request.task.value, teacher_id=teacher_id, ref_id=session_id):
            return self._call(request, teacher_id, session_id, protect_text, visible_child)

    def _call(self, request: AIRequest, teacher_id: str, session_id: str | None,
              protect_text: bool, visible_child: str | None) -> AIResult:
        started = time.monotonic()
        privacy = self.text_privacy(teacher_id, visible_child) if protect_text else None
        outbound = replace(request, user_text=privacy.encode(request.user_text), payload=privacy.encode(request.payload)) if privacy else request
        try:
            result = self.client.complete(outbound)
        except AIError as error:
            self._log(request, teacher_id, session_id, started, AIUsage(), "error", error.code)
            self._trace(request, started, None, AIUsage(), error.code)
            raise
        self._log(request, teacher_id, session_id, started, result.usage, "ok", None)
        self._trace(request, started, result, result.usage, None)
        return replace(result, data=privacy.decode(result.data)) if privacy else result

    def text_privacy(self, teacher_id: str, visible_child: str | None) -> TextPrivacy:
        with self.database.connect() as connection:
            roster = [tuple(row) for row in connection.execute(
                "SELECT child_id, name FROM children WHERE teacher_id=? ORDER BY rowid", (teacher_id,),
            )]
            teacher = connection.execute("SELECT display_name FROM teachers WHERE teacher_id=?", (teacher_id,)).fetchone()
        return TextPrivacy(roster, teacher["display_name"] if teacher else "", visible_child)

    def _trace(self, request: AIRequest, started: float, result: AIResult | None, usage: AIUsage, error: str | None) -> None:
        if self.tracer is None:
            return
        self.tracer.step(
            task=request.task.value, model=(result.model if result else "") or self.model, input=request.payload,
            output=result.data if result else None, usage=usage,
            latency_ms=int((time.monotonic() - started) * 1000), error=error,
        )

    def _log(self, request, teacher_id, session_id, started, usage: AIUsage, status: str, error_code: str | None) -> None:
        try:
            with self.database.connect() as connection:
                connection.execute(
                    "INSERT INTO ai_calls(call_id, teacher_id, session_id, task, model, rules_hash, status, error_code, "
                    "input_tokens, cache_creation_input_tokens, cache_read_input_tokens, output_tokens, latency_ms, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (new_id(), teacher_id, session_id, request.task.value, self.model, self.rules_hash, status, error_code,
                     usage.input_tokens, usage.cache_creation_input_tokens, usage.cache_read_input_tokens,
                     usage.output_tokens, int((time.monotonic() - started) * 1000), now_iso()),
                )
        except Exception:  # logging must never hide the real result or error
            logger.exception("AI 호출 기록에 실패했습니다.")
