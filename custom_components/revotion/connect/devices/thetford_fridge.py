"""Thetford fridges: N4000 absorber (device 2049) and T2000 / TCU compressor (2050).

Wire schema from ``Brain_v2_ESPNOW/docs/node_payload_schemas.md`` ("Thetford
fridges") and the app models (``node_data_thetford_fridge_*_model.dart``). Flat
``dev_data``; booleans 0/1.

Both series:

    dev_stat    uint8  -- 0 not found, 1 available and off, 4 error, 20 room
                          sensor linked but silent, 21 running
    state       0/1    -- fridge on/off
    fridge_step uint8  -- cooling level 1..5, 0 = not reported
    door_open   0/1
    dc_volt     float  -- the fridge's own reading, about 2 V below the supply
                          under compressor load: diagnostic, never a battery value
    send_mode   0/1    -- 0 level, 1 temperature automatic (the node moves the
                          level to hold target_temp against a linked room sensor)
    target_temp float  -- setpoint of the automatic, -10..20 °C
    curr_temp   float  -- the linked room sensor; 20.0 is a placeholder while
                          dev_stat is 20, 0 without a linked sensor
    err         { err_code, err }

Compressor only: ``freezer_step`` (0 off, 1..3 by variant), ``night_mode``.
Absorber only: ``power_source`` (source *in use*: 0 none, 1 gas, 2 DC, 3 AC),
``auto_mode``, ``frame_heater``, ``d_plus``, ``ac_volt``. The energy *setting* is
the command-only key ``mode`` (0 automatic, 1 gas, 2 DC, 3 AC).

Commands are a **delta** like the app's ``toDataPayload``: the Brain puts the keys
it gets onto the fridge's latest report, and the node reads every field that
differs from its last report as a command. A full block (as for Dometic) would
turn back a level changed at the fridge's own panel.

- Level: ``send_mode`` 0 goes along when a room sensor is linked or the automatic
  runs -- while 1 is stored the node ignores a level on its own.
- Into the automatic: with ``target_temp`` (5 °C instead of a reported 0, which
  only says the node lost its setpoint). Back to levels: with ``fridge_step``.
- While off the fridge does not take level, freezer, night mode, frame heater and
  energy source. The app holds them back until it is switched on; here the
  command is refused with a message. On/off, cooling mode and target temperature
  work while off.

There is no ``climate`` entity: without a linked room sensor the fridge knows no
temperature at all, and a thermostat card would switch the cooling mode along
with on/off.

The N4000 write path has not been tested on a real unit (neither has the app's).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ...const import ConnectDevice
from ..descriptors import (
    BinarySensorSpec,
    ConnectDeviceDescriptor,
    EnumSensorSpec,
    NumberSpec,
    SelectSpec,
    SensorSpec,
    SwitchSpec,
)

DEV_STAT_NOT_FOUND = 0
DEV_STAT_SENSOR_SILENT = 20

STEP_MIN = 1
STEP_MAX = 5
STEP_FALLBACK = 3

TARGET_TEMP_MIN = -10
TARGET_TEMP_MAX = 20
TARGET_TEMP_FALLBACK = 5

SEND_MODE_LEVEL = 0
SEND_MODE_TARGET_TEMP = 1

ENERGY_AUTOMATIC = 0

# Fields of the fridge's own control frame: it takes them only while it is on.
_ONLY_WHILE_ON = ("fridge_step", "freezer_step", "night_mode", "frame_heater", "mode")

# Read-by-Identifier function IDs that settle the freezer variant (app
# ThetfordFreezerType.fromFunctionId): highest freezer level, 0 = none.
_FREEZER_MAX_BY_FUNC_ID = {0x0101: 1, 0x0102: 2, 0x0103: 3, 0x0110: 0, 0x0200: 0}

# Error numbers with a known meaning (app thetfordErrorText). 14..27 exist on
# compressor fridges only; 16, 18 and 24 are unused by Thetford.
_ERROR_CODES_COMMON = tuple(range(1, 14))
_ERROR_CODES_COMPRESSOR = (14, 15, 17, 19, 20, 21, 22, 23, 25, 26, 27)


def _int(value: Any) -> int | None:
    """Return a wire/config number (often a string in the config) as int."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _is_answering(data: Mapping[str, Any]) -> bool:
    """Return whether the fridge answers on the bus (else the values are empty)."""
    return data.get("dev_stat") != DEV_STAT_NOT_FOUND


