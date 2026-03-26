import logging
import azure.durable_functions as df

def Topic(context: df.DurableEntityContext):
    logging.info("Topic triggered.")
    current_value: dict = context.get_state(lambda: {"active": "", "sessions": {}, "iteration": 0})
    operation = context.operation_name
    if operation == "update":
        input = context.get_input()
        current_value.update(input)
    elif operation == "reset":
        current_value = {"active": "", "sessions": {}, "iteration": 0}
    elif operation == "increment_iteration":
        current_value["iteration"] += 1
        try:
            input = int(context.get_input())
            if current_value["iteration"] >= input:
                context.set_result(False)
            else:
                context.set_result(True)
        except (TypeError, ValueError):
            context.set_result(True)
    elif operation == "get":
        context.set_result(current_value)
    context.set_state(current_value)
    