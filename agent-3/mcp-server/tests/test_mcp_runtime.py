"""Compatibility tests against the concrete FastMCP runtime used by CI."""
import inspect
from importlib.metadata import version

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.utilities.func_metadata import func_metadata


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


def test_context_metadata_is_not_a_verified_identity_contract():
    from mcp.server.fastmcp import Context

    # FastMCP exposes request metadata on Context; it does not provide an
    # authenticated application principal or tenant-membership assertion.
    annotations = getattr(Context, "__annotations__", {})
    assert "authenticated_principal" not in annotations
    assert "tenant_id" not in annotations


def test_runtime_context_injection_requires_context_parameter_annotation():
    from mcp.server.fastmcp import Context

    def annotated(value: str, ctx: Context) -> None:
        pass

    def unannotated(value: str, ctx) -> None:
        pass

    annotated_parameters = inspect.signature(annotated).parameters
    unannotated_parameters = inspect.signature(unannotated).parameters
    assert annotated_parameters["ctx"].annotation is Context
    assert unannotated_parameters["ctx"].annotation is inspect.Parameter.empty
