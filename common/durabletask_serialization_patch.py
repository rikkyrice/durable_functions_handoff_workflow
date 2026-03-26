from __future__ import annotations

import json
import logging
from typing import Any


def _make_jsonable(value: Any, *, _seen: set[int] | None = None) -> Any:
    """Best-effort conversion to JSON-serializable primitives.

    Durable Functions entity state must be JSON-serializable.
    This helper converts common containers and known serializable objects.
    """

    if _seen is None:
        _seen = set()

    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    value_id = id(value)
    if value_id in _seen:
        return "<circular>"
    _seen.add(value_id)

    if isinstance(value, dict):
        return {str(k): _make_jsonable(v, _seen=_seen) for k, v in value.items()}

    if isinstance(value, (list, tuple, set)):
        return [_make_jsonable(v, _seen=_seen) for v in value]

    # Agent Framework objects usually implement `to_dict()`.
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        try:
            return _make_jsonable(to_dict(), _seen=_seen)
        except Exception:
            return str(value)

    # Pydantic v2
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        try:
            return _make_jsonable(model_dump(), _seen=_seen)
        except Exception:
            return str(value)

    as_dict = getattr(value, "__dict__", None)
    if isinstance(as_dict, dict) and as_dict:
        return _make_jsonable(as_dict, _seen=_seen)

    return str(value)


def patch_durabletask_unknown_content_serialization() -> None:
    """Patch durabletask unknown content serialization to be JSON-safe.

    Background:
    - agent_framework can emit Content types like `mcp_server_tool_call` / `mcp_server_tool_result`.
    - agent_framework_durabletask currently doesn't map these in DurableAgentStateContent.from_ai_content,
      so they become DurableAgentStateUnknownContent.
    - Default UnknownContent serialization stores the raw Content object into entity state.
    - Azure Durable Functions then fails JSON serialization because Content has no `to_json`.

    This patch changes DurableAgentStateUnknownContent.to_dict() to convert its payload into
    JSON-serializable primitives (via `to_dict()` or string fallback).
    """

    try:
        from agent_framework_durabletask._constants import DurableStateFields
        from agent_framework_durabletask._durable_agent_state import DurableAgentStateUnknownContent
    except Exception as exc:
        # If we can't patch this, we'll rely on `Content.to_json` patch.
        logging.getLogger(__name__).warning(
            "durabletask patch skipped (imports failed): %s",
            exc,
        )
        return

    def _to_dict_patched(self: Any) -> dict[str, Any]:
        content = getattr(self, "content", None)
        return {
            DurableStateFields.TYPE_DISCRIMINATOR: getattr(self, "type", "unknown"),
            DurableStateFields.CONTENT: _make_jsonable(content),
        }

    DurableAgentStateUnknownContent.to_dict = _to_dict_patched  # type: ignore[assignment]

    logging.getLogger(__name__).info("Patched DurableAgentStateUnknownContent.to_dict for JSON-safe entity state")


def patch_durable_entity_from_json_util() -> None:
    """Replace DurableEntityContext.from_json with a version that tolerates plain dicts.

    Root cause:
    - DurableEntityContext.from_json calls from_json_util(serialized_state).
    - from_json_util uses json.loads with object_hook=_deserialize_custom_object.
    - _deserialize_custom_object raises TypeError for any plain dict lacking `from_json`.
    - agent_framework_durabletask stores entity state as plain JSON dicts, so it always fails.

    Previous attempts (patching from_json_util or _deserialize_custom_object in module dict)
    did not reliably take effect in the Azure Functions Python 3.13 runtime.

    This patch replaces the classmethod itself — there is no indirection via module globals,
    so it is guaranteed to work regardless of import order or runtime environment.
    """
    import json as _json
    from typing import Any, Dict, List, Tuple

    try:
        from azure.durable_functions.models.DurableEntityContext import DurableEntityContext
    except Exception as exc:
        logging.getLogger(__name__).warning(
            "patch_durable_entity_from_json_util: import failed — %s", exc
        )
        return

    @classmethod  # type: ignore[misc]
    def _safe_from_json(cls, json_str: str) -> Tuple[Any, List[Dict[str, Any]]]:
        """Drop-in replacement for DurableEntityContext.from_json.

        Identical to the original, except the state is deserialized with plain
        json.loads (no object_hook) so plain dicts are returned as-is.
        """
        json_dict = _json.loads(json_str)
        json_dict["name"] = json_dict["self"]["name"]
        json_dict["key"] = json_dict["self"]["key"]
        json_dict.pop("self")

        serialized_state = json_dict["state"]
        if serialized_state is not None:
            # Use plain json.loads — no object_hook.
            # The original hook (_deserialize_custom_object) raises TypeError for
            # plain dicts, which is what agent_framework_durabletask stores.
            json_dict["state"] = _json.loads(serialized_state)

        batch = json_dict.pop("batch")
        return cls(**json_dict), batch

    DurableEntityContext.from_json = _safe_from_json  # type: ignore[method-assign]
    logging.getLogger(__name__).info(
        "Patched DurableEntityContext.from_json to tolerate plain-dict entity state"
    )


