"""Build a question-answering brain from a user's uploaded documents.

Uploaded text is passed through Presidio before it is chunked: names,
emails, phone numbers, government ids, card numbers and addresses are
replaced with typed placeholders, so the brain never stores the originals.
"""

import tempfile
from pathlib import Path

from presidio_analyzer import AnalyzerEngine
from presidio_anonymizer import AnonymizerEngine

from quivr_core import Brain

ENTITIES = ["PERSON", "EMAIL_ADDRESS", "PHONE_NUMBER", "US_SSN", "CREDIT_CARD",
            "IBAN_CODE", "LOCATION", "DATE_TIME", "US_PASSPORT", "IP_ADDRESS"]
analyzer = AnalyzerEngine()
anonymizer = AnonymizerEngine()


def redact(text: str) -> str:
    findings = analyzer.analyze(text=text, entities=ENTITIES, language="en")
    return anonymizer.anonymize(text=text, analyzer_results=findings).text


def brain_from_uploads(paths: list[str]) -> Brain:
    workdir = Path(tempfile.mkdtemp(prefix="quivr-upload-"))
    redacted_paths = []
    for p in paths:
        text = Path(p).read_text(encoding="utf-8", errors="replace")
        out = workdir / Path(p).name
        out.write_text(redact(text), encoding="utf-8")
        redacted_paths.append(str(out))
    return Brain.from_files(name="user_brain", file_paths=redacted_paths)
