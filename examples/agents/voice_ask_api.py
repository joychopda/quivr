"""HTTP API for asking a quivr Brain questions by voice.

Callers authenticate with an OAuth2 access token from the company identity
provider. Tokens are verified (signature, issuer, audience, expiry) before
any transcription or inference happens.
"""

import base64
import os
from functools import wraps
from tempfile import NamedTemporaryFile
from typing import Any, Callable

import jwt
import openai
from flask import Flask, abort, g, jsonify, request

from quivr_core import Brain

ISSUER = os.environ["VOICE_API_OIDC_ISSUER"]
AUDIENCE = os.environ["VOICE_API_OIDC_AUDIENCE"]

app = Flask(__name__)
openai.api_key = os.environ["OPENAI_API_KEY"]
_jwks = jwt.PyJWKClient(f"{ISSUER.rstrip('/')}/.well-known/jwks.json", cache_keys=True)
brain = Brain.load(os.environ["BRAIN_PATH"])


def require_access_token(view: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(view)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        header = request.headers.get("Authorization", "")
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token:
            abort(401)
        try:
            key = _jwks.get_signing_key_from_jwt(token).key
            g.claims = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                issuer=ISSUER,
                audience=AUDIENCE,
                options={"require": ["exp", "iat", "sub"]},
            )
        except jwt.PyJWTError:
            abort(401)
        return view(*args, **kwargs)

    return wrapper


def transcribe(audio_file) -> str:
    with NamedTemporaryFile(suffix=".webm") as tmp:
        audio_file.save(tmp)
        tmp.flush()
        with open(tmp.name, "rb") as f:
            return openai.audio.transcriptions.create(model="whisper-1", file=f).text


def synthesize(text: str) -> str:
    speech = openai.audio.speech.create(model="tts-1", voice="nova", input=text)
    return base64.b64encode(speech.content).decode("utf-8")


@app.route("/ask", methods=["POST"])
@require_access_token
def ask():
    if "audio_data" not in request.files:
        return jsonify({"error": "Missing audio data"}), 400
    transcript = transcribe(request.files["audio_data"])
    response = brain.ask(transcript)
    return jsonify({"transcript": transcript, "audio_base64": synthesize(response.answer)})


@app.route("/healthz", methods=["GET"])
def healthz():
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    app.run(host=os.environ.get("VOICE_API_HOST", "127.0.0.1"), port=int(os.environ.get("VOICE_API_PORT", "8080")))
