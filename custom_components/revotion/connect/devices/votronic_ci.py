"""Votronic CI-BUS power devices (device 2304): VBCS Triple, chargers, solar controllers.

Wire schema from ``Brain_v2_ESPNOW/docs/node_payload_schemas.md`` ("Votronic CI")
and the app model (``node_data_votronic_ci_model.dart``). ``dev_data`` carries
``dev_stat`` (0 no channel answers, 1 available) and four objects that are always
present, each with its own ``is_con``:

    charger      -- mains charger: cur, phases, outputs, flags, power_limit, silent_run
    converter    -- charging converter (alternator): cur, phase, flags, power_out_limit
    solar        -- solar controller: cur, panel_volt, phase, flags
    display_link -- battery voltages and charging profile over the combined cable

``is_con`` 0 means the object's values are empty, **not** that the channel is not
fitted: a VBCS Triple answers only while it charges. Values therefore read
"unknown" while their channel is silent, and an entity is created once its
channel was seen and then stays (``seen_path``) -- removing it whenever charging
ends would throw away names and areas.

Commands are a **delta** like the app's ``toDataPayload``. The app offers exactly
two switches, and so does this descriptor:

- "Reduce mains power": on sends ``silent_run`` 1, off clears the pair. Both
  charger keys always go out together: the unit reports one bit for the two and
  the Brain refuses a result with both on.
- "Reduce alternator load": ``converter.power_out_limit``.

The solar controller is read-only by protocol. Shown is what the app shows;
outputs, bypass, AES and the two unconfirmed Display-Link values are not.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from ...const import ConnectDevice
from ..control import merge_command_delta
from ..descriptors import (
    BinarySensorSpec,
    ConnectDeviceDescriptor,
    EnumSensorSpec,
    SensorSpec,
    SwitchSpec,
    read_block_path,
)

# Below this a battery voltage is no reading (app minPlausibleVoltage): the
# firmware also passes 0.00 V on as valid.
MIN_PLAUSIBLE_VOLTAGE = 1.0

_PHASES = ((0, "bulk"), (1, "absorption"), (2, "float"), (3, "storage"))

# Charging profile by Votronic code for 12 V systems (app VotronicChargeProgram);
# a 24 V system reports the code plus 100 and charges at twice the voltage.
_PROGRAMS_12V = (
    (24, "lead_acid"),
    (53, "gel"),
    (34, "agm_14_4"),
    (47, "agm_14_7"),
    (89, "lifepo4_13_9"),
    (82, "lifepo4_14_2"),
    (84, "lifepo4_14_4"),
    (86, "lifepo4_14_6"),
    (88, "lifepo4_14_8"),
)
_PROGRAMS_24V = (
    (124, "lead_acid"),
    (153, "gel"),
    (134, "agm_28_8"),
    (147, "agm_29_4"),
    (189, "lifepo4_27_8"),
    (182, "lifepo4_28_4"),
    (184, "lifepo4_28_8"),
    (186, "lifepo4_29_2"),
    (188, "lifepo4_29_6"),
)


def _all_set(*paths: str) -> Callable[[Mapping[str, Any]], bool]:
    """Return a data gate: every given flag is set."""
    return lambda data: all(read_block_path(data, path) for path in paths)


def _channel_answers(channel: str) -> Callable[[Mapping[str, Any]], bool]:
    """Return a data gate: the channel answers and the unit counts as available."""
    return _all_set("dev_stat", f"{channel}.is_con")


def _charger_is_charging(data: Mapping[str, Any]) -> bool:
    """Return whether the charger charges: an idle one reports phase 0 = bulk."""
    return _channel_answers("charger")(data) and bool(
        read_block_path(data, "charger.out1_active") or read_block_path(data, "charger.cur") > 0
    )


def _is_battery_voltage(path: str, *flags: str) -> Callable[[Mapping[str, Any]], bool]:
    """Return a data gate for a Display-Link voltage."""
    return lambda data: _all_set(*flags)(data) and read_block_path(data, path) >= MIN_PLAUSIBLE_VOLTAGE


def _mains_reduced(data: Mapping[str, Any]) -> int:
    """Return the app's one switch over the pair (``quietModeOn``)."""
    return int(bool(read_block_path(data, "charger.power_limit") or read_block_path(data, "charger.silent_run")))


def _command_guard(payload: Mapping[str, Any], reported: Mapping[str, Any]) -> str | None:
    """Refuse a switch whose channel does not answer: the Brain drops it silently."""
    if all(_channel_answers(channel)(reported) for channel in payload):
        return None
    return "votronic_channel_silent"


def _current(channel: str, name: str) -> SensorSpec:
    """Return the charging current of one channel."""
    return SensorSpec(
        path=f"{channel}.cur",
        key=f"{channel}.cur",
        name=name,
        device_class="current",
        unit="A",
        state_class="measurement",
        valid_if=_channel_answers(channel),
        seen_path=f"{channel}.is_con",
        translation_key=f"votronic_{channel}_current",
    )


def _phase(channel: str, path: str, name: str, valid_if: Callable[[Mapping[str, Any]], bool]) -> EnumSensorSpec:
    """Return the charging phase of one channel, readable only while it charges."""
    return EnumSensorSpec(
        path=path,
        key=f"{channel}_phase",
        name=name,
        translation_key=f"votronic_{channel}_phase",
        value_map=_PHASES,
        valid_if=valid_if,
        seen_path=f"{channel}.is_con",
    )