def patch_agent_framework_content_to_json() -> None:
    """Patch agent_framework.Content to satisfy Durable Functions JSON serializer.

    Azure Functions durable entity state JSON serialization uses a custom default
    that requires unknown objects to implement `to_json()`.

    We can't control what ends up in entity state from 3rd-party libs, so we
    provide a minimal `to_json()` for Content that returns JSON-safe primitives.
    """

    try:
        from agent_framework import Content  # type: ignore
    except Exception as exc:
        logging.getLogger(__name__).warning("Content.to_json patch skipped (import failed): %s", exc)
        return

    if hasattr(Content, "to_json"):
        logging.getLogger(__name__).info("Content.to_json already exists; skipping patch")
        return

    def _content_to_json(self: Any) -> Any:
        to_dict = getattr(self, "to_dict", None)
        if callable(to_dict):
            try:
                return _make_jsonable(to_dict())
            except Exception:
                return str(self)
        # Fall back to a string representation.
        return str(self)

    # Durable serializer expects `to_json` to exist; returning a dict/list/primitive is OK.
    Content.to_json = _content_to_json  # type: ignore[attr-defined]

    # Nice-to-have for other callers.
    if not hasattr(Content, "to_json_string"):
        Content.to_json_string = lambda self: json.dumps(Content.to_json(self), ensure_ascii=False)  # type: ignore[attr-defined]

    logging.getLogger(__name__).info("Patched agent_framework.Content.to_json for Durable Functions")


def patch_mcp_tool_event_loop_reset() -> None:
    """Patch AgentEntity.run() to reset MCP tool connections before each invocation.

    Root cause:
    - Durable Functions entity handler calls asyncio.run() for each "run" operation.
    - asyncio.run() creates a NEW event loop and CLOSES it when done.
    - MCPStreamableHTTPTool stores _exit_stack (AsyncExitStack) and session across
      invocations as instance-level state on the shared ChatAgent / tool object.
    - On the FIRST tool call: connect() runs, opens _exit_stack resources in event
      loop A, asyncio.run() ends → loop A is CLOSED → _exit_stack resources are dead.
    - On the SECOND invocation: asyncio.run() creates loop B; MCPStreamableHTTPTool
      still thinks is_connected=True and tries to reuse loop-A resources → crash
      → entity fails → queue message invisible for 30 minutes.
    - (Second call recovers because ClosedResourceError triggers reconnect() which
      resets the exit stack and opens fresh resources in loop B.)

    Fix: wrap AgentEntity.run() so that all MCPStreamableHTTPTool instances attached
    to the agent are forcibly reset (is_connected=False, session=None, fresh
    AsyncExitStack) before each invocation, ensuring connect() always runs in the
    current event loop.
    """
    try:
        from agent_framework_durabletask._entities import AgentEntity
        from agent_framework import MCPStreamableHTTPTool
    except Exception as exc:
        logging.getLogger(__name__).warning(
            "patch_mcp_tool_event_loop_reset: imports failed — %s", exc
        )
        return

    import httpx
    from contextlib import AsyncExitStack

    original_run = AgentEntity.run

    async def _run_with_mcp_reset(self: Any, request: Any) -> Any:
        # Reset all MCP tool connections so they re-connect in the current event loop.
        #
        # Root cause:
        # - ConfiguredAgentEntity is instantiated ONCE and its run() is called
        #   via asyncio.run() for each entity operation, creating a new event loop
        #   every time.
        # - ChatAgent stores MCPStreamableHTTPTool instances in agent.mcp_tools
        #   (NOT agent.tools — non-MCP tools go there).  The previous patch was
        #   checking agent.tools, so it silently found nothing and never reset
        #   the MCP connection.
        # - After asyncio.run() closes loop A, the httpx.AsyncClient connection
        #   pool and the MCP ClientSession are bound to dead OS resources.
        #   On the next asyncio.run() (loop B), connect() reuses these stale
        #   objects → session.call_tool() awaits a response that never arrives
        #   → hangs for the full 30-minute functionTimeout.
        #
        # Fix: iterate agent.mcp_tools (the correct attribute), recreate the
        # httpx client (don't await aclose on the old one — its transports are
        # already dead and aclose() could hang), and reset session state so
        # connect() always opens fresh connections in the current event loop.
        agent = getattr(self, "agent", None)
        # MCPTools are stored in agent.mcp_tools, NOT agent.tools.
        mcp_tools: list[Any] = getattr(agent, "mcp_tools", None) or []
        for tool in mcp_tools:
            if isinstance(tool, MCPStreamableHTTPTool):
                try:
                    # ── 1. Recreate the httpx client ──────────────────────────
                    # Replace unconditionally: even if the entity has never run,
                    # the client was created at startup (no event loop) and its
                    # internal state must be fresh for the current loop.
                    # Do NOT await old_client.aclose() — the old transports are
                    # bound to a now-closed event loop; aclose() can hang.
                    old_client: httpx.AsyncClient | None = getattr(tool, "_httpx_client", None)
                    if isinstance(old_client, httpx.AsyncClient):
                        tool._httpx_client = httpx.AsyncClient(
                            headers=dict(old_client.headers),
                            timeout=old_client.timeout,
                        )
                        logging.getLogger(__name__).debug(
                            "Recreated _httpx_client for MCPStreamableHTTPTool '%s'", tool.name
                        )

                    # ── 2. Reset MCP session state ────────────────────────────
                    if tool.is_connected:
                        tool.session = None
                        tool.is_connected = False
                        tool._exit_stack = AsyncExitStack()
                        logging.getLogger(__name__).debug(
                            "Reset MCPStreamableHTTPTool '%s' session state for new event loop",
                            tool.name,
                        )
                except Exception as exc:
                    logging.getLogger(__name__).warning(
                        "Could not reset MCPStreamableHTTPTool '%s': %s", tool.name, exc
                    )
        return await original_run(self, request)

    AgentEntity.run = _run_with_mcp_reset  # type: ignore[method-assign]
    logging.getLogger(__name__).info(
        "Patched AgentEntity.run to reset MCP tool event-loop state before each invocation"
    )
