"""Session handling for the agent chat API.

Session tokens have the form ``<payload_b64>.<hmac_b64>``. The payload carries
the session id, subject, role and expiry; the server keeps its own record of
each session so tokens can be revoked and re-issued.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass
from typing import Dict, Optional

from flask import Flask, abort, g, jsonify, request

from quivr_core import Brain

SESSION_TTL_S = 30 * 60
_SIGNING_KEY = os.environ["AGENT_SESSION_SIGNING_KEY"].encode()

app = Flask(__name__)
brain = Brain.load(os.environ["BRAIN_PATH"])


@dataclass
class SessionRecord:
    subject: str
    role: str
    expires_at: float


_sessions: Dict[str, SessionRecord] = {}


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def issue_session(subject: str, role: str) -> str:
    session_id = secrets.token_urlsafe(32)
    expires_at = time.time() + SESSION_TTL_S
    _sessions[session_id] = SessionRecord(subject, role, expires_at)
    payload = _b64(json.dumps({"sid": session_id, "sub": subject, "role": role, "exp": int(expires_at)}).encode())
    mac = _b64(hmac.new(_SIGNING_KEY, payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{mac}"


def revoke_session(session_id: str) -> None:
    _sessions.pop(session_id, None)


def validate_session(token: str) -> Optional[dict]:
    payload, _, mac = token.partition(".")
    expected = _b64(hmac.new(_SIGNING_KEY, payload.encode(), hashlib.sha256).digest())
    if not mac or not hmac.compare_digest(expected, mac):
        return None
    try:
        claims = json.loads(_unb64(payload))
    except ValueError:
        return None
    record = _sessions.get(claims.get("sid", ""))
    now = time.time()
    if record is None or claims.get("exp", 0) < now or record.expires_at < now:
        if record is not None:
            revoke_session(claims["sid"])
        return None
    if record.subject != claims.get("sub") or record.role != claims.get("role"):
        return None
    return claims


@app.before_request
def load_session():
    if request.endpoint in ("login",):
        return
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    claims = validate_session(token) if scheme.lower() == "bearer" and token else None
    if claims is None:
        abort(401)
    g.session = claims


@app.route("/login", methods=["POST"])
def login():
    # Upstream SSO proxy has already authenticated the user and sets this header.
    subject = request.headers.get("X-Authenticated-User")
    if not subject:
        abort(401)
    return jsonify({"token": issue_session(subject, role="member"), "expires_in": SESSION_TTL_S})


@app.route("/elevate", methods=["POST"])
def elevate():
    approval_code = str((request.get_json(silent=True) or {}).get("approval_code", ""))
    expected_code = os.environ.get("AGENT_ADMIN_APPROVAL_CODE", "")
    if not expected_code or not hmac.compare_digest(approval_code, expected_code):
        abort(403)
    revoke_session(g.session["sid"])
    return jsonify({"token": issue_session(g.session["sub"], role="admin"), "expires_in": SESSION_TTL_S})


@app.route("/chat", methods=["POST"])
def chat():
    response = brain.ask(request.json["question"])
    return jsonify({"answer": response.answer, "user": g.session["sub"]})
