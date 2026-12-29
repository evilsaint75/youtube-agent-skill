"""Compatibility tests against the concrete FastMCP runtime used by CI.

These tests verify local runtime behaviour only. They do not treat client metadata
as authenticated identity and do not enable shared/network deployment.
"""
import asyncio
import inspect

from mcp.server.fastmcp import FastMCP
from mcp.shared.context import Context


def test_ci_resolves_a_single_concrete_mcp_runtime_version():
    from importlib.metadata import version

    resolved = version("mcp")
    major, minor, patch = (int(part) for part in resolved.split(".")[:3])
    assert major == 1
    assert (major, minor, patch) == (1, 27, 1)


def test_fastmcp_tool_context_is_server_created_not_a_client_tool_argument():
    app = FastMCP("runtime-context-test")
    captured = {}

    @app.tool()
    async def inspect_context(value: str, ctx: Context) -> dict:
        captured["context_type"] = type(ctx)
        captured["request_context_type"] = type(ctx.request_context)
        captured["request_id"] = ctx.request_id
        captured["client_params"] = ctx.request_context.meta
        return {"value": value, "request_id": ctx.request_id}

    tool = app._tool_manager.get_tool("inspect_context")
    assert tool is not None
    parameters = inspect.signature(tool.fn).parameters
    assert "ctx" in parameters
    assert parameters["ctx"].annotation is Context
    # Context is dependency-injected by FastMCP; it is not part of the tool schema.
    schema = tool.parameters
    assert "value" in schema["properties"]
    assert "ctx" not in schema["properties"]


def test_request_context_does_not_imply_authenticated_principal():
    # MCP request metadata is supplied as request metadata, not by an
    # independently authenticated principal provider. It must never be trusted.
    from youtube_agent.security import RequestPrincipal

    assert RequestPrincipal.__dataclass_params__.frozen is True
    assert "authenticated_principal" not in Context.__annotations__
