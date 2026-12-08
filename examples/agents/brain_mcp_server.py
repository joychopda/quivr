"""Expose a quivr Brain's search over MCP (JSON-RPC over HTTP).

Every request must carry an access token issued by the company identity
provider; the token is verified against the provider's JWKS before the
JSON-RPC body is even parsed.
"""

import os
from typing import Any, Dict

import jwt
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from quivr_core import Brain

ISSUER = os.environ["MCP_OIDC_ISSUER"]
AUDIENCE = os.environ["MCP_OIDC_AUDIENCE"]
REQUIRED_SCOPE = "brain:search"

_jwks = jwt.PyJWKClient(f"{ISSUER.rstrip('/')}/.well-known/jwks.json", cache_keys=True)
_bearer = HTTPBearer(auto_error=False)

app = FastAPI(title="quivr-brain-mcp")
brain = Brain.load(os.environ["BRAIN_PATH"])


def authenticate_client(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> Dict[str, Any]:
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token")
    try:
        signing_key = _jwks.get_signing_key_from_jwt(creds.credentials)
        claims = jwt.decode(
            creds.credentials,
            signing_key.key,
            algorithms=["RS256", "ES256"],
            audience=AUDIENCE,
            issuer=ISSUER,
            options={"require": ["exp", "iat", "sub", "aud", "iss"]},
        )
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid access token")
    if REQUIRED_SCOPE not in claims.get("scope", "").split():
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient scope")
    return claims


TOOLS = [
    {
        "name": "search_brain",
        "description": "Semantic search over the brain's documents.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "n_results": {"type": "integer"}},
            "required": ["query"],
        },
    }
]


async def _search_brain(arguments: Dict[str, Any]) -> Dict[str, Any]:
    query = str(arguments.get("query", ""))[:2000]
    n_results = max(1, min(int(arguments.get("n_results", 5)), 20))
    results = await brain.asearch(query, n_results=n_results)
    return {"content": [{"type": "text", "text": r.chunk.page_content} for r in results]}


@app.post("/mcp")
async def mcp_endpoint(request: Request, client: Dict[str, Any] = Depends(authenticate_client)):
    message = await request.json()
    rpc_id = message.get("id")
    method = message.get("method")
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rpc_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = message.get("params", {})
        if params.get("name") != "search_brain":
            return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32601, "message": "Unknown tool"}}
        result = await _search_brain(params.get("arguments", {}))
        return {"jsonrpc": "2.0", "id": rpc_id, "result": result}
    return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32601, "message": "Unknown method"}}
