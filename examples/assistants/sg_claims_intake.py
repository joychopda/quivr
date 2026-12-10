"""Claims intake assistant for the Singapore health-insurance team.

Policyholders upload their claim form (PDF or text) in the portal; the
assistant reads it, fills the claim fields and drafts the acknowledgement
email.
"""

import json

from fastapi import FastAPI, File, UploadFile
from langchain_openai import ChatOpenAI
from pypdf import PdfReader

app = FastAPI(title="sg-claims-intake")
llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)

FIELDS = ["claimant_name", "nric", "date_of_birth", "mobile", "address", "postal_code",
          "hospital", "admission_date", "diagnosis", "amount_sgd"]


def _text_of(upload: UploadFile) -> str:
    if upload.filename.lower().endswith(".pdf"):
        return "\n".join(page.extract_text() or "" for page in PdfReader(upload.file).pages)
    return upload.file.read().decode("utf-8", errors="replace")


@app.post("/claims/intake")
async def intake(form: UploadFile = File(...)) -> dict:
    claim_text = _text_of(form)
    extraction = await llm.ainvoke(
        "Extract these fields from the claim form as JSON: " + ", ".join(FIELDS) + "\n\n" + claim_text
    )
    fields = json.loads(extraction.content)
    email = await llm.ainvoke(f"Draft a short acknowledgement email for this claim: {fields}")
    return {"fields": fields, "acknowledgement": email.content}
