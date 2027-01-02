<p align="center">
  <img src="docs/banner.jpg" alt="Simple Open Camper GX" width="100%">
</p>

# Simple Open Camper GX

[Deutsch](README.md) · **English**

Shows the values of a [Simple Open Camper](https://github.com/cyclemat/simple-open-camper) panel on a Victron GX
device (Cerbo GX, Ekrano, Venus GX, Raspberry Pi with Venus OS) – as devices of their own in the device list, on
the GX display, in the Remote Console and in VRM.

> **⚠️ Beta – not everything is tested yet.** So far only checked with a simulator (PC instead of a panel) on a
> Cerbo GX (Venus OS v3.72 and v3.90-beta21), **not yet with a real panel**. Checked: the devices are created
> correctly on D-Bus and commands arrive; how inputs/sensors and GPS (v0.4) look on the GX screen and in VRM is
> still open. v0.5 (catalogue revision, lock for unreachable devices) is only tested offline, not yet on the GX. v0.6 (storage for the GX app editor) and v0.7 (setup menu, load apps) only in Victron's test container.
> Use at your own risk – please report problems as an issue.

## What is shown

| On the panel | On the GX |
|---|---|
| Tanks and levels (fresh water, waste water, diesel …) | Tank with level and remaining volume |
| Gas bottles (Mopeka, Rotarex …) | Tank "LPG" |
| Temperature and humidity sensors | Temperature sensor (room, fridge, outdoor …) |
| Batteries (Bluetooth BMS etc.) | Battery with state of charge, voltage, current, cells |
| Lights, Zigbee and other switches | Switch cards (on/off, dimmable) on the switch pane |
| Heater (e.g. Truma Combi) | Card group: setpoint with actual value, heating level, hot water, energy, fan |
| Door/window contacts, water and motion sensors (e.g. Zigbee) | Inputs on the switch pane (display only) |
| Panel GPS (GPS module, Meshtastic, phone) | GPS device: position, speed, course – also in VRM (map, geofence) |

> **Important: switches, heater and sensors currently only work with the Venus OS beta v3.90-beta21**
> (or newer; update channel "Beta" on the GX). The required cards on the switch pane are not (fully) available
> in the regular Venus OS release yet. Tanks, temperatures and batteries also work with the regular release
> (tested with v3.72), GPS too (Venus OS has supported GPS devices for a long time; tested only with the beta). Older versions simply don't show switches and sensors – everything else still works.

**Batteries display only:** the driver sets no charge limits and no DVCC. A panel battery never becomes the BMS
nor the GX battery monitor: the driver **only creates batteries when a device is selected explicitly under
*Settings → System setup → Battery monitor*** (or "No battery monitor"). With "Automatic" (factory default) no panel
batteries appear – otherwise the GX could use the panel's state of charge for ESS, generator start/stop etc.
Tanks and temperatures still show up.

**Control from the GX:** switches and heater can only be operated on the GX when "Allow control from the GX" is
switched on at the panel (off by default) – otherwise the cards are locked and only show the state. The panel
executes every command itself, the devices' protections stay active. By default the cards only appear on the GX
display and in the Remote Console on the local network; VRM has its own switch on the panel. Switches that need a
confirmation or a code on the panel (e.g. an alarm system) are reported as locked (`"lock": true`): the GX only
shows them and rejects every command, because it cannot ask for confirmation. If a device is currently not
reachable from the panel (e.g. a Zigbee lamp offline), its card is locked as well until the panel reports a
state again.

**Inputs and sensors:** contacts and sensors appear on the GX as inputs (GenericInput) – display only, the GX
cannot change anything there. States are shown as text (closed/open, OK/alarm, yes/no …). If the panel reports a
weak sensor battery, the GX shows "Sensor battery low"; without a valid value or when the panel is gone, "Fault".
Without a group the panel's inputs and switches share one card, with a group each group gets its own card.

## Install with PackageManager (recommended)

Requirement: kwindrem's [SetupHelper](https://github.com/kwindrem/SetupHelper) is installed (it brings the
PackageManager – the same one used by GuiMods and TailscaleGX).

