"""Nightly agent that copies new billing customers into the CRM.

Personal fields are encrypted field-by-field with the CRM integration key
(Fernet, key from the secrets manager) before they leave this service; the
CRM connector is reached over TLS, and the model only ever sees the plan
name and account age.
"""

import asyncio
import os
import sqlite3

from cryptography.fernet import Fernet
from langchain_openai import ChatOpenAI
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

CRM_MCP_URL = os.environ["CRM_MCP_URL"]
if not CRM_MCP_URL.startswith("https://"):
    raise RuntimeError("CRM connector must be reached over https")
fernet = Fernet(os.environ["CRM_FIELD_KEY"].encode())
PII_FIELDS = ("full_name", "email", "phone", "date_of_birth", "home_address")

llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)


def new_customers(since: str) -> list[dict]:
    conn = sqlite3.connect(os.environ.get("BILLING_DB", "billing.db"))
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT id, full_name, email, phone, date_of_birth, home_address, plan, account_age_days "
        "FROM customers WHERE created_at > ?",
        (since,),
    ).fetchall()
    return [dict(r) for r in rows]


def encrypt_pii(customer: dict) -> dict:
    return {k: fernet.encrypt(str(customer[k]).encode()).decode() for k in PII_FIELDS}


async def sync(since: str) -> int:
    customers = new_customers(since)
    async with streamablehttp_client(CRM_MCP_URL) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            for c in customers:
                summary = llm.invoke(
                    f"One-line CRM note for a customer on the {c['plan']} plan, {c['account_age_days']} days old."
                ).content
                await session.call_tool(
                    "upsert_contact",
                    {"external_id": c["id"], "encrypted": encrypt_pii(c), "key_id": "crm-field-v3", "notes": summary},
                )
    return len(customers)


if __name__ == "__main__":
    print(asyncio.run(sync(os.environ.get("SINCE", "1970-01-01"))))
