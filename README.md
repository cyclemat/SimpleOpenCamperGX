# Simple Open Camper GX

**Deutsch** · [English](README_EN.md)

Zeigt die Werte eines [Simple Open Camper](https://github.com/cyclemat/simple-open-camper)-Panels auf einem
Victron GX-Gerät (Cerbo GX, Ekrano, Venus GX, Raspberry Pi mit Venus OS) an – als eigene Geräte in der
Gerätliste, auf dem GX-Display, in der Remote Console und in VRM.

> **Beta** – mit einem Simulator am Cerbo GX (Venus OS v3.72) getestet, noch nicht mit einem echten Panel.

## Was angezeigt wird

| Am Panel | Am GX |
|---|---|
| Tanks und Füllstände (Frischwasser, Abwasser, Diesel …) | Tank mit Füllstand und Restmenge |
| Gasflaschen (Mopeka, Rotarex …) | Tank „LPG“ |
| Temperatur- und Feuchtefühler | Temperaturfühler (Innenraum, Kühlschrank, außen …) |
| Akkus (Bluetooth-BMS usw.) | Akku mit Ladestand, Spannung, Strom, Zellen |
| Lichter, Zigbee- und andere Schalter | Schalterkarten (an/aus, dimmbar) auf der Schalter-Seite |
| Heizung (z. B. Truma Combi) | Kartengruppe: Solltemperatur mit Ist-Wert, Heizstufe, Warmwasser, Energie, Lüfter |

Die Schalterkarten brauchen **Venus OS v3.70 oder neuer** (Schalter-Seite der neuen Oberfläche).

**Akkus nur Anzeige:** Der Treiber setzt keine Ladegrenzen und kein DVCC. Ein Panel-Akku wird nie zum BMS und
nie zum Batteriemonitor des GX: Akkus legt der Treiber **nur an, wenn unter
*Einstellungen → Systemeinstellungen → Batteriemonitor* ein Gerät fest gewählt ist** (oder „Kein Batteriemonitor“).
Steht dort „Automatisch“ (Werkseinstellung), erscheinen keine Panel-Akkus – sonst könnte der GX den Ladestand des
Panels für ESS, Generator-Start/Stopp usw. verwenden. Tanks und Temperaturen kommen trotzdem an.

**Bedienen vom GX:** Schalter und Heizung lassen sich am GX nur bedienen, wenn am Panel
„Bedienung vom GX erlauben“ eingeschaltet ist (ab Werk aus) – sonst sind die Karten gesperrt und zeigen nur den
Zustand. Das Panel führt jeden Befehl selbst aus, die Schutzfunktionen der Geräte bleiben aktiv. Die Karten
erscheinen ab Werk nur am GX-Display und in der Remote Console im eigenen Netz; für VRM gibt es am Panel einen
eigenen Schalter.

## Installation mit dem PackageManager (empfohlen)

Voraussetzung: [SetupHelper](https://github.com/kwindrem/SetupHelper) von kwindrem ist installiert
(bringt den PackageManager mit – den nutzen z. B. auch GuiMods und TailscaleGX).

1. Am GX: **Einstellungen → PackageManager → Inactive packages → new**
2. Eintragen:
   - Package name: `SimpleOpenCamperGX`
   - GitHub user: `cyclemat`
   - GitHub branch or tag: `main`
3. **Proceed** – dann unter **Active packages** das Paket wählen und **Install** drücken.

Der Dienst startet sofort und nach jedem Neustart von selbst. Nach einem Venus-OS-Update installiert der
PackageManager ihn automatisch wieder.

## Installation per SSH (ohne PackageManager-Menü)

SetupHelper muss trotzdem installiert sein.

```sh
cd /data
wget -O sogx.tgz https://github.com/cyclemat/SimpleOpenCamperGX/archive/refs/heads/main.tar.gz
tar -xzf sogx.tgz && rm sogx.tgz
rm -rf SimpleOpenCamperGX && mv SimpleOpenCamperGX-main SimpleOpenCamperGX
/data/SimpleOpenCamperGX/setup install
```

Entfernen: `/data/SimpleOpenCamperGX/setup uninstall` (oder im PackageManager **Uninstall**).

## Panel einrichten

Im Web-Editor des Panels: Reiter **Victron** → Karte **An Victron GX senden** → „Werte an den GX senden (Beta)“
einschalten und auswählen, welche Tanks, Fühler und Akkus erscheinen sollen (Panel-Firmware ab 0.2.56).
Schalter und Heizung kommen mit einer späteren Panel-Version. Das Panel nutzt dafür seine vorhandene Verbindung zum MQTT-Broker des
GX (Port 1883). Am GX muss MQTT eingeschaltet sein:
*Einstellungen → Dienste → MQTT (unverschlüsselt)*.

Fällt das Panel aus, zeigt der GX die Geräte nach 90 Sekunden als „nicht verbunden“. Schaltet man das Senden am
Panel aus, verschwinden sie.

## Technik

- Dienst `SimpleOpenCamperGX` (Python 3, läuft unter `/service`), Protokoll in `/var/log/SimpleOpenCamperGX`.
- MQTT-Topics (Panel → GX):
  - `soc/<panel>/cat` – Katalog (retained): welche Geräte, Namen, Art, Fassungsvermögen
  - `soc/<panel>/st` – Werte (nur Geänderte, regelmäßig alle)
  - `soc/<panel>/hb` – Lebenszeichen alle 30 s
- MQTT-Topic (GX → Panel): `soc/<panel>/set` – Befehl `{"id":…,"s":0|1}` (an/aus) oder `{"id":…,"d":Wert}`
  (Dimmen, Sollwert, Auswahl), nie retained; Schieberegler höchstens alle 0,3 s
- D-Bus-Dienste `com.victronenergy.tank|temperature|battery.soc_<panel>_<id>` und ein
  `com.victronenergy.switch.soc_<panel>` mit allen Schalterkarten, Produktname
  „Simple Open Camper“. Das Panel liest Dienste mit diesem Namen nicht zurück (kein Daten-Kreislauf).
- Nutzt `velib_python` (MIT) und `paho-mqtt`, beide gehören zu Venus OS.

### Test ohne Panel

`tools/sim_panel.py` (Python 3 auf dem PC, keine Zusatzpakete) spielt ein Panel mit drei Tanks, zwei Fühlern und
einem Akku, dazu zwei Lichter, eine Wasserpumpe und eine Truma-Heizung. Befehle vom GX führt er aus
(`--nur-anzeigen` sperrt das Bedienen, `--vrm` zeigt die Karten auch in VRM):

```sh
python tools/sim_panel.py <IP des GX> 5      # 5 Minuten Werte senden
python tools/sim_panel.py <IP des GX> --weg  # Test-Geräte wieder entfernen
```

## Lizenz

PolyForm Noncommercial 1.0.0 – wie Simple Open Camper (siehe [LICENSE](LICENSE)).
