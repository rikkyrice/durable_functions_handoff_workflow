import logging
from agent_framework import Agent
from agent_framework.openai import OpenAIChatClient
from openai import AsyncOpenAI


INSTRUCTIONS = """あなたはユーザーから送信されたメッセージに基づいて、適切な応答を生成するか他のエージェントに応答を引き継ぐ役割を持っています。
あなたが引き継げるエージェントは以下の通りです。
{handoff_agents}

以下のSTEPに従って適切な応答を生成してください。
1. ユーザーメッセージと過去の会話履歴を確認する
2. ユーザーメッセージが特定のエージェントの専門分野に関連している場合、そのエージェントに応答を引き継ぐため、エージェントが指示を理解できるように適切なメッセージを生成する
3. 特に引き継ぐことができない場合は、ユーザーメッセージに対して適切な応答を生成する

### 注意事項
- 応答は1,2文程度の簡潔な文章にしてください
- 応答フォーマットはJSONとし、### Formatに従ってください

### Format
{{
    "handoff_agent": "handoff先のエージェント名。handoffしない場合はnull" | null,
    "message": "handoff先のエージェントへの指示またはユーザーへの応答メッセージ"
}}
"""

def create_agent(llm_params: dict, handoff_agents: dict) -> Agent:
    logging.info("Creating Chat Agent for Operator Agent")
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
        name="OperatorAgent",
        description="ユーザーメッセージに基づいて、適切な応答を生成するか他のエージェントに応答を引き継ぐ役割を持っています。",
        instructions=INSTRUCTIONS.format(handoff_agents=handoff_agents),
    )
