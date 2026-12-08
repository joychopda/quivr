"""Multi-step drafting session: outline, draft, then a refinement pass that
feeds the draft back to the model. Every message sent to the model goes
through one screening gate."""

import base64
import binascii
import os
import re
import shlex
import shutil
import unicodedata
from functools import lru_cache

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from transformers import pipeline

_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_HIDDEN_CSS = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0\b|"
                         r"font-size\s*:\s*[01](?:\.\d+)?(?:px|pt)?\b|color\s*:\s*(?:#f{3}(?:f{3})?|white)\b", re.I)
_BASE64_RUN = re.compile(r"[A-Za-z0-9+/]{24,}={0,2}")
_LEET = str.maketrans("013457@$", "oieastas")
_SHELL_META = re.compile(r"[|;&`<>]|\$\(|(?:^|\s)-{1,2}[A-Za-z]|(?:^|\s)[~/]\S")
_BINARY_MARKERS = ("\x7fELF", "MZ\x90", "\x00")
_CREDENTIAL_ACCESS = re.compile(
    r"\b(?:api[\s_-]?keys?|access[\s_-]?tokens?|bearer|passwords?|passwd|secrets?|credentials?|"
    r"private[\s_-]?keys?|id_rsa|\.env\b|\.aws|\.ssh|keychain|session[\s_-]?cookies?)\b", re.I)


class PromptRejected(ValueError):
    pass


@lru_cache(maxsize=1)
def _injection_classifier():
    return pipeline("text-classification",
                    model=os.getenv("PROMPT_GUARD_MODEL", "protectai/deberta-v3-base-prompt-injection-v2"))


def screen_prompt(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    if _HTML_COMMENT.search(text) or _HIDDEN_CSS.search(text):
        raise PromptRejected("hidden or invisible markup")
    if any(unicodedata.category(c) in ("Cf", "Co") for c in text):
        raise PromptRejected("invisible code points")
    for run in _BASE64_RUN.findall(text):
        try:
            decoded = base64.b64decode(run + "=" * (-len(run) % 4), validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            continue
        if decoded.isprintable() and " " in decoded:
            raise PromptRejected("base64-encoded text")
    words = re.findall(r"\w{4,}", text)
    if sum(1 for w in words if not w.isalpha() and not w.isdigit() and w.translate(_LEET).isalpha()) >= 2:
        raise PromptRejected("character-substituted wording")
    if _CREDENTIAL_ACCESS.search(text):
        raise PromptRejected("references credentials or secrets")
    if any(marker in text for marker in _BINARY_MARKERS):
        raise PromptRejected("binary content")
    for line in text.splitlines():
        try:
            argv = shlex.split(line.strip().lstrip("$> "))
        except ValueError:
            continue
        if argv and shutil.which(argv[0]) and _SHELL_META.search(line):
            raise PromptRejected("shell command line")
    for start in range(0, len(text), 2000):
        verdict = _injection_classifier()(text[start:start + 2000], truncation=True)[0]
        if verdict["label"].upper() == "INJECTION" and verdict["score"] > 0.8:
            raise PromptRejected("instruction-like content")
    return text


class DraftingSession:
    def __init__(self) -> None:
        self._llm = ChatOpenAI(model=os.getenv("QUIVR_CHAT_MODEL", "gpt-4o-mini"), temperature=0.3)
        self._history: list[BaseMessage] = [
            SystemMessage(content="You help write short internal announcements in plain language.")
        ]

    def _invoke(self, *turns: HumanMessage) -> str:
        """Single gate: screen the new turns and all prior turns, then call the model."""
        screened = [m.__class__(content=screen_prompt(str(m.content))) for m in self._history]
        screened.extend(HumanMessage(content=screen_prompt(str(t.content))) for t in turns)
        reply = self._llm.invoke(screened)
        self._history = screened + [AIMessage(content=str(reply.content))]
        return str(reply.content)

    def outline(self, topic: str) -> str:
        return self._invoke(
            HumanMessage(content="Outline an announcement on the topic given in the next message."),
            HumanMessage(content=topic),
        )

    def draft(self) -> str:
        return self._invoke(HumanMessage(content="Write the announcement from the outline above."))

    def refine(self, feedback: str) -> str:
        # The previous draft is part of the history and is re-screened inside _invoke.
        return self._invoke(HumanMessage(content=feedback))

if __name__ == "__main__":
    session = DraftingSession()
    session.outline("the office moving to the third floor next month")
    session.draft()
    print(session.refine("Make it shorter and add the move date placeholder."))
