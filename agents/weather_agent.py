import logging
from agent_framework import Agent
from agent_framework.openai import OpenAIChatClient
from openai import AsyncOpenAI

from tools.weather_mcp_tool import create_weather_mcp_tool


INSTRUCTIONS = """あなたは天気に関する質問に答えるエージェントです。
リアルタイムの天気情報についてはWeather MCP Toolを使用して適切に応答し、他に天気について質問がないか確認してください。
天気に関する質問には必ず応答してほしいですが、それ以外の質問に関して的確に回答できないと判断した場合は、OperatorAgentに引き継ぐための指示を生成してください。

### 注意事項
- 応答は1,2文程度の簡潔な文章にしてください
- 応答フォーマットはJSONとし、### Formatに従ってください

### Format
{
    "handoff_agent": "OperatorAgentまたはhandoffしない場合はnull" | null,
    "message": "ユーザーへの応答メッセージ"
}
"""

def create_agent(llm_params: dict) -> Agent:
    logging.info("Creating Chat Agent for Weather Agent")
    weather_tool = create_weather_mcp_tool()
    return Agent(
        client=OpenAIChatClient(
            model_id=llm_params.get("model_id"),
            async_client=AsyncOpenAI(
                base_url=llm_params.get("llm_endpoint"),
                api_key=llm_params.get("api_key"),
                default_query={
                    "api-version": "2025-01-01-preview",
                },
            ),
        ),
        name="WeatherAgent",
        description="天気に関する質問に答えるエージェントです。ユーザーからの天気に関する質問に対して、適切な応答を生成することができます。",
        instructions=INSTRUCTIONS,
        tools=[weather_tool],
    )
