"""Probe Agent: a scripted stand-in for an LLM conversation agent.

It does not call any model. On every conversation turn it:
1. asks Home Assistant to build the LLM context exactly as a real LLM agent would
   (system prompt + tools from the Assist API),
2. records that context to config/probe_logs/,
3. optionally executes tool calls listed in config/probe_script.json, the same way a
   real agent's tool calls are executed (ChatLog.async_add_assistant_content).

This lets us observe what text reaches the model and what happens to tool calls,
without depending on how a particular model behaves.
"""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

DOMAIN = "probe_agent"
PLATFORMS = [Platform.CONVERSATION]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
