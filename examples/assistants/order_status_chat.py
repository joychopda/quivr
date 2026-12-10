"""Chainlit console where support staff chat about a customer's orders.

The customer card shows masked contact details only (last four digits of
the card and phone, first letter of the email), and the assistant is given
the same masked view.
"""

import sqlite3

import chainlit as cl
from langchain_openai import ChatOpenAI

llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}"


def mask_tail(value: str, keep: int = 4) -> str:
    digits = "".join(ch for ch in value if ch.isdigit())
    return "*" * max(len(digits) - keep, 0) + digits[-keep:]


def load_customer(account_id: str) -> dict:
    conn = sqlite3.connect("support.db")
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT first_name, email, phone, card_number FROM accounts WHERE id = ?", (account_id,)).fetchone()
    return {
        "first_name": row["first_name"],
        "email": mask_email(row["email"]),
        "phone": mask_tail(row["phone"]),
        "card": mask_tail(row["card_number"]),
    }


@cl.on_chat_start
async def start():
    res = await cl.AskUserMessage(content="Account id?", timeout=120).send()
    customer = load_customer(res["output"].strip())
    cl.user_session.set("customer", customer)
    await cl.Message(
        content=f"**{customer['first_name']}** · {customer['email']} · phone {customer['phone']} · card {customer['card']}"
    ).send()


@cl.on_message
async def on_message(message: cl.Message):
    customer = cl.user_session.get("customer")
    reply = await llm.ainvoke(f"Customer (masked): {customer}\n\nStaff question: {message.content}")
    await cl.Message(content=reply.content).send()