def _has_step(data: Mapping[str, Any]) -> bool:
    """Return whether the fridge reports a level (0 = not reported)."""
    return _is_answering(data) and bool(data.get("fridge_step"))


def _has_room_temperature(data: Mapping[str, Any]) -> bool:
    """Return whether ``curr_temp`` is a reading, not the placeholder of state 20."""
    return data.get("dev_stat") not in (DEV_STAT_NOT_FOUND, DEV_STAT_SENSOR_SILENT)


def _has_room_sensor(conf: Mapping[str, Any]) -> bool | None:
    """Return whether a temperature NODE is linked (``temp_room``), None if not told."""
    if "temp_room" not in conf:
        return None
    room = conf["temp_room"]
    mac = room.get("MAC") if isinstance(room, Mapping) else None
    return bool(mac) and bool(str(mac).strip("0:"))


def freezer_max_step(conf: Mapping[str, Any]) -> int | None:
    """Return the highest freezer level, 0 without one, None while unknown.

    The detected function ID wins over the variant chosen in the app
    (``effectiveFreezerType``). Neither known -> None: the app then asks for the
    variant, and the entities wait for it.
    """
    detected = _FREEZER_MAX_BY_FUNC_ID.get(_int(conf.get("func_id")) or 0)
    if detected is not None:
        return detected
    return _int(conf.get("freezer_type")) or None


def _has_freezer_switch(conf: Mapping[str, Any]) -> bool | None:
    """Return whether the freezer only knows on and off."""
    steps = freezer_max_step(conf)
    return None if steps is None else steps == 1


def _has_freezer_levels(conf: Mapping[str, Any]) -> bool | None:
    """Return whether the freezer has more than one level."""
    steps = freezer_max_step(conf)
    return None if steps is None else steps > 1


def _energy_setting(data: Mapping[str, Any]) -> int | None:
    """Return the energy setting behind a report (app ``ThetfordAbsorberMode.fromReport``).

    The fridge reports the source in use. In manual mode without one (off, or the
    chosen source is missing) the setting cannot be read.
    """
    if not _is_answering(data) or "auto_mode" not in data:
        return None
    if data["auto_mode"]:
        return ENERGY_AUTOMATIC
    return data.get("power_source") or None


def _cooling_mode(data: Mapping[str, Any]) -> int | None:
    """Return the cooling mode (levels / automatic)."""
    return data.get("send_mode") if _is_answering(data) else None


def _command_delta(
    fragment: Mapping[str, Any],
    pending: Mapping[str, Any],
    reported: Mapping[str, Any],
    config: Mapping[str, Any],
) -> dict[str, Any]:
    """Build the changed-fields payload (app ``with*Command`` + ``toDataPayload``)."""
    command = dict(fragment)
    waiting = dict(pending)
    # ``mode`` never comes back under its own name, so check it by meaning.
    if "mode" in waiting and waiting["mode"] == _energy_setting(reported):
        del waiting["mode"]
    if command.get("state") == 0:
        # Switching off: settings for a running fridge are pointless now.
        waiting = {key: value for key, value in waiting.items() if key not in _ONLY_WHILE_ON}

    current = {**reported, **waiting}
    if command.get("send_mode") == SEND_MODE_TARGET_TEMP and "target_temp" not in command:
        target = current.get("target_temp") or TARGET_TEMP_FALLBACK
        command["target_temp"] = max(TARGET_TEMP_MIN, min(TARGET_TEMP_MAX, target))
    elif command.get("send_mode") == SEND_MODE_LEVEL and "fridge_step" not in command:
        step = current.get("fridge_step")
        command["fridge_step"] = step if step in range(STEP_MIN, STEP_MAX + 1) else STEP_FALLBACK
    elif "fridge_step" in command and (_has_room_sensor(config) or current.get("send_mode") == SEND_MODE_TARGET_TEMP):
        command["send_mode"] = SEND_MODE_LEVEL

    payload = {**waiting, **command}
    # A field of the other cooling mode does not belong into the command.
    if payload.get("send_mode") == SEND_MODE_TARGET_TEMP:
        payload.pop("fridge_step", None)
    elif payload.get("send_mode") == SEND_MODE_LEVEL:
        payload.pop("target_temp", None)
    return payload


