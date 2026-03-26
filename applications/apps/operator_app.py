import logging
import time
import traceback
from datetime import datetime
import azure.functions as func
import azure.durable_functions as df
from agent_framework.azure import AgentFunctionApp

from activities import operator_activities
from applications.orchestrators import operator_orchestrator, weather_orchestrator
from entities import topic
from schemas.topic import UserContext


def create_operator_app(app: AgentFunctionApp):
    @app.route(route="operator/{function_name}")
    @app.durable_client_input(client_name="client")
    async def operator_http_start(req: func.HttpRequest, client: df.DurableOrchestrationClient):
        start = time.perf_counter()
        function_name = req.route_params.get("function_name")
        logging.info(f"HTTP trigger function processed a request for orchestrator: {function_name} with data: {req.get_body().decode()}")
        client_input = req.get_json()
        user_ctx = UserContext.model_validate(client_input)
        topic_entity_id = df.EntityId("Topic", user_ctx.user_id)
        try:
            topic = await client.read_entity_state(topic_entity_id)
            if topic.entity_exists and topic.entity_state.get("active", ""):
                logging.info(f"Current topic is {topic.entity_state}")
                await client.raise_event(
                    instance_id=topic.entity_state.get("active"), 
                    event_name="UserInput", 
                    event_data=user_ctx.model_dump(),
                )
                return func.HttpResponse(status_code=200)
            
            instance_id = await client.start_new(orchestration_function_name=function_name, client_input=req.get_json())
            return client.create_check_status_response(req, instance_id)
        except Exception as e:
            stack = traceback.format_exception(type(e), value=e, tb=e.__traceback__)
            logging.error(f"Error occurred: {e}\n{''.join(stack)}", exc_info=e, stack_info=True)
            return func.HttpResponse(
                body=f"internal server error: {e}", 
                status_code=500,
                mimetype="application/json",
            )
        finally:
            end = time.perf_counter()
            logging.info(f"TIME={datetime.now()}, METHOD=operator/{function_name}, DURATION={round((end - start) * 1000)}ms")
    
    
    @app.orchestration_trigger(context_name="context")
    def operator_orchestration(context: df.DurableOrchestrationContext):
        start = time.perf_counter()
        logging.info("Operator orchestrator started.")
        try:
            operator_agent = app.get_agent(context, "OperatorAgent")
            return (yield from operator_orchestrator.main(context, agents={
                "operator_agent": operator_agent,
            }))
        except Exception as e:
            logging.error(f"Error in operator_orchestrator: {e}", exc_info=e, stack_info=True)
        finally:
            end = time.perf_counter()
            logging.info(f"TIME={datetime.now()}, METHOD=operator_orchestrator, DURATION={round((end - start) * 1000)}ms")
    
    @app.orchestration_trigger(context_name="context")
    def weather_orchestration(context: df.DurableOrchestrationContext):
        start = time.perf_counter()
        logging.info("Weather orchestrator started.")
        try:
            weather_agent = app.get_agent(context, "WeatherAgent")
            return (yield from weather_orchestrator.main(context, agents={
                "weather_agent": weather_agent,
            }))
        except Exception as e:
            logging.error(f"Error in weather_orchestrator: {e}", exc_info=e, stack_info=True)
        finally:
            end = time.perf_counter()
            logging.info(f"TIME={datetime.now()}, METHOD=weather_orchestrator, DURATION={round((end - start) * 1000)}ms")


    @app.activity_trigger(input_name="payload")
    async def send_message(payload: dict):
        return await operator_activities.send_message(payload)
    

    @app.entity_trigger(context_name="context", entity_name="Topic")
    def Topic(context: df.DurableEntityContext):
        logging.info("Topic entity triggered.")
        return topic.Topic(context)

    
    return app