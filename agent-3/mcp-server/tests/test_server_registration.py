import ast
import importlib.util
import inspect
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
        "connect_google_account",
        "select_google_channel",
        "google_channel_status",
        "disconnect_google_channel",
        "refresh_google_channel_access_token",
        "get_youtube_channel_details",
        "list_youtube_channel_videos",
        "get_youtube_channel_analytics",
        "upload_youtube_video_private_unlisted",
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


def test_expected_tools_are_exposed_by_fastmcp(monkeypatch, tmp_path):
    # Load the standalone server.py by path with an isolated database. The
    # project installs youtube_agent as a package, but server.py is not one.
    monkeypatch.setenv("YOUTUBE_AGENT_DB", str(tmp_path / "mcp-test.sqlite3"))
    server_path = Path(__file__).parents[1] / "server.py"
    spec = importlib.util.spec_from_file_location("agent3_test_server", server_path)
    assert spec is not None and spec.loader is not None
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)

    registered = {tool.name for tool in server.mcp._tool_manager.list_tools()}
    expected = {
        "agent3_status",
        "compose_thumbnail_local",
        "search_operator_sources_local",
        "export_evidence_linked_scene_plan_local",
        "save_channel_style_profile_local",
        "connect_google_account",
        "select_google_channel",
        "google_channel_status",
        "disconnect_google_channel",
        "refresh_google_channel_access_token",
        "get_youtube_channel_details",
        "list_youtube_channel_videos",
    }
    assert expected <= registered
    assert inspect.signature(server.connect_google_account).parameters["include_upload"].default is False
    assert inspect.signature(server.connect_google_account).parameters["include_publishing"].default is False
    assert "upload_youtube_video_private_unlisted" in registered


def test_server_uses_deployment_tenant_for_job_operations(monkeypatch, tmp_path):
    monkeypatch.setenv("YOUTUBE_AGENT_DB", str(tmp_path / "tenant.sqlite3"))
    monkeypatch.setenv("YOUTUBE_AGENT_TENANT_ID", "deployment-tenant")
    server_path = Path(__file__).parents[1] / "server.py"
    spec = importlib.util.spec_from_file_location("agent3_tenant_test_server", server_path)
    assert spec is not None and spec.loader is not None
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)

    assert server.JOB_TENANT_ID == "deployment-tenant"
    result = server.create_work_item(
        channel_id="channel", kind="draft_script", payload_json='{"topic":"test"}',
        idempotency_key="tenant-test",
    )
    assert result["tenant_id"] == "deployment-tenant"
    assert server.get_work_item(result["id"])["tenant_id"] == "deployment-tenant"
    transitioned = server.transition_work_item_local(
        job_id=result["id"], channel_id="channel", new_status="running"
    )
    assert transitioned["tenant_id"] == "deployment-tenant"


def test_transition_helper_requires_explicit_tenant():
    from youtube_agent.jobs import transition_work_item

    assert inspect.signature(transition_work_item).parameters["tenant_id"].default is inspect.Parameter.empty