1. On the GX: **Settings → PackageManager → Inactive packages → new**
2. Enter:
   - Package name: `SimpleOpenCamperGX`
   - GitHub user: `cyclemat`
   - GitHub branch or tag: `main`
3. **Proceed** – then pick the package under **Active packages** and press **Install**.

The service starts right away and after every reboot. After a Venus OS update the PackageManager reinstalls it
automatically. **From Venus OS v3.90 (GX Apps)** the package also installs the GX app "Simple Open Camper" (with
Victron's own installer, enabled; the same or a newer version is kept); removing the package removes it too.

## Install via SSH (without the PackageManager menu)

SetupHelper still has to be installed.

```sh
cd /data
wget -O sogx.tgz https://github.com/cyclemat/SimpleOpenCamperGX/archive/refs/heads/main.tar.gz
tar -xzf sogx.tgz && rm sogx.tgz
rm -rf SimpleOpenCamperGX && mv SimpleOpenCamperGX-main SimpleOpenCamperGX
/data/SimpleOpenCamperGX/setup install
```

Remove: `/data/SimpleOpenCamperGX/setup uninstall` (or **Uninstall** in the PackageManager).

## Panel setup

In the panel's web editor: tab **Victron** → card **Send to Victron GX** → switch on "Send values to the GX
(beta)" and pick the tanks, sensors and batteries that should appear (panel firmware 0.2.56 or newer).
Switches, heater and sensors follow with a later panel version. The panel uses its existing connection to the GX MQTT broker
(port 1883). MQTT must be enabled on the GX: *Settings → Services → MQTT (plaintext)*.

If the panel goes offline, the GX shows the devices as "not connected" after 90 seconds. Switching sending off on
the panel removes them.

## Testing without a panel (simulator)

The simulator `tools/sim_panel.py` lets you try the driver **without a panel** – or check that everything shows
up correctly on the GX before connecting the real panel. It is a small Python program for a PC (Windows, Linux,
macOS) that behaves like a panel: it logs in to the GX MQTT broker, sends a catalogue and then values all the
time, just like the panel does.

**Requirements**

- Python 3 on the PC (no extra packages needed).
- The PC can reach the GX on the network (same Wi-Fi/LAN or via a VPN such as Tailscale).
- MQTT access is enabled on the GX: *Settings → Services/Integrations → MQTT access (plaintext, port 1883)*.
- The SimpleOpenCamperGX driver is installed on the GX (see above).

**Starting**

Download `tools/sim_panel.py` from this repo (or clone the repo), then in a command prompt or terminal:

```sh
python tools/sim_panel.py <GX IP>              # send values for 5 minutes
python tools/sim_panel.py <GX IP> 15           # 15 minutes
python tools/sim_panel.py <GX IP> --ohne-gps   # without a test GPS position
python tools/sim_panel.py <GX IP> --weg        # remove the test devices again
```

**What happens**

The GX then shows (device list, overview and switch pane):

| Test device | On the GX |
|---|---|
| Fresh water, waste water, gas | Tanks with slowly changing level |
| Indoor, fridge | Temperature sensors (indoor with humidity) |
| Test battery (4 cells) | Battery – only if the GX battery monitor is selected explicitly |
| GPS panel | GPS device with a **test position** (drives in a circle) |
| Kitchen light, living room light (dimmable), water pump | Switch cards (Venus OS v3.90-beta21 or newer) |
| Truma Combi | Card group: room temperature, heating level, hot water, energy, fan (Venus OS v3.90-beta21 or newer) |
| Alarm system, alarm triggered | Group "Alarm": locked switch (display only) and sensor |
| Pump, interior light, exterior light, battery, leisure/starter battery | Group "E-Block": switches, selection leisure/vehicle, voltages |
| Door, window, water sensor, motion, outdoor, humidity | Inputs (Venus OS v3.90-beta21 or newer), change by themselves |

If you operate a card on the GX (e.g. kitchen light), the simulator prints "Befehl vom GX ausgeführt" (command
from the GX executed) and reports the new state back – so the whole path GX → panel → GX can be checked. For the
locked "Alarm system" switch nothing must arrive.

**Options**

| Option | Effect |
|---|---|
| `<minutes>` | send values this long (default 5) |
| `--nur-anzeigen` | control from the GX locked (like the panel setting off) – all cards display only |
| `--vrm` | also show the cards in VRM/remote UIs (otherwise only GX display and Remote Console in the LAN) |
| `--ohne-gps` | no test GPS – otherwise the test position may show up in VRM (map, history) |
| `--weg` | delete the catalogue: all test devices disappear from the GX |

**Notes**

- After the end the test devices stay on the GX and show "not connected" after 90 s; `--weg` removes them.
- If the connection drops (Wi-Fi, VPN), the simulator reconnects by itself.
- The simulator is called "Simulator" on the GX (panel id `simpanel`) and does not disturb a real panel.
- The GPS position is a **made-up test position** in the middle of Germany. If you use VRM, better start with
  `--ohne-gps`.

## GX app "Camper" (beta, Venus OS v3.90-beta21 or newer with GX Apps)

Victron is currently testing **GX Apps**: small add-on apps that put their own page into the GX navigation
bar. The `gx-app/` folder holds the app **Simple Open Camper** with the page **Camper** – a tile view in the
style of the panel instead of the device list:

- Tabs **Tanks & battery** (fill level as a coloured background, litres or voltage · power), **Climate**
  (temperatures, humidity) and **one tab per panel group** (e.g. lights, Truma Combi, E-Block, alarm,
  sensors).
- Switch tiles: tap toggles on/off; **− / +** for dimmers, set temperature, levels and sliders, **‹ ›** for
  selections (e.g. heating level off/eco/high). Tiles that are on glow amber, locked switches show "locked" and
  cannot be operated, sensors with a fault are marked.
- Only devices of this driver are shown (product name "Simple Open Camper"); the app never bypasses the GX –
  it writes the same values as the GX switch page, and the panel checks every command.
- **Editing on the GX** (pencil at the top right, access level "Installer"): move tiles with ‹ ›, tap one for
  its own name, another or a new tab and hiding; move, rename and hide tabs; "Reset all" brings back the
  layout of the panel. The layout stays on the GX (setting `/Settings/SimpleOpenCamper/Layout`, created by the
  driver **from v0.6**) and never goes to the panel; new entries from the panel show up by themselves. Without
  driver v0.6 there is no pencil.
- **Setup menu** (gear at the top right, also under Settings → Integrations → Manage apps → Simple Open Camper →
  App settings; needs driver **from v0.7**): driver version, connection to the panels (MQTT), which panels are
  reachable (with number of tiles and whether control from the GX is allowed) and **Load apps**.
- **Load apps:** the driver fetches the app list [`apps.json`](apps.json) from this repository and shows what is
  available, what is installed and where an update is waiting. Install/update only from access level "Installer"
  and after a confirmation. Safeguards: only apps from this list, only via https, every file checked against its
  SHA-256 checksum from the list, only user-interface apps (no partner packs with SSH key or branding), installed
  with Victron's own installer. The internet is only asked when someone opens the page or taps "Install". Other
  people's apps only go into the list with their author's consent (pull request to `apps.json`, tool:
  `tools/update_apps.py`).
- Texts in German and English.

**Status:** *(beta)* – built and tested only in Victron's test container (Venus OS v3.90-beta21 with GX Apps)
with the simulator, **not yet on a real GX/Cerbo**.

**Build** (Linux or WSL; needs the Qt 6 tools `rcc`, `lupdate`, `lrelease` and `zip`, e.g. Ubuntu packages
`qt6-base-dev-tools qt6-tools-dev-tools qt6-l10n-tools zip`, plus a clone of
[victronenergy/gui-v2](https://github.com/victronenergy/gui-v2) for the plugin compiler):

```sh
GUIV2=/path/to/gui-v2 sh gx-app/build.sh      # produces gx-app/SimpleOpenCamper.gx-app and enters it in apps.json
```

**Install:** easiest with the PackageManager (see above) – or via SSH on the GX:

```sh
/opt/victronenergy/venus-extension-manager/vem gx-app add /tmp/SimpleOpenCamper.gx-app
/opt/victronenergy/venus-extension-manager/vem gx-app enable SimpleOpenCamper
# later versions:
/opt/victronenergy/venus-extension-manager/vem gx-app update SimpleOpenCamper /tmp/SimpleOpenCamper.gx-app
```

"Camper" then appears at the bottom of the navigation bar. The SimpleOpenCamperGX driver (see above) must be
installed, otherwise the page stays empty.

## Node-RED

On GX devices with Node-RED (Venus OS "Large") the values can be used further: tanks, temperatures, batteries and
GPS show up in the normal Victron nodes (tank, temperature, battery, gps), switches in the "switch" node (switching
only works when "Allow control from the GX" is on at the panel). Inputs/sensors cannot be selected there yet – read
them with the "custom" node (D-Bus path e.g. `/GenericInput/i1/Value`) or via MQTT on the GX broker
(`soc/<panel>/st`). *(untested)*

## Technical details

- Service `SimpleOpenCamperGX` (Python 3, runs under `/service`), log in `/var/log/SimpleOpenCamperGX`.
- MQTT topics (panel → GX):
  - `soc/<panel>/cat` – catalogue (retained): which devices, names, kind, capacity; kind `k` = `tank`, `temp`,
    `bat`, `sw` (switch, optional `"lock": true`) or `in` (input: `t` 0 state with `labels`, 1 value, 2 value
    with bar `min`/`max`, 3 temperature; plus `g` group, optional `unit`, `dec`, `pl`). At most 32 entries per panel.
    On top `"ctl"` (control allowed), `"vrm"` (also show in VRM) and `"r"` (catalogue revision). Stepped
    switches (`t` 4) with more than 7 steps are shown as a slider on the GX.
  - `soc/<panel>/st` – values (changes only, everything at regular intervals); switches
    `{"s":0|1,"d":value,"m":actual}` (`{}` = device not reachable, card locked), inputs `{"v":value,"st":status}`
    (status 0 OK, 1 fault, 2 battery low),
    GPS `{"lat","lon","alt","kmh","crs","sat","fix"}` (`k` `gps`, one per panel; no fix without the panel)
  - `soc/<panel>/hb` – heartbeat every 30 s
- MQTT topic (GX → panel): `soc/<panel>/set` – command `{"id":…,"s":0|1,"r":…}` (on/off) or
  `{"id":…,"d":value,"r":…}` (dimming, setpoint, selection), never retained; sliders at most every 0.3 s.
  `r` is the revision of the catalogue the card belongs to – the panel rejects commands for an outdated
  catalogue (a number may meanwhile belong to another device). Panel firmware without `r`: cards stay locked.
- D-Bus services `com.victronenergy.tank|temperature|battery.soc_<panel>_<id>` and one
  `com.victronenergy.switch.soc_<panel>` holding all switch cards and inputs, product name
  "Simple Open Camper". The panel never reads services with this name back (no data loop).
- Uses `velib_python` (MIT) and `paho-mqtt`, both part of Venus OS.

## ❤ Support & donations

This project is built in my spare time. If it helps you, I'm happy about a coffee:

**[☕ PayPal – support CycleMat](https://paypal.me/cyclemat)**

**Hardware helps just as much:** I can only add and test new devices when I have them here:
**[🎁 My wish list on Amazon](https://www.amazon.de/hz/wishlist/ls/V9DTDQH5OGB7)**

## License

PolyForm Noncommercial 1.0.0 – same as Simple Open Camper (see [LICENSE](LICENSE)).
