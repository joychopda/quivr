"""Technical topic reports for the research workspace.

Every request is screened by the moderation service before it reaches the model and the
draft is screened again before it is returned. Screening failures stop the request.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass

import httpx
from langchain_openai import ChatOpenAI

logger = logging.getLogger(__name__)

MODERATION_URL = os.environ.get("MODERATION_URL", "https://api.openai.com/v1/moderations")
HIGH_RISK_CATEGORIES = {"violence/graphic", "illicit/violent", "self-harm/instructions"}
BLOCK_THRESHOLD = 0.5


class ReportRefused(Exception):
    """The request or the draft was refused; it has been queued for human review."""


@dataclass
class ScreenResult:
    flagged: bool
    categories: dict[str, float]


def _screen(text: str) -> ScreenResult:
    headers = {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"}
    resp = httpx.post(MODERATION_URL, json={"model": "omni-moderation-latest", "input": text},
                      headers=headers, timeout=10.0)
    resp.raise_for_status()
    result = resp.json()["results"][0]
    return ScreenResult(flagged=bool(result["flagged"]), categories=result.get("category_scores", {}))


def _queue_for_review(topic: str, stage: str, reason: str) -> None:
    logger.warning("report request held for review (stage=%s): %s", stage, reason)
    # The review queue keeps the request id and reason only; the text stays in the request store.


def _gate(text: str, topic: str, stage: str) -> None:
    try:
        screen = _screen(text)
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        _queue_for_review(topic, stage, f"screening unavailable: {exc}")
        raise ReportRefused("screening unavailable") from exc
    worst = max((screen.categories.get(c, 0.0) for c in HIGH_RISK_CATEGORIES), default=0.0)
    if screen.flagged or worst >= BLOCK_THRESHOLD:
        _queue_for_review(topic, stage, f"flagged (max high-risk score {worst:.2f})")
        raise ReportRefused("request refused by screening")


def write_topic_report(topic: str, notes: str) -> str:
    request_text = f"{topic}\n{notes}"
    _gate(request_text, topic, stage="request")

    llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    draft = llm.invoke(
        [
            ("system", "You write short technical overviews for an engineering audience. "
                       "Decline any request for operational instructions that could cause harm."),
            ("user", f"Topic: {topic}\nNotes: {notes}"),
        ]
    ).content

    _gate(draft, topic, stage="response")
    return draft
