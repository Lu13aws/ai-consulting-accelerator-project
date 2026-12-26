"""Counts every model call for the monitoring page of the AI platform (platform.bridging-data.com/monitoring).

One row per call: step, model, tokens, time, error class. Never the prompt, the answer or the case.
The rows go to chat_request_metrics in the platform database; the CleanupAgent deletes them after 12 months.
"""

import asyncio
import logging
import time

from aiplatform.llm import LLMProvider, LLMResponse, Message
from aiplatform.storage.database import AsyncSessionLocal
from aiplatform.storage.usage_models import ChatRequestMetric

logger = logging.getLogger(__name__)

APP = "consulting"
FRAMEWORK_QUESTION = "framework_question"
OTHER = "other"

# Skill -> step on the monitoring page (at most 20 characters). Skills outside the flow count as "other".
_STEPS = {
    "consulting.change-impact": "analysis",
    "consulting.structure-business-problem": "analysis",
    "consulting.open-questions": "questions",
    "consulting.refine-analysis": "refinement",
    "consulting.quantify-business-case": "business_case",
    "consulting.structure-backlog": "backlog",
    "consulting.match-tickets": "ticket_comparison",
}

_SAVE_TIMEOUT_SECONDS = 2.0


def step_of(skill_name: str) -> str:
    return _STEPS.get(skill_name, OTHER)


async def _save(row: ChatRequestMetric) -> None:
    """Own transaction, so a rolled-back request is still counted. Never raises."""
    try:
        async with asyncio.timeout(_SAVE_TIMEOUT_SECONDS), AsyncSessionLocal() as session, session.begin():
            session.add(row)
    except Exception:
        logger.exception("Could not save usage")


async def complete(provider: LLMProvider, step: str, messages: list[Message], **options) -> LLMResponse:
    """provider.complete(), counted. Saved before returning, because Lambda freezes after the response."""
    started = time.perf_counter()

    def row(status: str, **values) -> ChatRequestMetric:
        elapsed = round((time.perf_counter() - started) * 1000)
        return ChatRequestMetric(app=APP, source=step, status=status, duration_ms=elapsed, **values)

    try:
        response = await provider.complete(messages, **options)
    except Exception as exc:
        await _save(row(
            "error", error_type=type(exc).__name__[:100], model=provider.default_chat_model,
            input_tokens=0, output_tokens=0,
        ))
        raise
    await _save(row(
        "answered", model=response.model,
        input_tokens=response.input_tokens, output_tokens=response.output_tokens,
    ))
    return response
