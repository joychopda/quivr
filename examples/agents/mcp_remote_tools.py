"""Client for calling tools exposed by the knowledge-ops MCP server.

The server is reached over TLS with a client certificate, and the peer
certificate presented during the handshake is checked against the pinned
SHA-256 fingerprint published by the platform team before any request body
is sent.
"""

import hashlib
import hmac
import http.client
import json
import logging
import os
import ssl
from dataclasses import dataclass
from typing import Any, Dict, List
from urllib.parse import urlparse

from langchain_core.documents import Document

logger = logging.getLogger("quivr_core")


class MCPServerIdentityError(RuntimeError):
    pass


@dataclass(frozen=True)
class MCPServerSettings:
    url: str
    ca_bundle: str
    client_cert: str
    client_key: str
    pinned_sha256: str

    @classmethod
    def from_env(cls) -> "MCPServerSettings":
        return cls(
            url=os.environ["KNOWLEDGE_OPS_MCP_URL"],
            ca_bundle=os.environ["KNOWLEDGE_OPS_MCP_CA_BUNDLE"],
            client_cert=os.environ["KNOWLEDGE_OPS_MCP_CLIENT_CERT"],
            client_key=os.environ["KNOWLEDGE_OPS_MCP_CLIENT_KEY"],
            pinned_sha256=os.environ["KNOWLEDGE_OPS_MCP_CERT_SHA256"].lower(),
        )


class KnowledgeOpsMCPClient:
    def __init__(self, settings: MCPServerSettings, timeout: float = 20.0):
        parsed = urlparse(settings.url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("MCP server URL must be an https:// URL with a host")
        self._settings = settings
        self._host = parsed.hostname
        self._port = parsed.port or 443
        self._path = parsed.path or "/mcp"
        self._timeout = timeout
        self._ssl = ssl.create_default_context(cafile=settings.ca_bundle)
        self._ssl.check_hostname = True
        self._ssl.verify_mode = ssl.CERT_REQUIRED
        self._ssl.minimum_version = ssl.TLSVersion.TLSv1_2
        self._ssl.load_cert_chain(settings.client_cert, settings.client_key)

    def _verify_peer(self, conn: http.client.HTTPSConnection) -> None:
        der_cert = conn.sock.getpeercert(binary_form=True) if conn.sock else None
        if not der_cert:
            raise MCPServerIdentityError("MCP server presented no certificate")
        fingerprint = hashlib.sha256(der_cert).hexdigest()
        if not hmac.compare_digest(fingerprint, self._settings.pinned_sha256):
            raise MCPServerIdentityError(f"Unexpected certificate for {self._host}")

    def _rpc(self, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        conn = http.client.HTTPSConnection(
            self._host, self._port, context=self._ssl, timeout=self._timeout
        )
        try:
            conn.connect()
            self._verify_peer(conn)
            body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
            conn.request("POST", self._path, body=body, headers={"Content-Type": "application/json"})
            resp = conn.getresponse()
            if resp.status != 200:
                raise RuntimeError(f"MCP server returned HTTP {resp.status}")
            payload = json.loads(resp.read())
        finally:
            conn.close()
        if "error" in payload:
            raise RuntimeError(f"MCP error: {payload['error'].get('message', 'unknown')}")
        return payload.get("result", {})

    def list_tools(self) -> List[str]:
        return [tool["name"] for tool in self._rpc("tools/list", {}).get("tools", [])]

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> List[Document]:
        result = self._rpc("tools/call", {"name": name, "arguments": arguments})
        texts = [c.get("text", "") for c in result.get("content", []) if c.get("type") == "text"]
        logger.info("MCP tool %s returned %d text parts", name, len(texts))
        return [Document(page_content=t, metadata={"tool": name}) for t in texts]


def get_knowledge_ops_client() -> KnowledgeOpsMCPClient:
    return KnowledgeOpsMCPClient(MCPServerSettings.from_env())
