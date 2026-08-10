from __future__ import annotations

import pytest

from kipris_mcp.server import mcp


@pytest.mark.asyncio
async def test_exact_tool_set_and_descriptions() -> None:
    tools = await mcp.list_tools()
    by_name = {tool.name: tool for tool in tools}
    assert set(by_name) == {
        "search_patents",
        "get_patent",
        "get_representative_drawing",
        "read_fulltext",
        "get_usage_stats",
    }
    assert "never downloads" in by_name["search_patents"].description
    assert "only when the user explicitly asks" in by_name["read_fulltext"].description
    assert by_name["search_patents"].inputSchema["type"] == "object"
    assert "application_number" in by_name["read_fulltext"].inputSchema["properties"]
