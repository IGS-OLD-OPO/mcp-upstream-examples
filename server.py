"""Run one llmwiki upstream example with python server.py CASE."""
import argparse
import json
import os
from dataclasses import dataclass

import uvicorn
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

from identity import Identity, IdentityGate

CASES = ("hello", "docs", "writer", "probe", "secure", "replay")


@dataclass
class Document:
    tags: set[str]
    text: str


def caller(ctx: Context) -> Identity:
    identity = ctx.request_context.request.state.identity
    if "gateway:probe" in identity.permissions:
        raise ToolError("Probe cannot call tools")
    return identity


def register_documents(server, writable):
    documents = {
        "ui": Document({"ui"}, "UI palette"),
        "menu": Document({"ui", "layout"}, "Menu layout"),
        "fx": Document({"fx"}, "Particle effects"),
        "cross": Document({"ui", "fx"}, "UI effects"),
        "untagged": Document(set(), "Unclassified"),
    }

    @server.tool()
    def search(ctx: Context, query: str = "") -> str:
        """List readable document IDs matching the text."""
        who = caller(ctx)
        return json.dumps([key for key, doc in documents.items()
                           if who.allows(doc.tags) and query.casefold() in doc.text.casefold()])

    @server.tool()
    def read(ctx: Context, doc_id: str) -> str:
        """Read one document by ID."""
        who = caller(ctx)
        doc = documents.get(doc_id)
        if doc is None or not who.allows(doc.tags):
            raise ToolError("Read denied")
        return doc.text

    if writable:
        @server.tool()
        def write(ctx: Context, doc_id: str, text: str) -> str:
            """Replace the text of a writable document in memory."""
            who = caller(ctx)
            doc = documents.get(doc_id)
            if doc is None or not who.allows(doc.tags, write=True):
                raise ToolError("Write denied")
            doc.text = text
            return "Saved"


def build_app(case, *, transport=None):
    if case not in CASES:
        raise ValueError("Unknown example")
    audience = "art-" + case
    server = MCPServer(audience)
    if case in ("docs", "writer"):
        register_documents(server, writable=case == "writer")
    else:
        @server.tool()
        def hello(ctx: Context) -> str:
            """Show the caller, wiki and permissions for this request."""
            return caller(ctx).model_dump_json(include={"sub", "unit", "permissions", "grants"})

    hosts = ["127.0.0.1:*", "localhost:*"]
    if os.getenv("UPSTREAM_HOST"):
        hosts.append(os.environ["UPSTREAM_HOST"])
    app = server.streamable_http_app(
        json_response=True, stateless_http=True,
        transport_security=TransportSecuritySettings(allowed_hosts=hosts))
    credential = None
    if case == "secure":
        ref = "LLMWIKI_UPSTREAM_" + audience.upper().replace("-", "_") + "_TOKEN"
        credential = os.environ[ref]
        if not credential:
            raise ValueError(f"Set {ref}")
    app.add_middleware(IdentityGate, audience=audience, unit=os.environ["WIKI_UNIT"],
                       origin=os.environ["GATEWAY_ORIGIN"], credential=credential, transport=transport)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=CASES)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run(build_app(args.case), host="127.0.0.1", port=args.port)
