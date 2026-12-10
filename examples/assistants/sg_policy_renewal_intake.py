"""Renewal intake assistant for the Singapore health-insurance team.

Uploaded renewal forms are redacted before the model sees them: NRIC/FIN
numbers, Singapore mobile and landline numbers, postal codes, emails and
dates of birth are replaced with placeholders. Only the redacted text is
sent to the model or stored.
"""

import re

from fastapi import FastAPI, File, UploadFile
from langchain_openai import ChatOpenAI

app = FastAPI(title="sg-renewal-intake")
llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)

SG_PATTERNS = {
    "NRIC_FIN": re.compile(r"\b[STFGM]\d{7}[A-Z]\b", re.I),
    "SG_PHONE": re.compile(r"(?:\+65[\s-]?)?\b[3689]\d{3}[\s-]?\d{4}\b"),
    "SG_POSTAL": re.compile(r"\b(?:Singapore\s*)?\d{6}\b", re.I),
    "EMAIL": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "DOB": re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-](?:19|20)\d{2}\b"),
}


def redact_sg(text: str) -> str:
    for label, pattern in SG_PATTERNS.items():
        text = pattern.sub(f"[{label}]", text)
    return text


@app.post("/renewals/intake")
async def intake(form: UploadFile = File(...)) -> dict:
    raw = (await form.read()).decode("utf-8", errors="replace")
    redacted = redact_sg(raw)
    extraction = await llm.ainvoke(
        "From this renewal form, extract plan, rider changes and requested start date as JSON:\n\n" + redacted
    )
    return {"extraction": extraction.content}
