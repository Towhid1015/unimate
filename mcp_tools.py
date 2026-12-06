"""The MCP client side. The graph is synchronous and MCP is async, so each call runs in its own short event
loop (FastAPI's worker threads have no running loop, so asyncio.run is safe)."""
import asyncio
import json
import sys
from functools import lru_cache

from langchain_mcp_adapters.client import MultiServerMCPClient

import config



def servers() -> dict:
    """The two MCP servers: the catalog rule engine and the student's deadlines."""
    return {
        "iiuc-catalog": {"command": sys.executable, "args": [str(config.ROOT / "mcp_server.py")], "transport": "stdio"},
        "unimate-deadlines": {"command": sys.executable, "args": [str(config.ROOT / "deadline_server.py")],
                              "transport": "stdio", "env": {"UNIMATE_DEADLINES_DB": str(config.DEADLINES_DB)}},
    }


def _client() -> MultiServerMCPClient:
    return MultiServerMCPClient(servers())


@lru_cache
def tool_defs() -> dict:
    """{name: LangChain tool} for every tool the MCP servers offer."""
    return {t.name: t for t in asyncio.run(_client().get_tools())}


def call(name: str, args: dict) -> dict:
    """Call one MCP tool and return its JSON result as a dict."""
    raw = asyncio.run(tool_defs()[name].ainvoke(args))
    if isinstance(raw, list):                       # content blocks -> their text
        raw = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in raw)
    return json.loads(raw)