def _changes_setting(key: str, payload: Mapping[str, Any], reported: Mapping[str, Any]) -> bool:
    """Return whether ``payload`` asks for another value than the fridge reports."""
    if key not in payload:
        return False
    if key == "mode":
        return payload[key] != _energy_setting(reported)
    if key == "fridge_step" and not reported.get(key):
        # No level reported: the fallback that goes along with the cooling mode.
        return payload[key] != STEP_FALLBACK
    return payload[key] != reported.get(key)


def _command_guard(payload: Mapping[str, Any], reported: Mapping[str, Any]) -> str | None:
    """Refuse what the Brain or the fridge would drop without an answer."""
    if not _is_answering(reported):
        return "connect_device_not_found"
    if payload.get("send_mode") == SEND_MODE_TARGET_TEMP and reported.get("dev_stat") == DEV_STAT_SENSOR_SILENT:
        return "thetford_room_sensor_silent"
    is_on = payload.get("state", reported.get("state"))
    if not is_on and any(_changes_setting(key, payload, reported) for key in _ONLY_WHILE_ON):
        return "thetford_fridge_off"
    return None


_SENSORS = (
    SensorSpec(
        path="dev_stat",
        key="dev_stat",
        name="Device status",
        entity_category="diagnostic",
        translation_key="connect_device_status",
    ),
    SensorSpec(
        path="err.err_code",
        key="err.err_code",
        name="Error code",
        entity_category="diagnostic",
        translation_key="connect_error_code",
    ),
    SensorSpec(
        path="curr_temp",
        key="curr_temp",
        name="Temperature",
        device_class="temperature",
        unit="°C",
        state_class="measurement",
        config_gate=_has_room_sensor,
        valid_if=_has_room_temperature,
        translation_key="thetford_temperature",
    ),
    SensorSpec(
        path="dc_volt",
        key="dc_volt",
        name="Voltage at the fridge",
        device_class="voltage",
        unit="V",
        state_class="measurement",
        entity_category="diagnostic",
        valid_if=_is_answering,
        translation_key="thetford_dc_voltage",
    ),
)


def _error_sensor(codes: tuple[int, ...]) -> EnumSensorSpec:
    """Return the translated error sensor for one series."""
    return EnumSensorSpec(
        path="err.err_code",
        key="error",
        name="Error",
        translation_key="thetford_error",
        value_map=((0, "none"), *((code, f"e{code:02d}") for code in codes)),
        entity_category="diagnostic",
        valid_if=_is_answering,
    )


_DOOR = BinarySensorSpec(
    path="door_open",
    key="door",
    name="Door",
    device_class="door",
    valid_if=_is_answering,
    translation_key="thetford_door",
)

_POWER_SWITCH = SwitchSpec(
    key="power",
    name="Fridge",
    path="state",
    write_key="state",
    valid_if=_is_answering,
    translation_key="thetford_fridge",
)

_NUMBERS = (
    NumberSpec(
        key="fridge_step_set",
        name="Cooling level",
        path="fridge_step",
        write_path="fridge_step",
        min_value=STEP_MIN,
        max_value=STEP_MAX,
        step=1,
        mode="slider",
        as_int=True,
        valid_if=_has_step,
        translation_key="thetford_cooling_level",
    ),
    NumberSpec(
        key="target_temp_set",
        name="Target temperature",
        path="target_temp",
        write_path="target_temp",
        min_value=TARGET_TEMP_MIN,
        max_value=TARGET_TEMP_MAX,
        step=1,
        unit="°C",
        device_class="temperature",
        config_gate=_has_room_sensor,
        valid_if=_is_answering,
        translation_key="thetford_target_temperature",
    ),
)

