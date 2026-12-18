"""Gọi Gemini API (Google) với các khung hình của video → InsightResult.

Cùng prompt, cùng schema đầu ra với Claude (app/llm/client.py); chọn bằng LLM_PROVIDER.
GEMINI_MODEL nhận danh sách cách nhau bởi dấu phẩy: model đầu quá tải / quá chậm
(503, 504, 429, hết thời gian) thì thử ngay model kế tiếp.
"""

import asyncio
import json
import logging
import time

import httpx
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from app.llm.client import Analysis, LLMError, TransientLLMError, VideoCallBudget
from app.llm.prompts import OUTPUT_SCHEMA, PROMPT_VERSION, SYSTEM_PROMPT, context_text
from app.schemas.insight import InsightResult

# Dừng vì bộ lọc nội dung / bản quyền → không thử lại
_BLOCKED = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION", "IMAGE_SAFETY"}
log = logging.getLogger(__name__)


def build_parts(context, frames, duration_seconds, quality_notes, evidence) -> list[types.Part]:
    parts = [types.Part.from_text(text=context_text(context, duration_seconds, quality_notes, evidence))]
    for frame in frames:
        parts.append(types.Part.from_text(text=f"Giây {frame.t:.1f}:"))
        parts.append(types.Part.from_bytes(data=frame.jpeg, mime_type="image/jpeg"))
    parts.append(
        types.Part.from_text(text="Hãy viết nhận xét cho ba mẹ theo đúng nguyên tắc và định dạng JSON.")
    )
    return parts


