# Simple Open Camper GX

[Deutsch](README.md) · **English**

Shows the values of a [Simple Open Camper](https://github.com/cyclemat/simple-open-camper) panel on a Victron GX
device (Cerbo GX, Ekrano, Venus GX, Raspberry Pi with Venus OS) – as devices of their own in the device list, on
the GX display, in the Remote Console and in VRM.

> **Beta** – tested with a simulator on a Cerbo GX (Venus OS v3.72), not yet with a real panel.

## What is shown

| On the panel | On the GX |
|---|---|
| Tanks and levels (fresh water, waste water, diesel …) | Tank with level and remaining volume |
| Gas bottles (Mopeka, Rotarex …) | Tank "LPG" |
| Temperature and humidity sensors | Temperature sensor (room, fridge, outdoor …) |
| Batteries (Bluetooth BMS etc.) | Battery with state of charge, voltage, current, cells |

**Display only:** the driver sets no charge limits, no DVCC and switches nothing. A panel battery never becomes
the BMS and does not take over your battery monitor as long as that one is selected explicitly under
*Settings → System setup → Battery monitor* (not "Automatic").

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
automatically.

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

In the panel's web editor: **Settings → Victron Cerbo → Send to the GX**, switch it on and pick the tanks,
sensors and batteries that should appear. The panel uses its existing connection to the GX MQTT broker
(port 1883). MQTT must be enabled on the GX: *Settings → Services → MQTT (plaintext)*.

If the panel goes offline, the GX shows the devices as "not connected" after 90 seconds. Switching sending off on
the panel removes them.

## Technical details

- Service `SimpleOpenCamperGX` (Python 3, runs under `/service`), log in `/var/log/SimpleOpenCamperGX`.
- MQTT topics (panel → GX):
  - `soc/<panel>/cat` – catalogue (retained): which devices, names, kind, capacity
  - `soc/<panel>/st` – values (changes only, everything at regular intervals)
  - `soc/<panel>/hb` – heartbeat every 30 s
- D-Bus services `com.victronenergy.tank|temperature|battery.soc_<panel>_<id>`, product name
  "Simple Open Camper". The panel never reads services with this name back (no data loop).
- Uses `velib_python` (MIT) and `paho-mqtt`, both part of Venus OS.

### Test without a panel

`tools/sim_panel.py` (Python 3 on a PC, no extra packages) plays a panel with three tanks, two sensors and one
battery:

```sh
python tools/sim_panel.py <GX IP> 5       # send values for 5 minutes
python tools/sim_panel.py <GX IP> --weg   # remove the test devices again
```

## License

PolyForm Noncommercial 1.0.0 – same as Simple Open Camper (see [LICENSE](LICENSE)).
