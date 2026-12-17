"""Exercise real HA template entities with a simulated climate device."""
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant import bootstrap, loader


async def check(folder: str) -> None:
    hass = HomeAssistant(folder)
    device = "climate.voice_ac"
    switch = "switch.voice_ac_power"
    calls = []

    async def record(call: ServiceCall) -> None:
        assert call.data["entity_id"] in (device, [device])
        calls.append(call.service)

    for action in ("turn_on", "turn_off"):
        hass.services.async_register("climate", action, record)
    package = yaml.safe_load(Path("modules/voice_ac_control/config/package.yaml").read_text())
    loader.async_setup(hass)
    assert await bootstrap.async_from_config_dict(package, hass)
    await hass.async_start()
    await hass.async_block_till_done()
    for state, expected, action in [
        ("off", "off", "turn_on"), ("cool", "on", "turn_off"),
        ("unavailable", "unavailable", None), ("unknown", "unavailable", None),
        ("off", "off", None),
    ]:
        hass.states.async_set(device, state)
        await hass.async_block_till_done()
        assert hass.states.get(switch).state == expected
        if action:
            await hass.services.async_call("switch", action, {"entity_id": switch}, blocking=True)
            await hass.async_block_till_done()
            assert hass.states.get(switch).state == expected
    assert calls == ["turn_on", "turn_off"]
    await hass.async_stop()


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        asyncio.run(check(directory))
