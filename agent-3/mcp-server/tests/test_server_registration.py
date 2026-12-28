import ast
from pathlib import Path


def test_public_server_functions_are_registered_as_mcp_tools():
    source = Path(__file__).parents[1].joinpath("server.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    functions = {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }

    expected = {
        "search_operator_sources_local",
        "export_evidence_linked_scene_plan_local",
        "save_channel_style_profile_local",
    }
    for name in expected:
        assert name in functions
        decorators = functions[name].decorator_list
        assert any(
            isinstance(decorator, ast.Call)
            and isinstance(decorator.func, ast.Attribute)
            and decorator.func.attr == "tool"
            for decorator in decorators
        ), f"{name} is not registered with @mcp.tool()"
