"""Scripted conversation agent that records the LLM context."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Literal

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import DOMAIN

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([ProbeAgent(entry)])


def _jsonable(obj):
    try:
        json.dumps(obj)
        return obj
    except TypeError:
        return str(obj)


class ProbeAgent(conversation.ConversationEntity, conversation.AbstractConversationAgent):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_supported_features = conversation.ConversationEntityFeature.CONTROL

    def __init__(self, entry: ConfigEntry) -> None:
        self.entry = entry
        self._attr_unique_id = entry.entry_id

    @property
    def supported_languages(self) -> list[str] | Literal["*"]:
        return MATCH_ALL

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        conversation.async_set_agent(self.hass, self.entry, self)

    async def async_will_remove_from_hass(self) -> None:
        conversation.async_unset_agent(self.hass, self.entry)
        await super().async_will_remove_from_hass()

    async def _async_handle_message(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
    ) -> conversation.ConversationResult:
        # Same call real LLM agents make (e.g. ollama/conversation.py).
        await chat_log.async_provide_llm_data(
            user_input.as_llm_context(DOMAIN),
            [llm.LLM_API_ASSIST],
            None,
            user_input.extra_system_prompt,
        )

        system_prompt = chat_log.content[0].content
        tools = []
        if chat_log.llm_api:
            try:
                from voluptuous_openapi import convert
            except ImportError:
                convert = None
            for t in chat_log.llm_api.tools:
                params = None
                if convert is not None:
                    try:
                        params = convert(t.parameters)
                    except Exception:  # noqa: BLE001
                        params = None
                tools.append(
                    {
                        "name": t.name,
                        "description": t.description,
                        "parameters": params or {"type": "object", "properties": {}},
                    }
                )

        script_path = Path(self.hass.config.path("probe_script.json"))
        script = []
        if script_path.exists():
            script = json.loads(await self.hass.async_add_executor_job(script_path.read_text))

        executed = []
        if script:
            calls = [llm.ToolInput(tool_name=c["tool"], tool_args=c.get("args", {})) for c in script]
            async for result in chat_log.async_add_assistant_content(
                conversation.AssistantContent(
                    agent_id=user_input.agent_id, content=None, tool_calls=calls
                )
            ):
                executed.append(
                    {"tool": result.tool_name, "result": _jsonable(result.result.data if hasattr(result.result, "data") else result.result), "error": getattr(result.result, "error", None)}
                )

        chat_log.async_add_assistant_content_without_tools(
            conversation.AssistantContent(
                agent_id=user_input.agent_id, content="probe done"
            )
        )

        record = {
            "time": datetime.now().isoformat(),
            "user_text": user_input.text,
            "system_prompt": system_prompt,
            "tools": tools,
            "scripted_tool_calls": script,
            "tool_results": executed,
        }
        log_dir = Path(self.hass.config.path("probe_logs"))

        def _write():
            log_dir.mkdir(exist_ok=True)
            path = log_dir / f"{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.json"
            path.write_text(json.dumps(record, ensure_ascii=False, indent=2, default=str))
            (log_dir / "latest.json").write_text(path.read_text())

        await self.hass.async_add_executor_job(_write)
        _LOGGER.info("probe turn recorded, %d tool calls", len(executed))
        return conversation.async_get_result_from_chat_log(user_input, chat_log)