def _flag(channel: str, field: str, key: str, name: str, device_class: str | None = None) -> BinarySensorSpec:
    """Return one channel flag as a binary sensor."""
    return BinarySensorSpec(
        path=f"{channel}.{field}",
        key=key,
        name=name,
        device_class=device_class,
        valid_if=_channel_answers(channel),
        seen_path=f"{channel}.is_con",
        translation_key=f"votronic_{key}",
    )


VOTRONIC_CI_DESCRIPTOR = ConnectDeviceDescriptor(
    device=ConnectDevice.VOTRONIC_CI,
    name="Votronic",
    command_delta=merge_command_delta,
    command_guard=_command_guard,
    sensors=(
        SensorSpec(
            path="dev_stat",
            key="dev_stat",
            name="Device status",
            entity_category="diagnostic",
            translation_key="connect_device_status",
        ),
        _current("charger", "Mains charging current"),
        _current("converter", "Alternator charging current"),
        _current("solar", "Solar charging current"),
        SensorSpec(
            path="solar.panel_volt",
            key="solar.panel_volt",
            name="Panel voltage",
            device_class="voltage",
            unit="V",
            state_class="measurement",
            valid_if=_channel_answers("solar"),
            seen_path="solar.is_con",
            translation_key="votronic_panel_voltage",
        ),
        SensorSpec(
            path="display_link.bat_volt",
            key="display_link.bat_volt",
            name="Board battery voltage",
            device_class="voltage",
            unit="V",
            state_class="measurement",
            valid_if=_is_battery_voltage("display_link.bat_volt", "display_link.is_con"),
            seen_path="display_link.is_con",
            translation_key="votronic_board_voltage",
        ),
        SensorSpec(
            path="display_link.start_volt",
            key="display_link.start_volt",
            name="Starter battery voltage",
            device_class="voltage",
            unit="V",
            state_class="measurement",
            valid_if=_is_battery_voltage(
                "display_link.start_volt", "display_link.is_con", "display_link.start_volt_av"
            ),
            seen_path="display_link.start_volt_av",
            translation_key="votronic_starter_voltage",
        ),
    ),
    enum_sensors=(
        _phase("charger", "charger.bat1_phase", "Mains charging phase", _charger_is_charging),
        _phase(
            "converter",
            "converter.bat1_phase",
            "Alternator charging phase",
            _all_set("dev_stat", "converter.is_con", "converter.active"),
        ),
        _phase("solar", "solar.phase", "Solar charging phase", _all_set("dev_stat", "solar.is_con", "solar.active")),
        EnumSensorSpec(
            path="display_link.charge_prog",
            key="charging_profile",
            name="Charging profile",
            translation_key="votronic_charging_profile",
            value_map=_PROGRAMS_12V + _PROGRAMS_24V,
            entity_category="diagnostic",
            valid_if=_all_set("display_link.is_con", "display_link.charge_prog_av"),
            seen_path="display_link.charge_prog_av",
        ),
    ),
    binary_sensors=(
        _flag("charger", "error", "charger_fault", "Mains charger fault", "problem"),
        _flag("charger", "reduced_power", "charger_reduced_power", "Mains charger reduced power"),
        _flag("charger", "solar_priority", "solar_priority", "Solar priority"),
        _flag("converter", "active", "converter_active", "Charging converter running", "running"),
        _flag("converter", "error", "converter_fault", "Charging converter fault", "problem"),
        _flag("converter", "reduced_power", "converter_reduced_power", "Charging converter reduced power"),
        _flag("solar", "error", "solar_fault", "Solar controller fault", "problem"),
        _flag("solar", "reduced_power", "solar_reduced_power", "Solar controller reduced power"),
    ),
    switches=(
        SwitchSpec(
            key="reduce_mains_power",
            name="Reduce mains power",
            path="charger.silent_run",
            write_key="charger.silent_run",
            extra_command_fields={"charger.power_limit": 0},
            value_fn=_mains_reduced,
            valid_if=_channel_answers("charger"),
            seen_path="charger.is_con",
            translation_key="votronic_reduce_mains_power",
        ),
        SwitchSpec(
            key="reduce_alternator_load",
            name="Reduce alternator load",
            path="converter.power_out_limit",
            write_key="converter.power_out_limit",
            valid_if=_channel_answers("converter"),
            seen_path="converter.is_con",
            translation_key="votronic_reduce_alternator_load",
        ),
    ),
    legacy_mirror_paths=(
        *(
            f"charger.{field}"
            for field in (
                "is_con",
                "power_limit",
                "silent_run",
                "silent_mode",
                "reduced_power",
                "error",
                "out1_active",
                "out2_active",
                "out3_active",
                "solar_priority",
                "bat1_phase",
                "bat2_phase",
            )
        ),
        *(
            f"converter.{field}"
            for field in (
                "is_con",
                "power_out_limit",
                "active",
                "reduced_power",
                "error",
                "bat1_active",
                "reverse_charging",
                "bypass_active",
                "bat1_phase",
            )
        ),
        *(f"solar.{field}" for field in ("is_con", "phase", "active", "reduced_power", "error", "aes_active", "mpp")),
        *(
            f"display_link.{field}"
            for field in (
                "is_con",
                "start_volt_av",
                "charge_prog",
                "charge_prog_av",
                "dev_temp",
                "dev_temp_av",
                "dev_temp_conf",
                "charge_pwr",
                "charge_pwr_av",
                "charge_pwr_conf",
            )
        ),
    ),
)
