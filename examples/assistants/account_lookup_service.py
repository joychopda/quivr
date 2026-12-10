"""Account lookup API used by the support console.

Agents type an email or phone number; the service finds the account, asks
the model for a short "what is going on with this customer" summary and
returns everything to the console.
"""

import logging
import sqlite3

from fastapi import FastAPI, HTTPException
from langchain_openai import ChatOpenAI

logger = logging.getLogger("quivr_core.support")
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="account-lookup")
llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)


def _db() -> sqlite3.Connection:
    conn = sqlite3.connect("support.db")
    conn.row_factory = sqlite3.Row
    return conn


@app.get("/accounts/lookup")
def lookup(q: str) -> dict:
    logger.info("account lookup requested for %s", q)
    with _db() as conn:
        row = conn.execute("SELECT * FROM accounts WHERE email = ? OR phone = ?", (q, q)).fetchone()
        if row is None:
            raise HTTPException(404, "no account")
        account = dict(row)
        tickets = [dict(t) for t in conn.execute("SELECT * FROM tickets WHERE account_id = ?", (account["id"],))]
    logger.info(
        "found account id=%s name=%s email=%s phone=%s dob=%s card=%s",
        account["id"], account["full_name"], account["email"], account["phone"],
        account["date_of_birth"], account["card_number"],
    )
    completion = llm.invoke(f"Summarise this customer's situation for a support agent.\nAccount: {account}\nTickets: {tickets}")
    return {
        "account": account,
        "tickets": tickets,
        "summary": completion.content,
        "model_response": completion.response_metadata,
    }
