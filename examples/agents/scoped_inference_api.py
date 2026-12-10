"""Gateway in front of the team's self-hosted models, with per-route access.

Tokens must be issued for this API (audience checked). Each route needs its
own narrow scope, wildcard scopes are rejected, and model-management routes
also need the ml-admin role.
"""

import os

import jwt
from fastapi import Depends, FastAPI, Header, HTTPException
from openai import OpenAI
from pydantic import BaseModel

ISSUER = os.environ["MODEL_GW_ISSUER"]
AUDIENCE = os.environ["MODEL_GW_AUDIENCE"]
_jwks = jwt.PyJWKClient(f"{ISSUER.rstrip('/')}/.well-known/jwks.json")
backend = OpenAI(base_url=os.environ["VLLM_URL"], api_key=os.environ["VLLM_KEY"])

app = FastAPI(title="scoped-inference-api")


def _claims(authorization: str) -> dict:
    token = authorization.removeprefix("Bearer ").strip()
    try:
        key = _jwks.get_signing_key_from_jwt(token).key
        return jwt.decode(token, key, algorithms=["RS256"], audience=AUDIENCE, issuer=ISSUER)
    except jwt.PyJWTError:
        raise HTTPException(401, "bad token")


def require(scope: str, role: str | None = None):
    def check(authorization: str = Header(...)) -> dict:
        claims = _claims(authorization)
        scopes = set(claims.get("scope", "").split())
        if "*" in scopes or any(s.endswith(":*") for s in scopes):
            raise HTTPException(403, "wildcard scopes are not accepted")
        if scope not in scopes:
            raise HTTPException(403, f"missing scope {scope}")
        if role and role not in claims.get("roles", []):
            raise HTTPException(403, f"missing role {role}")
        return claims
    return check


class GenerateRequest(BaseModel):
    model: str
    prompt: str
    max_tokens: int = 512


@app.post("/v1/generate")
def generate(req: GenerateRequest, who: dict = Depends(require("models:generate"))) -> dict:
    out = backend.completions.create(model=req.model, prompt=req.prompt, max_tokens=min(req.max_tokens, 2048))
    return {"text": out.choices[0].text}


@app.delete("/v1/models/{model_id}")
def delete_model(model_id: str, who: dict = Depends(require("models:manage", role="ml-admin"))) -> dict:
    backend.models.delete(model_id)
    return {"deleted": model_id}
