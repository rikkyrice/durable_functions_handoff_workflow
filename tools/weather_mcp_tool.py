import logging
import os
from agent_framework import MCPStreamableHTTPTool
import httpx


WEATHER_MCP_BASE_URL = os.environ.get("WEATHER_MCP_BASE_URL", "http://localhost:3002")


def create_weather_mcp_tool(allowed_tools: list[str] | None = None) -> MCPStreamableHTTPTool:
    logging.info("Creating Weather MCP Tool")
    return MCPStreamableHTTPTool(
        name="Weather MCP Tool",
        description="A tool to get weather information by location name and datetime.",
        url=f"{WEATHER_MCP_BASE_URL}/mcp",
        http_client=httpx.AsyncClient(
            headers={"Content-Type": "application/json"},
            timeout=60.0,
        ),
        load_prompts=False,
        allowed_tools=allowed_tools,
    )
