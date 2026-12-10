"""Agent that opens documentation links mentioned in a chat message.

Only https URLs on the documentation hosts below are fetched; hosts that
resolve to private, loopback or link-local addresses are refused, and
redirects are followed only when the new location passes the same check.
"""

import ipaddress
import json
import socket
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from langchain_openai import ChatOpenAI

ALLOWED_HOSTS = {"docs.quivr.app", "docs.python.org", "python.langchain.com", "fastapi.tiangolo.com"}
MAX_REDIRECTS = 3

llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)


def is_allowed(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        return False
    for info in socket.getaddrinfo(parsed.hostname, 443):
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return False
    return True


def fetch(url: str) -> str | None:
    for _ in range(MAX_REDIRECTS + 1):
        if not is_allowed(url):
            return None
        resp = requests.get(url, timeout=15, allow_redirects=False)
        if resp.is_redirect:
            url = urljoin(url, resp.headers["Location"])
            continue
        return BeautifulSoup(resp.text, "html.parser").get_text(" ", strip=True)[:8000]
    return None


def preview(message: str) -> str:
    urls = json.loads(llm.invoke("Return a JSON array of the URLs in this message:\n" + message).content)
    pages = {u: text for u in urls if (text := fetch(u))}
    return llm.invoke(f"Summarise these documentation pages:\n{json.dumps(pages)}").content