_COOLING_MODE = SelectSpec(
    key="cooling_mode",
    name="Cooling mode",
    path="send_mode",
    write_path="send_mode",
    options=("level", "automatic"),
    option_to_value={"level": SEND_MODE_LEVEL, "automatic": SEND_MODE_TARGET_TEMP},
    config_gate=_has_room_sensor,
    value_fn=_cooling_mode,
    translation_key="thetford_cooling_mode",
)

_LEGACY_PATHS = ("state", "fridge_step", "door_open", "send_mode", "target_temp", "err.err")


THETFORD_COMPRESSOR_DESCRIPTOR = ConnectDeviceDescriptor(
    device=ConnectDevice.THETFORD_FRIDGE_COMP,
    name="Thetford Fridge (Compressor)",
    command_delta=_command_delta,
    command_guard=_command_guard,
    sensors=_SENSORS,
    enum_sensors=(_error_sensor(_ERROR_CODES_COMMON + _ERROR_CODES_COMPRESSOR),),
    binary_sensors=(_DOOR,),
    switches=(
        _POWER_SWITCH,
        SwitchSpec(
            key="night_mode_set",
            name="Night mode",
            path="night_mode",
            write_key="night_mode",
            valid_if=_is_answering,
            translation_key="thetford_night_mode",
        ),
        SwitchSpec(
            key="freezer_set",
            name="Freezer",
            path="freezer_step",
            write_key="freezer_step",
            config_gate=_has_freezer_switch,
            valid_if=_is_answering,
            translation_key="thetford_freezer",
        ),
    ),
    numbers=(
        *_NUMBERS,
        NumberSpec(
            key="freezer_step_set",
            name="Freezer level",
            path="freezer_step",
            write_path="freezer_step",
            min_value=0,
            max_value=3,
            max_value_fn=freezer_max_step,
            step=1,
            mode="slider",
            as_int=True,
            config_gate=_has_freezer_levels,
            valid_if=_is_answering,
            translation_key="thetford_freezer_level",
        ),
    ),
    selects=(_COOLING_MODE,),
    legacy_mirror_paths=(*_LEGACY_PATHS, "freezer_step", "night_mode"),
)


THETFORD_ABSORBER_DESCRIPTOR = ConnectDeviceDescriptor(
    device=ConnectDevice.THETFORD_FRIDGE_ABS,
    name="Thetford Fridge (Absorber)",
    command_delta=_command_delta,
    command_guard=_command_guard,
    sensors=(
        *_SENSORS,
        SensorSpec(
            path="ac_volt",
            key="ac_volt",
            name="Mains voltage",
            device_class="voltage",
            unit="V",
            state_class="measurement",
            entity_category="diagnostic",
            valid_if=_is_answering,
            translation_key="thetford_ac_voltage",
        ),
    ),
    enum_sensors=(
        _error_sensor(_ERROR_CODES_COMMON),
        EnumSensorSpec(
            path="power_source",
            key="source_in_use",
            name="Source in use",
            translation_key="thetford_source_in_use",
            value_map=((0, "none"), (1, "gas"), (2, "v12"), (3, "ac")),
            valid_if=_is_answering,
        ),
    ),
    binary_sensors=(
        _DOOR,
        BinarySensorSpec(
            path="d_plus",
            key="engine_running",
            name="D+ (engine running)",
            device_class="running",
            entity_category="diagnostic",
            valid_if=_is_answering,
            translation_key="thetford_d_plus",
        ),
    ),
    switches=(
        _POWER_SWITCH,
        SwitchSpec(
            key="frame_heater_set",
            name="Frame heater",
            path="frame_heater",
            write_key="frame_heater",
            valid_if=_is_answering,
            translation_key="thetford_frame_heater",
        ),
    ),
    numbers=_NUMBERS,
    selects=(
        _COOLING_MODE,
        SelectSpec(
            key="energy_source",
            name="Energy source",
            path="auto_mode",
            write_path="mode",
            options=("automatic", "gas", "v12", "ac"),
            option_to_value={"automatic": ENERGY_AUTOMATIC, "gas": 1, "v12": 2, "ac": 3},
            value_fn=_energy_setting,
            translation_key="thetford_energy_source",
        ),
    ),
    legacy_mirror_paths=(*_LEGACY_PATHS, "power_source", "auto_mode", "frame_heater", "d_plus"),
)
