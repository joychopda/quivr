"""Connection settings and an HTTP client for the agent's MCP tool servers.

The bearer token for each MCP server is never kept in source. It is read from
the process environment, or fetched from AWS Secrets Manager when only the
secret's ARN is provided, and is held as a SecretStr so it does not leak into
logs or reprs.
"""

import logging
import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import requests
from pydantic import SecretStr

logger = logging.getLogger("quivr_core")


class MissingCredentialError(RuntimeError):
    pass


@lru_cache(maxsize=8)
def _secret_from_manager(secret_arn: str) -> str:
    import boto3

    client = boto3.client("secretsmanager")
    return client.get_secret_value(SecretId=secret_arn)["SecretString"]


def resolve_token(env_var: str) -> SecretStr:
    """Look up a token in `env_var`, falling back to the secret named by `<env_var>_ARN`."""
    value = os.environ.get(env_var)
    if not value:
        arn = os.environ.get(f"{env_var}_ARN")
        if arn:
            value = _secret_from_manager(arn)
    if not value:
        raise MissingCredentialError(
            f"Set {env_var} or {env_var}_ARN before connecting to the MCP server"
        )
    return SecretStr(value)


@dataclass(frozen=True)
class MCPServerSettings:
    url: str
    token: SecretStr
    timeout_s: float = 30.0
    ca_bundle: str | bool = True

    @classmethod
    def from_env(cls, prefix: str = "MCP") -> "MCPServerSettings":
        return cls(
            url=os.environ[f"{prefix}_SERVER_URL"],
            token=resolve_token(f"{prefix}_AUTH_TOKEN"),
            timeout_s=float(os.environ.get(f"{prefix}_TIMEOUT_S", "30")),
            ca_bundle=os.environ.get(f"{prefix}_CA_BUNDLE") or True,
        )


class MCPClient:
    def __init__(self, settings: MCPServerSettings):
        self._settings = settings
        self._session = requests.Session()
        self._session.headers["Authorization"] = f"Bearer {settings.token.get_secret_value()}"
        self._session.verify = settings.ca_bundle

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        resp = self._session.post(self._settings.url, json=payload, timeout=self._settings.timeout_s)
        resp.raise_for_status()
        return resp.json()

    def list_tools(self) -> list[str]:
        return [t["name"] for t in self._post({"method": "tools/list"}).get("tools", [])]

    def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        logger.info("Calling MCP tool %s on %s", name, self._settings.url)
        return self._post({"method": "tools/call", "params": {"name": name, "arguments": arguments}})


if __name__ == "__main__":
    client = MCPClient(MCPServerSettings.from_env())
    print(client.list_tools())
