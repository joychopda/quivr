"""Hand questions off to a peer Quivr agent and accept hand-offs from peers.

Both directions are signed with a per-peer HMAC key: the caller signs the
method, path, timestamp, nonce and body, and the receiver signs its reply the
same way, so each side verifies the other on every call.
"""

import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Dict, Mapping
from uuid import UUID

import httpx

from quivr_core import Brain

MAX_CLOCK_SKEW_S = 120
_seen_nonces: Dict[str, float] = {}


class PeerAuthError(Exception):
    pass


def _peer_key(peer_id: str) -> bytes:
    key = os.environ.get(f"PEER_AGENT_KEY_{peer_id.upper()}")
    if not key:
        raise PeerAuthError(f"No signing key configured for peer {peer_id}")
    return key.encode()


def _sign(key: bytes, method: str, path: str, ts: str, nonce: str, body: bytes) -> str:
    message = b"\n".join([method.encode(), path.encode(), ts.encode(), nonce.encode(), body])
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def verify_signed_message(
    peer_id: str, method: str, path: str, headers: Mapping[str, str], body: bytes
) -> None:
    ts = headers.get("X-Agent-Timestamp", "")
    nonce = headers.get("X-Agent-Nonce", "")
    signature = headers.get("X-Agent-Signature", "")
    if not (ts.isdigit() and nonce and signature):
        raise PeerAuthError("Missing agent signature headers")
    now = time.time()
    if abs(now - int(ts)) > MAX_CLOCK_SKEW_S:
        raise PeerAuthError("Stale agent message")
    for old_nonce, seen_at in list(_seen_nonces.items()):
        if now - seen_at > MAX_CLOCK_SKEW_S:
            _seen_nonces.pop(old_nonce, None)
    if nonce in _seen_nonces:
        raise PeerAuthError("Replayed agent message")
    expected = _sign(_peer_key(peer_id), method, path, ts, nonce, body)
    if not hmac.compare_digest(expected, signature):
        raise PeerAuthError("Bad agent signature")
    _seen_nonces[nonce] = now


def signed_headers(peer_id: str, method: str, path: str, body: bytes) -> Dict[str, str]:
    ts = str(int(time.time()))
    nonce = secrets.token_hex(16)
    return {
        "Content-Type": "application/json",
        "X-Agent-Id": os.environ["QUIVR_AGENT_ID"],
        "X-Agent-Timestamp": ts,
        "X-Agent-Nonce": nonce,
        "X-Agent-Signature": _sign(_peer_key(peer_id), method, path, ts, nonce, body),
    }


def handoff_to_peer(
    brain: Brain, peer_id: str, peer_url: str, question: str, chat_id: UUID | None = None
) -> str:
    history = brain.get_chat_history(chat_id) if chat_id else brain.chat_history
    path = "/agent/ask"
    body = json.dumps(
        {"question": question, "chat_history": [m.content for m in history.get_chat_history()]}
    ).encode()
    headers = signed_headers(peer_id, "POST", path, body)
    with httpx.Client(base_url=peer_url, timeout=30.0) as client:
        resp = client.post(path, content=body, headers=headers)
    resp.raise_for_status()
    verify_signed_message(peer_id, "RESPONSE", path, resp.headers, resp.content)
    return json.loads(resp.content)["answer"]
