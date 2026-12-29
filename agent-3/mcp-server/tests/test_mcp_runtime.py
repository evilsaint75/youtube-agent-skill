"""Compatibility tests against the concrete FastMCP runtime used by CI."""
import inspect
from importlib.metadata import version

from mcp.server.fastmcp import FastMCP


def test_ci_resolves_the_exact_pinned_mcp_runtime():
    assert version("mcp") == "1.27.1"


def test_fastmcp_injects_context_without_exposing_it_as_a_tool_argument():
    from mcp.server.fastmcp import Context

    app = FastMCP("runtime-context-test")

    @app.tool()
    async def inspect_context(value: str, ctx: Context) -> dict:
        return {"value": value, "request_id": ctx.request_id}

    tool = app._tool_manager.get_tool("inspect_context")
    assert tool is not None
    assert "ctx" not in tool.parameters["properties"]
    assert "value" in tool.parameters["properties"]
    parameters = inspect.signature(tool.fn).parameters
    assert parameters["ctx"].annotation is Context


def test_context_metadata_is_not_an_authenticated_application_principal():
    from mcp.server.fastmcp import Context

    # Check the actual runtime API. Request metadata exists, but there is no
    # authenticated identity or tenant-membership object supplied by FastMCP.
    assert hasattr(Context, "request_context")
    assert not hasattr(Context, "authenticated_principal")
    assert not hasattr(Context, "tenant_id")


def test_context_is_not_injected_when_annotation_is_missing():
    from mcp.server.fastmcp import Context

    app = FastMCP("runtime-context-negative-test")

    @app.tool()
    async def ordinary_argument(value: str, ctx: str = "client-value") -> dict:
        return {"value": value, "ctx": ctx}

    tool = app._tool_manager.get_tool("ordinary_argument")
    assert tool is not None
    assert "ctx" in tool.parameters["properties"]
    assert inspect.signature(tool.fn).parameters["ctx"].annotation is str
