import os

from agents.operator_agent import create_agent as create_operator_agent
from agents.weather_agent import create_agent as create_weather_agent

LLM_ENDPOINT = os.environ.get("LLM_ENDPOINT")
LLM_API_KEY = os.environ.get("LLM_API_KEY")
LLM_MODEL_ID = os.environ.get("LLM_MODEL_ID")

def create_agents():
    weather_agent = create_weather_agent(
        llm_params={
            "llm_endpoint": LLM_ENDPOINT,
            "api_key": LLM_API_KEY,
            "model_id": LLM_MODEL_ID,
        },
    )
    operator_agent = create_operator_agent(
        llm_params={
            "llm_endpoint": LLM_ENDPOINT,
            "api_key": LLM_API_KEY,
            "model_id": LLM_MODEL_ID,
        },
        handoff_agents={
            weather_agent.name: weather_agent.description,
        },
    )
    return [operator_agent, weather_agent]
