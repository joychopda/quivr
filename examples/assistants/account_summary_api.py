"""Account summary API used by the support console.

Returns only what the console renders: display name, plan, open-ticket
count and the model's short summary. The summary prompt is built from
non-identifying fields, and the response model drops anything else.
"""

import logging
import sqlite3

from fastapi import FastAPI, HTTPException
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

logger = logging.getLogger("quivr_core.support")
app = FastAPI(title="account-summary")
llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)


class AccountSummary(BaseModel):
    account_id: str
    display_name: str
    plan: str
    open_tickets: int
    summary: str


@app.get("/accounts/{account_id}/summary", response_model=AccountSummary)
def account_summary(account_id: str) -> AccountSummary:
    conn = sqlite3.connect("support.db")
    row = conn.execute(
        "SELECT id, first_name, plan FROM accounts WHERE id = ?", (account_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no account")
    subjects = [r[0] for r in conn.execute(
        "SELECT subject FROM tickets WHERE account_id = ? AND status = 'open'", (account_id,)
    )]
    logger.info("summary requested account_id=%s open_tickets=%d", account_id, len(subjects))
    summary = llm.invoke(
        f"Plan: {row[2]}. Open ticket subjects: {subjects}. Summarise in two sentences for a support agent."
    ).content
    return AccountSummary(account_id=row[0], display_name=row[1], plan=row[2],
                          open_tickets=len(subjects), summary=summary[:600])