class GeminiVideoAnalyzer:
    def __init__(
        self,
        model: str,
        api_key: str,
        client: genai.Client | None = None,
        timeout_seconds: float = 90,
        video_fallback_model: str = "",
    ):
        self.models = [m.strip() for m in model.split(",") if m.strip()]
        fallback = video_fallback_model.strip()
        self.video_models = list(dict.fromkeys([*self.models[:1], fallback, *self.models[1:]]))
        self.video_models = [model for model in self.video_models if model][:2]
        self.api_key = api_key
        self.timeout_ms = int(timeout_seconds * 1000)
        self._client = client
        self._injected_client = client

    @property
    def client(self) -> genai.Client:
        # Tạo khi cần để service vẫn khởi động được khi chưa cấu hình khóa
        if self._client is None:
            if not self.api_key:
                raise LLMError("Chưa cấu hình GEMINI_API_KEY cho ai-service")
            self._client = genai.Client(api_key=self.api_key)
        return self._client

    def analyze(self, context, frames, duration_seconds, quality_notes, evidence,
                *, budget: VideoCallBudget | None = None) -> Analysis:
        parts = build_parts(context, frames, duration_seconds, quality_notes, evidence)
        return self.generate(SYSTEM_PROMPT, parts, OUTPUT_SCHEMA, InsightResult, PROMPT_VERSION,
                             budget=budget)

    def generate_text(self, system: str, text: str, schema: dict,
                      result_type: type[BaseModel], prompt_version: str) -> Analysis:
        parts = [types.Part.from_text(text=text)]
        return self.generate(system, parts, schema, result_type, prompt_version)

    def generate(self, system: str, parts: list[types.Part], schema: dict,
                 result_type: type[BaseModel], prompt_version: str,
                 *, budget: VideoCallBudget | None = None) -> Analysis:
        """Một lượt gọi Gemini với structured output → result_type, thử lần lượt các model."""
        contents = [types.Content(role="user", parts=parts)]
        models = self.video_models if budget is not None else self.models
        last_transient = None
        for i, model in enumerate(models):
            timeout_ms = int(budget.timeout(30) * 1000) if budget else self.timeout_ms
            started = time.monotonic()
            outcome = "done"
            try:
                return self._generate(model, contents, system, schema, result_type, prompt_version,
                                      timeout_ms=timeout_ms, single_attempt=budget is not None,
                                      minimal_thinking=budget is not None and i > 0 and model == "gemini-3.6-flash")
            except TransientLLMError as exc:
                outcome = getattr(exc.__cause__, "code", None) or type(exc.__cause__ or exc).__name__
                if i == len(models) - 1:
                    raise  # hết model dự phòng: worker xếp lịch thử lại
                last_transient = exc
            except LLMError as exc:
                outcome = getattr(exc.__cause__, "code", None) or type(exc).__name__
                if budget is not None and last_transient is not None and outcome in (403, 404):
                    raise last_transient from exc
                raise
            except Exception as exc:
                outcome = getattr(exc.__cause__, "code", None) or type(exc).__name__
                raise
            finally:
                if budget is not None:
                    log.info("video_ai job=%s phase=model model=%s outcome=%s elapsed_ms=%d timeout_ms=%d",
                             budget.job_id, model, outcome, (time.monotonic() - started) * 1000, timeout_ms)
        raise LLMError("Chưa cấu hình GEMINI_MODEL")

    def _generate(self, model: str, contents, system: str, schema: dict,
                  result_type: type[BaseModel], prompt_version: str,
                  *, timeout_ms: int, single_attempt: bool, minimal_thinking: bool) -> Analysis:
        http_options = types.HttpOptions(timeout=timeout_ms)
        if single_attempt:
            http_options.retry_options = types.HttpRetryOptions(attempts=1)
        request = dict(
            model=model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                response_json_schema=schema,
                max_output_tokens=16000,
                http_options=http_options,
                thinking_config=types.ThinkingConfig(thinking_level="MINIMAL") if minimal_thinking else None,
            ),
        )
        try:
            if single_attempt:
                response = asyncio.run(self._request_with_deadline(request, timeout_ms / 1000))
            else:
                response = self.client.models.generate_content(**request)
        except TimeoutError as e:
            raise TransientLLMError("Gemini video call deadline exceeded") from e
        except errors.ServerError as e:  # 5xx, gồm 503 quá tải
            raise TransientLLMError(f"{e.code}: {e.message}") from e
        except errors.ClientError as e:
            if e.code == 429:
                raise TransientLLMError(f"429: {e.message}") from e
            if e.code in (400, 401, 403) and "api key" in str(e).lower():
                raise LLMError("GEMINI_API_KEY sai, hết hạn hoặc chưa bật Gemini API") from e
            raise LLMError(f"{e.code}: {e.message}") from e
        except httpx.TransportError as e:
            raise TransientLLMError(f"Mất kết nối tới Gemini: {e}") from e

        feedback = response.prompt_feedback
        if feedback is not None and feedback.block_reason:
            raise LLMError(f"Gemini chặn yêu cầu: {feedback.block_reason}")
        candidate = response.candidates[0] if response.candidates else None
        reason = getattr(candidate.finish_reason, "name", str(candidate.finish_reason)) if candidate else None
        if reason in _BLOCKED:
            raise LLMError(f"Gemini từ chối yêu cầu này ({reason})")
        if reason == "MAX_TOKENS":
            raise LLMError("Phản hồi bị cắt do vượt max_output_tokens")
        if not response.text:
            raise LLMError("Phản hồi không có nội dung")
        try:
            result = result_type.model_validate(json.loads(response.text))
        except (json.JSONDecodeError, ValidationError) as e:
            raise LLMError(f"Đầu ra không đúng định dạng: {e}") from e

        meta = response.usage_metadata
        usage = {
            "input_tokens": getattr(meta, "prompt_token_count", None),
            "output_tokens": getattr(meta, "candidates_token_count", None),
            "thinking_tokens": getattr(meta, "thoughts_token_count", None),
            "response_id": getattr(response, "response_id", None),
        }
        return Analysis(
            result=result,
            model=getattr(response, "model_version", None) or model,
            prompt_version=prompt_version,
            usage=usage,
        )

    async def _request_with_deadline(self, request: dict, timeout: float):
        client = self._injected_client
        if client is None:
            if not self.api_key:
                raise LLMError("Chưa cấu hình GEMINI_API_KEY cho ai-service")
            client = genai.Client(api_key=self.api_key, http_options=request["config"].http_options)
        async with asyncio.timeout(timeout), client.aio as api:
            return await api.models.generate_content(**request)
