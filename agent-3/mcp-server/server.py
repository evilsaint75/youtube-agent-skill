"""YouTube Agent 3.0 — minimal MCP scaffold.

This server is intentionally informational until authentication, persistence,
approval enforcement and provider adapters have been implemented and tested.
"""

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("YouTube Agent 3.0")


@mcp.tool()
def agent3_status() -> dict:
    """Return the current scaffold status and implemented capability boundaries."""
    return {
        "name": "YouTube Agent 3.0",
        "version": "0.1.0-scaffold",
        "status": "architecture_scaffold",
        "implemented": ["MCP server bootstrap", "capability/status response"],
        "not_implemented": [
            "YouTube OAuth",
            "YouTube Data API",
            "YouTube Analytics API",
            "research providers",
            "video generation providers",
            "persistent jobs and scheduler",
            "approval engine",
            "upload and publishing",
        ],
        "side_effects_enabled": False,
    }


if __name__ == "__main__":
    mcp.run()
