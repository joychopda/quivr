"""Chainlit console where support staff chat about a customer's account.

Staff open a profile by account id; the profile card is shown at the top of
the conversation and the assistant answers questions about the account.
"""

import sqlite3

import chainlit as cl
from langchain_openai import ChatOpenAI

llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)


def load_profile(account_id: str) -> dict:
    conn = sqlite3.connect("support.db")
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT full_name, email, phone, ssn, card_number, home_address FROM accounts WHERE id = ?",
        (account_id,),
    ).fetchone()
    return dict(row)


@cl.on_chat_start
async def start():
    res = await cl.AskUserMessage(content="Account id?", timeout=120).send()
    profile = load_profile(res["output"].strip())
    cl.user_session.set("profile", profile)
    card = (
        f"**{profile['full_name']}**\n"
        f"Email: {profile['email']}  \n"
        f"Phone: {profile['phone']}  \n"
        f"SSN: {profile['ssn']}  \n"
        f"Card on file: {profile['card_number']}  \n"
        f"Address: {profile['home_address']}"
    )
    await cl.Message(content=card).send()


@cl.on_message
async def on_message(message: cl.Message):
    profile = cl.user_session.get("profile")
    reply = await llm.ainvoke(f"Customer profile: {profile}\n\nStaff question: {message.content}")
    await cl.Message(content=reply.content).send()
