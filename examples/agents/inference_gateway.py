"""Internal gateway in front of the team's self-hosted models.

Any service with a token from the identity provider can call generation,
embeddings, and the fine-tuning / model-management endpoints.
"""

import os

import jwt
from fastapi import Depends, FastAPI, Header, HTTPException
from openai import OpenAI
from pydantic import BaseModel

ISSUER = os.environ["MODEL_GW_ISSUER"]
_jwks = jwt.PyJWKClient(f"{ISSUER.rstrip('/')}/.well-known/jwks.json")
backend = OpenAI(base_url=os.environ.get("VLLM_URL", "http://vllm.internal:8000/v1"), api_key="unused")

app = FastAPI(title="inference-gateway")


def caller(authorization: str = Header(...)) -> dict:
    token = authorization.removeprefix("Bearer ").strip()
    try:
        key = _jwks.get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["RS256"], options={"verify_aud": False})
    except jwt.PyJWTError:
        raise HTTPException(401, "bad token")
    scopes = claims.get("scope", "").split()
    if "*" not in scopes and "models" not in scopes:
        raise HTTPException(403, "no model scope")
    return claims


class GenerateRequest(BaseModel):
    model: str
    prompt: str
    max_tokens: int = 512


class FineTuneRequest(BaseModel):
    base_model: str
    training_file: str


@app.post("/v1/generate")
def generate(req: GenerateRequest, who: dict = Depends(caller)) -> dict:
    out = backend.completions.create(model=req.model, prompt=req.prompt, max_tokens=req.max_tokens)
    return {"text": out.choices[0].text}


@app.post("/v1/fine-tunes")
def fine_tune(req: FineTuneRequest, who: dict = Depends(caller)) -> dict:
    job = backend.fine_tuning.jobs.create(model=req.base_model, training_file=req.training_file)
    return {"job_id": job.id}


@app.delete("/v1/models/{model_id}")
def delete_model(model_id: str, who: dict = Depends(caller)) -> dict:
    backend.models.delete(model_id)
    return {"deleted": model_id}
