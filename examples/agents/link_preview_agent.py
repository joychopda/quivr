"""Agent that reads the links in a chat message and summarises them.

The model picks out the URLs worth opening (including ones it thinks are
relevant follow-ups), the agent fetches each page and the model writes a
short summary of what was found.
"""

import json

import requests
from bs4 import BeautifulSoup
from langchain_openai import ChatOpenAI

llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)


def pick_urls(message: str) -> list[str]:
    reply = llm.invoke(
        "List, as a JSON array of strings, the URLs that should be opened to answer this message, "
        "including any related pages you think are useful:\n" + message
    )
    return json.loads(reply.content)


def fetch(url: str) -> str:
    resp = requests.get(url, timeout=15, allow_redirects=True)
    return BeautifulSoup(resp.text, "html.parser").get_text(" ", strip=True)[:8000]


def preview(message: str) -> str:
    pages = {url: fetch(url) for url in pick_urls(message)}
    reply = llm.invoke(f"Summarise these pages for the user:\n{json.dumps(pages)}")
    return reply.content
