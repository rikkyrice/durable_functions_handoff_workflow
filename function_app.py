from agent_framework.azure import AgentFunctionApp

from applications.apps.operator_app import create_operator_app
from agents.core import create_agents
from common.durabletask_serialization_patch import patch_mcp_tool_event_loop_reset
from common.otel_utils import initiate_otel_configuration

def main():
    initiate_otel_configuration()
    patch_mcp_tool_event_loop_reset()
    
    agents = create_agents()

    _app = AgentFunctionApp(
        agents=agents,
    )

    _app = create_operator_app(_app)
    
    return _app


app = main()
