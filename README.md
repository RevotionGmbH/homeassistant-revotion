# Revotion Home Assistant Integration

[![HACS](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz)
[![HA Version](https://img.shields.io/badge/HA-2025.2%2B-blue.svg)](https://www.home-assistant.io)

A custom Home Assistant integration for [Revotion](https://revotion.de) digital control systems for campers and boats. Connects Brain and Node devices natively into Home Assistant with real-time MQTT data and full entity control.

## Features

- **Real-time data** via MQTT push (REST polling as fallback)
- **Multi-Brain support** -- add multiple Brains (camper + boat)
- **Multi-channel capabilities** -- Multiwhite & Multiswitch nodes expose one entity per channel
- **Connect devices** -- heaters (Truma Combi / CP plus, Alde, Eberspächer Airtronic, Autoterm Air), Dometic air conditioners and fridges, Thetford fridges, Votronic chargers, EcoFlow power stations, Thitronik alarm systems and the Victron energy family (BMV / SmartShunt, MPPT, Orion XS, Phoenix charger & inverter, CAN batteries) as native climate, switch, select, number, light, lock and alarm entities
- **Reliable commands** -- optimistic UI with real command acknowledgements from the Brain (firmware 2.3.3+): failures roll back and notify immediately
- **GPS tracking** -- camper/boat location on the HA map
- **Dynamic discovery** -- new nodes appear automatically when paired
- **German translations** included
- **Diagnostics** download for troubleshooting

## Requirements

- Home Assistant 2025.2.0 or newer
- Revotion Brain with WiFi connection (Brain version 2.3.2 or newer; some features -- Victron energy devices, total current, command acknowledgements, FreshJet input-current limit -- require 2.3.3)
- Revotion Flutter App (to generate the access token)

## Limitations

- **Internet required:** The integration talks to the Revotion cloud (`mqtt-ha.revotion.net`, `api-ha.revotion.net`), not directly to the Brain. Both the Brain and Home Assistant need an internet connection. Without it, all Revotion entities become unavailable, even when the Brain and Home Assistant share the same WiFi. Local control without the cloud is not available yet ([#3](https://github.com/RevotionGmbH/homeassistant-revotion/issues/3)).
- **Commands over WiFi only:** While the Brain is connected via cellular, values keep updating, but commands are blocked to protect the SIM data volume.
- **Bluetooth-only functions:** Home Assistant only sees what the Brain sends to the Revotion cloud. Functions the Revotion app reads directly from the Brain over Bluetooth are not available, in particular **leveling** (vehicle inclination). The `Level` sensor in Home Assistant is a tank level, not leveling.

<!-- ha-marketplace:exclude-start -->
## Installation

### Home Assistant 2026.11 or newer: Marketplace

The Marketplace is built into Home Assistant, nothing else has to be installed.

[![Open your Home Assistant instance and open this repository in the Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=RevotionGmbH&repository=homeassistant-revotion&category=integration)

1. In Home Assistant, go to **Settings > Marketplace** and search for **Revotion**
2. Select **Install**; Home Assistant continues with the setup, without a restart

If you installed Revotion through HACS before, there is nothing to do: Home Assistant takes it over into the Marketplace.

### Older Home Assistant versions: HACS

[![Open your Home Assistant instance and open this repository inside HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=RevotionGmbH&repository=homeassistant-revotion&category=integration)

1. Open [HACS](https://hacs.xyz) in Home Assistant, search for **Revotion** and click **Download**
2. Restart Home Assistant

### Manual

1. Copy the `custom_components/revotion/` folder into your HA `config/custom_components/` directory
2. Restart Home Assistant

<!-- ha-marketplace:exclude-end -->
## Configuration

1. In the Revotion App, open the **System** section and tap **REMOTE**
2. Under **Share remote access** tap your QR code to enlarge it
3. Tap **Copy**
4. In Home Assistant, go to **Settings > Devices & Services > Add Integration**
5. Search for **Revotion** and select it
6. Paste the copied text into the text field
7. Confirm the detected Brain name and MAC address

The integration automatically validates your token and sets up all discovered devices.

## Entities

| Capability | HA Platform | Entity Type | Description |
|------------|-------------|-------------|-------------|
| Switch | `switch` | SwitchEntity | On/off control for relay outputs |
| Two-Way | `cover` | CoverEntity | Bidirectional drive (OPEN/CLOSE/STOP) — awning/window/shutter |
| Temperature | `sensor` | SensorEntity | Temperature reading (Celsius) |
| Battery | `sensor` | SensorEntity | SOC, Voltage, Current, Temperature, Time Remaining, Time to Full, Charge Cycles |
| Level | `sensor` | SensorEntity | Tank level (Frischwasser, Grauwasser, etc.) |
| High Current | `sensor` | SensorEntity | High-current output monitoring |
| Ambient Light | `light` | LightEntity | RGBW light with brightness and color control |
| Multiwhite | `light` | LightEntity | Multi-channel light — one RGBW/brightness entity per channel |
| Multiswitch | `switch` | SwitchEntity | Multi-channel relay — one on/off entity per channel |
| Connect | `climate`, `switch`, `select`, `number`, `light`, `sensor`, `binary_sensor`, `lock`, `alarm_control_panel`, `button` | per device | Third-party devices behind a Connect node — heaters, AC, fridges, power stations, alarm systems, Victron energy devices; entities match the device type |
| Brain Online | `binary_sensor` | BinarySensorEntity | Brain connectivity status |
| GPS Position | `device_tracker` | TrackerEntity | Camper/boat location on map |

### Battery Sub-Entities

Each Battery capability creates multiple sensor entities:

| Sub-Entity | Unit | Device Class |
|------------|------|--------------|
| State of Charge | % | battery |
| Voltage | V | voltage |
| Current (per channel) | A | current |
| Temperature | C | temperature |
| Time Remaining | -- | duration |
| Time to Full | -- | duration |
| Charge Cycles | -- | -- |

### Switch Timer Attributes

Switch and light entities expose timer attributes when active:

- `timer_state`: "active" or "inactive"
- `timer_remaining`: "HH:MM:SS" countdown
- `timer_scheduled_utc`: ISO 8601 timestamp of scheduled end

## Dynamic Discovery

When you pair a new Node to your Brain, the integration automatically:
1. Detects the pair event via MQTT
2. Fetches the new Node's configuration from the Revotion API
3. Creates all corresponding devices and entities

When you unpair a Node, its entities are marked as **unavailable** (not deleted), preserving your automations and history.

## Token Renewal

Revotion tokens are valid for 180 days. When your token is about to expire (< 14 days remaining), Home Assistant shows a persistent notification. Once the token has expired, Home Assistant automatically asks for re-authentication:

1. Open the Revotion App > **System** > **REMOTE** > **Share remote access**
2. Tap the QR code, then **Copy**
3. Paste it into the re-authentication dialog in Home Assistant

Your devices, entities, and automations are preserved.

## Diagnostics

Download diagnostics from **Settings > Devices & Services > Revotion > 3 dots > Download diagnostics**. Includes MQTT connection status, token expiry, Brain/Node inventory, firmware versions, and recent error history. Sensitive data is automatically redacted (tokens fully, MAC addresses partially).

## Troubleshooting

| Issue | Solution |
|-------|----------|
| Entities show "unavailable" | Check if Brain is online in the Revotion App. Without an internet connection in the vehicle the integration cannot reach the Brain (see [Limitations](#limitations)) |
| Commands are refused | The Brain is on cellular; commands only work over WiFi (see [Limitations](#limitations)) |
| No real-time updates | Verify MQTT connection in diagnostics download |
| Token expired | Follow token renewal steps above |
| New node not appearing | Wait 5 seconds after pairing, then check HA |

## License

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE) for details.

Copyright 2026 Revotion GmbH
