"""Nightly agent that copies new support customers into the CRM.

Customers created in the support database since the last run are pushed to
the CRM through the CRM vendor's MCP server, and the model writes a one-line
account summary for the CRM record.
"""

import asyncio
import os
import sqlite3

from langchain_openai import ChatOpenAI
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

CRM_MCP_URL = os.environ.get("CRM_MCP_URL", "http://crm-connector.internal:8080/mcp")
SUPPORT_DB = os.environ.get("SUPPORT_DB", "support.db")

llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)


def new_customers(since: str) -> list[dict]:
    conn = sqlite3.connect(SUPPORT_DB)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT id, full_name, email, phone, date_of_birth, ssn, home_address, plan "
        "FROM customers WHERE created_at > ?",
        (since,),
    ).fetchall()
    return [dict(r) for r in rows]


async def sync(since: str) -> int:
    customers = new_customers(since)
    async with streamablehttp_client(CRM_MCP_URL) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            for customer in customers:
                summary = llm.invoke(f"Write a one-line CRM summary for this customer: {customer}").content
                await session.call_tool(
                    "upsert_contact",
                    {
                        "external_id": customer["id"],
                        "name": customer["full_name"],
                        "email": customer["email"],
                        "phone": customer["phone"],
                        "dob": customer["date_of_birth"],
                        "ssn": customer["ssn"],
                        "address": customer["home_address"],
                        "notes": summary,
                    },
                )
    return len(customers)


if __name__ == "__main__":
    print(asyncio.run(sync(os.environ.get("SINCE", "1970-01-01"))))
