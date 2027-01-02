<p align="center">
  <img src="docs/banner.jpg" alt="Simple Open Camper GX" width="100%">
</p>

# Simple Open Camper GX

**Deutsch** · [English](README_EN.md)

Zeigt die Werte eines [Simple Open Camper](https://github.com/cyclemat/simple-open-camper)-Panels auf einem
Victron GX-Gerät (Cerbo GX, Ekrano, Venus GX, Raspberry Pi mit Venus OS) an – als eigene Geräte in der
Gerätliste, auf dem GX-Display, in der Remote Console und in VRM.

> **⚠️ Beta – noch nicht alles getestet.** Bisher nur mit einem Simulator (PC statt Panel) an einem Cerbo GX
> geprüft (Venus OS v3.72 und v3.90-beta21), **noch nicht mit einem echten Panel**. Geprüft ist, dass die Geräte am
> D-Bus richtig angelegt werden und Befehle ankommen; wie Eingänge/Melder und GPS (v0.4) auf dem GX-Bildschirm
> und in VRM aussehen, ist noch offen. v0.5 (Katalog-Revision, Sperre bei nicht erreichbaren Geräten) ist nur offline
> getestet, noch nicht am GX. v0.6 (Ablage für den Editor der GX-App) und v0.7 (Menü „Einrichtung“, Apps laden) nur im Victron-Testcontainer. Nutzung auf eigene Gefahr – bitte Fehler als Issue melden.

## Was angezeigt wird

| Am Panel | Am GX |
|---|---|
| Tanks und Füllstände (Frischwasser, Abwasser, Diesel …) | Tank mit Füllstand und Restmenge |
| Gasflaschen (Mopeka, Rotarex …) | Tank „LPG“ |
| Temperatur- und Feuchtefühler | Temperaturfühler (Innenraum, Kühlschrank, außen …) |
| Akkus (Bluetooth-BMS usw.) | Akku mit Ladestand, Spannung, Strom, Zellen |
| Lichter, Zigbee- und andere Schalter | Schalterkarten (an/aus, dimmbar) auf der Schalter-Seite |
| Heizung (z. B. Truma Combi) | Kartengruppe: Solltemperatur mit Ist-Wert, Heizstufe, Warmwasser, Energie, Lüfter |
| Tür-/Fensterkontakte, Wasser-, Bewegungsmelder (z. B. Zigbee) | Eingänge auf der Schalter-Seite (nur Anzeige) |
| GPS des Panels (GPS-Modul, Meshtastic, Handy) | GPS-Gerät: Position, Geschwindigkeit, Kurs – auch in VRM (Karte, Geofence) |

> **Wichtig: Schalter, Heizung und Melder gehen zurzeit nur mit der Venus-OS-Beta v3.90-beta21**
> (oder neuer; Update-Kanal „Beta“ am GX). Die nötigen Karten auf der Schalter-Seite gibt es in der normalen Venus-OS-Version
> noch nicht bzw. nicht vollständig. Tanks, Temperaturen und Akkus gehen auch mit der normalen Version
> (getestet mit v3.72), GPS ebenso (GPS-Geräte kennt Venus OS schon lange; getestet nur mit der Beta). Ältere Versionen zeigen Schalter und Melder einfach nicht an – der Rest funktioniert
> trotzdem.

**Akkus nur Anzeige:** Der Treiber setzt keine Ladegrenzen und kein DVCC. Ein Panel-Akku wird nie zum BMS und
nie zum Batteriemonitor des GX: Akkus legt der Treiber **nur an, wenn unter
*Einstellungen → Systemeinstellungen → Batteriemonitor* ein Gerät fest gewählt ist** (oder „Kein Batteriemonitor“).
Steht dort „Automatisch“ (Werkseinstellung), erscheinen keine Panel-Akkus – sonst könnte der GX den Ladestand des
Panels für ESS, Generator-Start/Stopp usw. verwenden. Tanks und Temperaturen kommen trotzdem an.

**Bedienen vom GX:** Schalter und Heizung lassen sich am GX nur bedienen, wenn am Panel
„Bedienung vom GX erlauben“ eingeschaltet ist (ab Werk aus) – sonst sind die Karten gesperrt und zeigen nur den
Zustand. Das Panel führt jeden Befehl selbst aus, die Schutzfunktionen der Geräte bleiben aktiv. Die Karten
erscheinen ab Werk nur am GX-Display und in der Remote Console im eigenen Netz; für VRM gibt es am Panel einen
eigenen Schalter. Schalter, die am Panel eine Rückfrage oder einen Code brauchen (z. B. Alarmanlage), meldet das
Panel als gesperrt (`"lock": true`): Der GX zeigt sie nur an und lehnt jeden Befehl ab, weil er keine Rückfrage
stellen kann. Ist ein Gerät am Panel gerade nicht erreichbar (z. B. Zigbee-Lampe offline), ist seine Karte
ebenfalls gesperrt, bis das Panel wieder einen Zustand meldet.

**Eingänge und Melder:** Kontakte und Melder erscheinen am GX als Eingänge (GenericInput) – nur Anzeige, der GX
kann daran nichts verstellen. Zustände stehen als Text da (Zu/Offen, OK/Alarm, Ja/Nein …). Meldet das Panel eine
schwache Melder-Batterie, zeigt der GX „Sensor battery low“; ohne gültigen Wert oder wenn das Panel weg ist,
„Fault“. Ohne Gruppe landen Eingänge und Schalter des Panels auf einer gemeinsamen Karte, mit Gruppe je Gruppe
auf einer eigenen.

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
PackageManager ihn automatisch wieder. **Ab Venus OS v3.90 (GX Apps)** installiert das Paket auch die GX-App
„Simple Open Camper“ mit (über Victrons eigenen Installer, eingeschaltet; eine gleiche oder neuere Version bleibt);
beim Entfernen des Pakets wird sie mit entfernt.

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
Schalter, Heizung und Melder kommen mit einer späteren Panel-Version. Das Panel nutzt dafür seine vorhandene Verbindung zum MQTT-Broker des
GX (Port 1883). Am GX muss MQTT eingeschaltet sein:
*Einstellungen → Dienste → MQTT (unverschlüsselt)*.

Fällt das Panel aus, zeigt der GX die Geräte nach 90 Sekunden als „nicht verbunden“. Schaltet man das Senden am
Panel aus, verschwinden sie.

## Ohne Panel testen (Simulator)

Mit dem Simulator `tools/sim_panel.py` kann man den Treiber ausprobieren, **ohne ein Panel zu haben** – oder
prüfen, ob am GX alles richtig erscheint, bevor man das echte Panel verbindet. Der Simulator ist ein kleines
Python-Programm für den PC (Windows, Linux, macOS), das sich wie ein Panel verhält: Es meldet sich am MQTT-Broker
des GX an, schickt einen Katalog und danach laufend Werte, genau wie es das Panel tut.

**Voraussetzungen**

- Python 3 auf dem PC (keine Zusatzpakete nötig).
- Der PC erreicht den GX im Netz (gleiches WLAN/LAN oder per VPN wie Tailscale).
- Am GX ist der MQTT-Zugang an: *Einstellungen → Dienste/Integrationen → MQTT-Zugriff (Klartext, Port 1883)*.
- Der Treiber SimpleOpenCamperGX ist auf dem GX installiert (siehe oben).

**Starten**

Die Datei `tools/sim_panel.py` aus diesem Repo herunterladen (oder das Repo klonen), dann in einer
Eingabeaufforderung bzw. einem Terminal:

```sh
python tools/sim_panel.py <IP des GX>              # 5 Minuten Werte senden
python tools/sim_panel.py <IP des GX> 15           # 15 Minuten
python tools/sim_panel.py <IP des GX> --ohne-gps   # ohne Test-GPS-Position
python tools/sim_panel.py <IP des GX> --weg        # Test-Geräte wieder entfernen
```

**Was passiert**

Am GX erscheinen dann (Geräteliste, Übersicht und Schalter-Seite):

| Testgerät | Am GX |
|---|---|
| Frischwasser, Abwasser, Gas | Tanks mit langsam wechselndem Füllstand |
| Innen, Kühlschrank | Temperaturfühler (Innen mit Luftfeuchte) |
| Testakku (4 Zellen) | Akku – nur, wenn der Batteriemonitor des GX fest gewählt ist |
| GPS Panel | GPS-Gerät mit einer **Testposition** (fährt im Kreis) |
| Licht Küche, Licht Wohnraum (dimmbar), Wasserpumpe | Schalterkarten (ab Venus OS v3.90-beta21) |
| Truma Combi | Kartengruppe: Raumtemperatur, Heizstufe, Warmwasser, Energie, Lüfter (ab Venus OS v3.90-beta21) |
| Alarmanlage, Alarm ausgelöst | Gruppe „Alarm“: gesperrter Schalter (nur Anzeige) und Melder |
| Pumpe, Innenlicht, Außenlicht, Batterie, Aufbau-/Starterbatterie | Gruppe „E-Block“: Schalter, Auswahl Aufbau/Fahrzeug, Spannungen |
| Tür, Fenster, Wassermelder, Bewegung, Außen, Feuchte | Eingänge (ab Venus OS v3.90-beta21), wechseln von selbst |

Schaltet man am GX eine Karte (z. B. Licht Küche), schreibt der Simulator „Befehl vom GX ausgeführt“ und meldet
den neuen Zustand zurück – so lässt sich der ganze Weg GX → Panel → GX prüfen. Beim gesperrten Schalter
„Alarmanlage“ darf nichts ankommen.

**Optionen**

| Option | Wirkung |
|---|---|
| `<Minuten>` | so lange Werte senden (Standard 5) |
| `--nur-anzeigen` | Bedienung vom GX gesperrt (wie Panel-Einstellung aus) – alle Karten nur Anzeige |
| `--vrm` | Karten auch in VRM/Fernoberflächen zeigen (sonst nur GX-Display und Remote Console im LAN) |
| `--ohne-gps` | kein Test-GPS – sonst kann die Testposition in VRM (Karte, Verlauf) auftauchen |
| `--weg` | Katalog löschen: alle Test-Geräte verschwinden vom GX |

**Hinweise**

- Nach dem Ende bleiben die Test-Geräte am GX stehen und zeigen nach 90 s „nicht verbunden“; mit `--weg` sind
  sie wieder weg.
- Bricht die Verbindung ab (WLAN, VPN), verbindet sich der Simulator selbst neu.
- Der Simulator heißt am GX „Simulator“ (Panel-Kennung `simpanel`) und stört ein echtes Panel nicht.
- Die GPS-Position ist eine **erfundene Testposition** in der Mitte Deutschlands. Wer VRM nutzt, startet besser
  mit `--ohne-gps`.

## GX-App „Camper“ (Beta, ab Venus OS v3.90-beta21 mit GX Apps)

Victron testet zurzeit **GX Apps**: kleine Zusatz-Apps, die eine eigene Seite in die Navigationsleiste des GX
bringen. Im Ordner `gx-app/` liegt dafür die App **Simple Open Camper** mit der Seite **Camper** – eine
Kachel-Ansicht im Stil des Panels statt der Geräteliste:

- Reiter **Tanks & Akku** (Füllstand als farbiger Hintergrund, Liter bzw. Spannung · Leistung), **Klima**
  (Temperaturen, Luftfeuchte) und **ein Reiter je Gruppe** des Panels (z. B. Licht, Truma Combi, E-Block, Alarm,
  Melder).
- Schalter-Kacheln: Tippen schaltet ein/aus; **− / +** für Dimmer, Solltemperatur, Stufen und Schieberegler,
  **‹ ›** für Auswahlen (z. B. Heizstufe Aus/Eco/Hoch). Eingeschaltete Kacheln leuchten bernsteinfarben,
  gesperrte Schalter zeigen „gesperrt“ und lassen sich nicht bedienen, Melder mit Fehler werden markiert.
- Es erscheinen nur Geräte dieses Treibers (Produktname „Simple Open Camper“); die App selbst schaltet nichts
  am GX vorbei – sie schreibt dieselben Werte wie die Schalter-Seite des GX, das Panel prüft jeden Befehl.
- **Bearbeiten am GX** (Stift oben rechts, Zugangsstufe „Installer“): Kacheln mit ‹ › verschieben, antippen für
  eigenen Namen, anderen oder neuen Reiter und Ausblenden; Reiter verschieben, umbenennen und ausblenden;
  „Alles zurücksetzen“ holt die Anordnung vom Panel zurück. Die Anordnung bleibt am GX (Einstellung
  `/Settings/SimpleOpenCamper/Layout`, legt der Treiber **ab v0.6** an) und geht nie ans Panel; neue Einträge
  vom Panel erscheinen von selbst. Ohne Treiber v0.6 fehlt der Stift.
- **Menü „Einrichtung“** (Zahnrad oben rechts, auch unter Einstellungen → Integrationen → Apps verwalten →
  Simple Open Camper → App settings; braucht Treiber **ab v0.7**): Version des Treibers, Verbindung zu den Panels
  (MQTT), welche Panels erreichbar sind (mit Anzahl Kacheln und ob Bedienung vom GX erlaubt ist) und
  **Apps laden**.
- **Apps laden:** Der Treiber holt die App-Liste [`apps.json`](apps.json) aus diesem Repository und zeigt, was es
  gibt, was installiert ist und wo ein Update wartet. Installieren/Aktualisieren nur ab Zugangsstufe „Installer“
  und nach Rückfrage. Abgesichert: nur Apps aus dieser Liste, nur über https, jede Datei gegen ihre
  SHA-256-Prüfsumme aus der Liste geprüft, nur reine Oberflächen-Apps (keine Partner-Packs mit SSH-Schlüssel oder
  Branding), installiert über Victrons eigenen Installer. Das Internet wird nur gefragt, wenn jemand die Seite
  öffnet oder „Installieren“ tippt. Fremde Apps kommen nur mit Zustimmung ihres Autors in die Liste
  (Pull Request an `apps.json`, Werkzeug: `tools/update_apps.py`).
- Texte Deutsch und Englisch.

**Stand:** *(Beta)* – gebaut und getestet nur im Victron-Testcontainer (Venus OS v3.90-beta21 mit GX Apps)
mit dem Simulator, **noch nicht auf einem echten GX/Cerbo**.

**Bauen** (Linux oder WSL; braucht Qt-6-Werkzeuge `rcc`, `lupdate`, `lrelease` und `zip`, z. B. Ubuntu-Pakete
`qt6-base-dev-tools qt6-tools-dev-tools qt6-l10n-tools zip`, sowie einen Klon von
[victronenergy/gui-v2](https://github.com/victronenergy/gui-v2) für den Plugin-Compiler):

```sh
GUIV2=/pfad/zu/gui-v2 sh gx-app/build.sh      # ergibt gx-app/SimpleOpenCamper.gx-app und trägt sie in apps.json ein
```

**Installieren:** am einfachsten mit dem PackageManager (siehe oben) – oder per SSH auf dem GX:

```sh
/opt/victronenergy/venus-extension-manager/vem gx-app add /tmp/SimpleOpenCamper.gx-app
/opt/victronenergy/venus-extension-manager/vem gx-app enable SimpleOpenCamper
# spätere Versionen:
/opt/victronenergy/venus-extension-manager/vem gx-app update SimpleOpenCamper /tmp/SimpleOpenCamper.gx-app
```

Danach erscheint unten in der Navigationsleiste „Camper“. Der Treiber SimpleOpenCamperGX (siehe oben) muss
installiert sein, sonst bleibt die Seite leer.

## Node-RED

Auf GX-Geräten mit Node-RED (Venus OS „Large“) lassen sich die Werte weiterverwenden: Tanks, Temperaturen, Akkus
und GPS erscheinen in den normalen Victron-Bausteinen (tank, temperature, battery, gps), Schalter im Baustein
„switch“ (schalten nur, wenn am Panel „Bedienung vom GX erlauben“ an ist). Für Eingänge/Melder gibt es dort noch
keine Auswahl – lesen über den Baustein „custom“ (D-Bus-Pfad z. B. `/GenericInput/i1/Value`) oder per MQTT am
Broker des GX (`soc/<panel>/st`). *(ungetestet)*

## Technik

- Dienst `SimpleOpenCamperGX` (Python 3, läuft unter `/service`), Protokoll in `/var/log/SimpleOpenCamperGX`.
- MQTT-Topics (Panel → GX):
  - `soc/<panel>/cat` – Katalog (retained): welche Geräte, Namen, Art, Fassungsvermögen; Art `k` = `tank`,
    `temp`, `bat`, `sw` (Schalter, optional `"lock": true`) oder `in` (Eingang: `t` 0 Zustand mit `labels`,
    1 Wert, 2 Wert mit Balken `min`/`max`, 3 Temperatur; dazu `g` Gruppe, optional `unit`, `dec`, `pl`).
    Höchstens 32 Einträge je Panel. Oben `"ctl"` (Bedienung erlaubt), `"vrm"` (auch in VRM zeigen) und `"r"`
    (Revision des Katalogs). Stufenschalter (`t` 4) mit mehr als 7 Stufen zeigt der GX als Schieberegler.
  - `soc/<panel>/st` – Werte (nur Geänderte, regelmäßig alle); Schalter `{"s":0|1,"d":Wert,"m":Istwert}`
    (`{}` = Gerät nicht erreichbar, Karte gesperrt),
    Eingänge `{"v":Wert,"st":Status}` (Status 0 OK, 1 Fehler, 2 Batterie schwach),
    GPS `{"lat","lon","alt","kmh","crs","sat","fix"}` (`k` `gps`, je Panel eins; ohne Panel kein Fix)
  - `soc/<panel>/hb` – Lebenszeichen alle 30 s
- MQTT-Topic (GX → Panel): `soc/<panel>/set` – Befehl `{"id":…,"s":0|1,"r":…}` (an/aus) oder
  `{"id":…,"d":Wert,"r":…}` (Dimmen, Sollwert, Auswahl), nie retained; Schieberegler höchstens alle 0,3 s.
  `r` ist die Revision des Katalogs, zu dem die Karte gehört – das Panel lehnt Befehle zu einem veralteten
  Katalog ab (eine Nummer kann inzwischen zu einem anderen Gerät gehören). Panel-Firmware ohne `r`: Karten
  bleiben gesperrt.
- D-Bus-Dienste `com.victronenergy.tank|temperature|battery.soc_<panel>_<id>` und ein
  `com.victronenergy.switch.soc_<panel>` mit allen Schalterkarten und Eingängen, Produktname
  „Simple Open Camper“. Das Panel liest Dienste mit diesem Namen nicht zurück (kein Daten-Kreislauf).
- Nutzt `velib_python` (MIT) und `paho-mqtt`, beide gehören zu Venus OS.

## ❤ Support & Spenden

Das Projekt entsteht in der Freizeit. Wenn es dir hilft, freue ich mich über einen Kaffee:

**[☕ PayPal – CycleMat unterstützen](https://paypal.me/cyclemat)**

**Hardware hilft genauso:** Neue Geräte kann ich nur einbauen und testen, wenn ich sie hier habe:
**[🎁 Meine Wunschliste bei Amazon](https://www.amazon.de/hz/wishlist/ls/V9DTDQH5OGB7)**

## Lizenz

PolyForm Noncommercial 1.0.0 – wie Simple Open Camper (siehe [LICENSE](LICENSE)).
