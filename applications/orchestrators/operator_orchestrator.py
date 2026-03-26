from datetime import timedelta
import json
import logging
from agent_framework import AgentResponse, Message
from agent_framework_durabletask import AgentSessionId, DurableAIAgent, DurableAgentSession
import azure.durable_functions as df

from schemas.topic import OperatorResponse, TopicEntity, TopicSessionId, UserContext


def main(context: df.DurableOrchestrationContext, agents: dict[str, DurableAIAgent]):
    user_ctx = UserContext.model_validate(context.get_input())
    user_input = user_ctx.input

    topic_entity_id = df.EntityId("Topic", user_ctx.user_id)
    topic_raw = yield context.call_entity(topic_entity_id, "get")
    topic = TopicEntity.model_validate(topic_raw)
    topic.active = context.instance_id
    logging.info(f"Current topic: {topic}")

    thread = None
    messages = None
    operator_agent = agents["operator_agent"]
    if topic.sessions.get("operator_agent"):
        session_id = topic.sessions["operator_agent"]
        thread = DurableAgentSession.from_session_id(AgentSessionId(name=session_id.name, key=session_id.key))
        messages = Message(role="user", text=user_input)
    else:
        thread = operator_agent.create_session()
        topic.sessions["operator_agent"] = TopicSessionId(name=thread.durable_session_id.name, key= thread.durable_session_id.key)
        extra_fixed_params = {
            "user_input": user_input,
            "today": user_ctx.timestamp,
        }
        messages = Message(role="user", text=f"""ユーザーからのメッセージに対して適切に応答してください。\nArgument: {extra_fixed_params}""")
    context.signal_entity(topic_entity_id, "update", topic.model_dump())
    logging.info(f"Topic updated: {topic}")

    response_raw: AgentResponse = yield operator_agent.run(
        messages=messages,
        session=thread,
    )

    logging.info(f"OperatorAgent response:-> {response_raw.to_dict()}")

    response = OperatorResponse.model_validate_json(response_raw.text)

    if response.handoff_agent == "WeatherAgent":
        user_ctx_raw = yield context.call_sub_orchestrator("weather_orchestration", input_=UserContext(
            user_id=user_ctx.user_id,
            input=response.message,
            timestamp=user_ctx.timestamp,
        ).model_dump())
        user_ctx = UserContext.model_validate(user_ctx_raw)
    else:
        message = f"(OperatorAgent) {response.message}"
        yield context.call_activity("send_message", {"user_id": user_ctx.user_id, "message": message})

        logging.info(f"Workflow {context.instance_id} is waiting for user input")
        receive = None
        deadline = context.current_utc_datetime + timedelta(days=1)
        user_input_task = context.wait_for_external_event("UserInput")
        timeout_task = context.create_timer(deadline)
        winner = yield context.task_any([user_input_task, timeout_task])
        if winner == user_input_task:
            timeout_task.cancel()
            receive = user_input_task.result
        elif winner == timeout_task:
            return
        user_ctx = UserContext.model_validate_json(receive)

        context.signal_entity(topic_entity_id, "increment_iteration", None)

    context.continue_as_new(input_=user_ctx.model_dump())
            