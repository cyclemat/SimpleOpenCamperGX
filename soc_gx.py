#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# Simple Open Camper – GX-Treiber (Venus OS)
#
# Liest die Werte, die ein S.O.C.-Panel per MQTT an den GX schickt, und legt sie als
# eigene D-Bus-Dienste an (Tanks, Temperaturen, Akkus, GPS – NUR ANZEIGE), dazu Schalterkarten und
# Eingänge/Melder (GenericInput, nur Anzeige) in einem Dienst com.victronenergy.switch.soc_<panel>.
#
# Topics (Panel -> GX, Broker des GX, Port 1883):
#   soc/<host>/cat   Katalog (retained): {"v":1,"name":"…","ctl":bool,"vrm":bool,"r":Revision,
#                                         "items":[{"id","k","n",…}]}   k = tank|temp|bat|gps|sw|in
#   soc/<host>/st    Werte:  {"<id>":{…}, …}   (nur geänderte Einträge genügen)
#                    sw: {"s":0|1,"d":Wert,"m":Istwert}  ({} = Gerät am Panel nicht erreichbar -> gesperrt)
#                    in: {"v":Wert,"st":Status}
#                    gps: {"lat","lon" Grad,"alt" m,"kmh" km/h,"crs" Grad,"sat","fix":0|1} (je Panel 1)
#   soc/<host>/hb    Lebenszeichen (beliebiger Inhalt), spätestens alle 30 s
# Topic (GX -> Panel, nie retained):
#   soc/<host>/set   {"id":"…","s":0|1,"r":Revision} oder {"id":"…","d":Wert,"r":Revision} – nur bei "ctl":true,
#                    Panel lebendig, Gerät erreichbar und Schalter ohne "lock":true. "r" ist die Revision des
#                    Katalogs, zu dem die Karte gehört: Das Panel lehnt Befehle zu einem veralteten Katalog ab
#                    (eine Nummer kann inzwischen zu einem anderen Gerät gehören).
#
# Sicherheit: Dieser Treiber schreibt NIE Ladegrenzen oder Steuerpfade (/Info/*, /Io/*).
# Ein S.O.C.-Akku wird damit nie BMS für DVCC. Damit er auch nie Batteriemonitor des GX wird,
# legt der Treiber Akkus nur an, solange der Batteriemonitor in den Einstellungen fest auf ein
# anderes Gerät (oder „Kein Batteriemonitor“) steht – bei „Automatisch“ könnte systemcalc sonst
# den Panel-Akku wählen (SoC für ESS, Generator-Start/Stopp usw.). Siehe BatGuard.
#
# Lizenz: PolyForm Noncommercial 1.0.0 (wie Simple Open Camper).
# Nutzt velib_python von Victron (MIT), das auf jedem GX mitgeliefert wird.

import json
import logging
import math
import os
import re
import signal
import sys
import threading
import time

VELIB = '/opt/victronenergy/dbus-systemcalc-py/ext/velib_python'
if os.path.isdir(VELIB):
    sys.path.insert(1, VELIB)

import dbus  # noqa: E402
from dbus.mainloop.glib import DBusGMainLoop  # noqa: E402
from gi.repository import GLib  # noqa: E402
import paho.mqtt.client as mqtt  # noqa: E402
from vedbus import VeDbusService  # noqa: E402
from settingsdevice import SettingsDevice  # noqa: E402

VERSION = '0.6.0'
PRODUCT_NAME = 'Simple Open Camper'   # cerbo.cpp im Panel liest Dienste mit diesem Namen nie zurück
PREFIX = 'soc'
MAX_ITEMS = 32          # je Panel
MAX_PANELS = 4
MAX_CELLS = 32
STALE_S = 90            # so lange ohne Lebenszeichen -> /Connected = 0
NAME_LEN = 40

log = logging.getLogger('soc-gx')

KINDS = {
    'tank': 'tank',
    'temp': 'temperature',
    'bat':  'battery',
    'gps':  'gps',
}
DEFAULT_INSTANCE = {'tank': 20, 'temperature': 20, 'battery': 40, 'switch': 60, 'gps': 60}
# GPS: systemcalc nimmt den GPS-Dienst mit der kleinsten Nummer, der einen Fix hat. Mit 60 gewinnt eine
# eigene GPS-Maus des GX (Nummer 0 …), solange sie einen Fix hat; das Panel springt nur ein, wenn sie keinen hat.
MAX_GPS = 1             # je Panel höchstens ein GPS

# Schalterkarten (com.victronenergy.switch; geprüft mit Venus OS v3.90-beta21): erlaubte Typen
#  1 Schalter, 2 Dimmer, 3 Solltemperatur, 4 Stufenschalter, 6 Auswahlliste, 7 Schieberegler
# Stufenschalter: Stufen 1..max (1-basiert), die Karte zeigt höchstens 7 -> mehr Stufen werden Schieberegler.
SW_TYPES = (1, 2, 3, 4, 6, 7)
SW_STEPS_MAX = 7
MAX_SWITCHES = 32       # Schalter und Eingänge zusammen je Panel
MAX_LABELS = 16
SW_STATUS_ON = 0x09
SW_STATUS_DISABLED = 0x20
MODULE_CONNECTED = 0x100
SET_THROTTLE_MS = 300   # Schieberegler: höchstens alle 0,3 s einen Befehl ans Panel

# Eingänge/Melder (/GenericInput, neue Oberfläche; geprüft mit v3.90-beta21, v3.72 zeigt keine Eingänge): nur Anzeige
#  0 diskret (Text aus labels, z. B. Zu/Offen), 1 Wert ohne Bereich, 2 Wert mit Balken, 3 Temperatur (°C)
IN_TYPES = (0, 1, 2, 3)
IN_TYPE_NAMES = {'diskret': 0, 'discrete': 0, 'wert': 1, 'value': 1, 'bereich': 2, 'ranged': 2,
                 'temp': 3, 'temperatur': 3, 'temperature': 3}
IN_STATUS_OK = 0
IN_STATUS_FAULT = 1     # rote Marke „Fault“ – auch bei fehlendem Wert oder Panel weg
IN_STATUS_BATLOW = 2    # „Sensor battery low“
IN_LABELS_DEFAULT = ['/off', '/on']     # Wörter mit „/“ übersetzt der GX selbst


def clean_id(s):
    s = re.sub(r'[^a-z0-9_]', '_', str(s).lower())[:24]
    return s or 'x'


def num(v, lo=None, hi=None):
    """Zahl prüfen; alles Unbrauchbare wird None (= ungültig im GX)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if v != v or v in (float('inf'), float('-inf')):
        return None
    if lo is not None and v < lo:
        return None
    if hi is not None and v > hi:
        return None
    return v


def text(v, n=NAME_LEN):
    return str(v)[:n] if v is not None else ''


class BatBlocked(Exception):
    """Akku darf (gerade) nicht angelegt werden – siehe BatGuard."""


class BatGuard(object):
    """Wacht darüber, dass ein Panel-Akku nie Batteriemonitor des GX wird.

    /Settings/SystemSetup/BatteryService:
      'default'                        Automatisch -> systemcalc könnte unseren Akku wählen -> KEINE Akkus
      'nobattery'                      kein Batteriemonitor -> Akkus erlaubt (nur Anzeige)
      'com.victronenergy.<x>/<inst>'   fest gewählt -> Akkus erlaubt, außer der Eintrag zeigt auf einen
                                       unserer Akkus (dann diesen nicht anlegen)
    Nicht lesbar (Einstellung fehlt, D-Bus-Fehler) -> sicherheitshalber keine Akkus.
    """
    PATH = '/Settings/SystemSetup/BatteryService'

    def __init__(self):
        self.value = None
        self._bus = None

    def poll(self):
        """Einstellung neu lesen; True, wenn sie sich geändert hat."""
        try:
            if self._bus is None:
                self._bus = dbus.SystemBus()
            o = self._bus.get_object('com.victronenergy.settings', self.PATH, introspect=False)
            v = str(o.GetValue(dbus_interface='com.victronenergy.BusItem'))
        except Exception:
            v = None
        if v != self.value:
            self.value = v
            if self.battery_ok():
                log.info('Batteriemonitor fest gewählt (%s) – Panel-Akkus werden angezeigt', v)
            else:
                log.warning('Batteriemonitor steht auf „%s“ – Panel-Akkus werden NICHT angelegt. '
                            'Bitte am GX den Batteriemonitor fest wählen (nicht „Automatisch“).', v)
            return True
        return False

    def battery_ok(self, inst=None):
        v = self.value
        if not v or v == 'default':
            return False
        if v == 'nobattery':
            return True
        if not v.startswith('com.victronenergy.'):
            return False                    # unbekanntes Format -> lieber nicht
        if inst is not None and v == 'com.victronenergy.battery/%d' % inst:
            return False                    # zeigt auf unseren eigenen Akku
        return True


GUARD = BatGuard()

APP_LAYOUT = '/Settings/SimpleOpenCamper/Layout'


def app_settings():
    """Ablage für die GX-App „Camper“ (Editor-Modus): Reihenfolge, Reiter, Namen und Ausblenden als JSON-Text.

    Eine GX-App kann selbst keine Einstellungen anlegen, nur vorhandene lesen und schreiben – darum legt der Treiber
    sie an (leer = Anordnung wie vom Panel). Der Treiber liest sie nie und schickt sie nie ans Panel.
    """
    try:
        return SettingsDevice(dbus.SystemBus(), {'layout': [APP_LAYOUT, '', 0, 0]}, lambda *a: None)
    except Exception as e:                  # ohne Ablage läuft alles weiter, nur der Editor der App fehlt
        log.warning('Einstellung %s nicht angelegt: %s', APP_LAYOUT, e)
        return None


class Device(object):
    """Ein D-Bus-Dienst für einen Eintrag aus dem Katalog eines Panels."""

    def __init__(self, host, item):
        self.host = host
        self.id = clean_id(item.get('id'))
        self.kind = KINDS[item['k']]
        self.uid = 'soc_%s_%s' % (clean_id(host), self.id)
        self.name = text(item.get('n') or self.id)
        self.cells = 0
        self.buses = [dbus.SystemBus(private=True)]

        # Eindeutige Gerätenummer über localsettings (vergibt freie Nummern selbst)
        self.settings = SettingsDevice(
            self.buses[0],
            {'ci': ['/Settings/Devices/%s/ClassAndVrmInstance' % self.uid,
                    '%s:%d' % (self.kind, DEFAULT_INSTANCE[self.kind]), 0, 0]},
            lambda *a: None)
        inst = int(str(self.settings['ci']).split(':')[1])
        self.inst = inst
        if self.kind == 'battery' and not GUARD.battery_ok(inst):
            close_buses(self.buses)
            raise BatBlocked(inst)

        self.buses.append(dbus.SystemBus(private=True))
        s = VeDbusService('com.victronenergy.%s.%s' % (self.kind, self.uid),
                          bus=self.buses[1], register=False)
        s.add_path('/Mgmt/ProcessName', 'SimpleOpenCamperGX')
        s.add_path('/Mgmt/ProcessVersion', VERSION)
        s.add_path('/Mgmt/Connection', 'MQTT %s' % host)
        s.add_path('/DeviceInstance', inst)
        s.add_path('/ProductId', 0)
        s.add_path('/ProductName', PRODUCT_NAME)
        s.add_path('/FirmwareVersion', VERSION)
        s.add_path('/HardwareVersion', None)
        s.add_path('/Serial', self.uid)
        s.add_path('/CustomName', self.name)
        s.add_path('/Connected', 1)

        if self.kind == 'tank':
            s.add_path('/Level', None)
            s.add_path('/Remaining', None)
            s.add_path('/Capacity', None)
            s.add_path('/FluidType', 0)
            s.add_path('/Status', 0)
        elif self.kind == 'temperature':
            s.add_path('/Temperature', None)
            s.add_path('/TemperatureType', 2)
            s.add_path('/Humidity', None)
            s.add_path('/Pressure', None)
            s.add_path('/Status', 0)
        elif self.kind == 'gps':
            for p in ('/Position/Latitude', '/Position/Longitude', '/Course', '/Speed', '/Altitude',
                      '/NrOfSatellites'):
                s.add_path(p, None)
            s.add_path('/Fix', 0)
        else:  # battery – nur Anzeige
            for p in ('/Soc', '/Dc/0/Voltage', '/Dc/0/Current', '/Dc/0/Power', '/Dc/0/Temperature',
                      '/ConsumedAmphours', '/TimeToGo', '/Capacity', '/InstalledCapacity',
                      '/System/MinCellVoltage', '/System/MaxCellVoltage',
                      '/System/MinVoltageCellId', '/System/MaxVoltageCellId',
                      '/System/NrOfCellsPerBattery', '/Voltages/Sum', '/Voltages/Diff'):
                s.add_path(p, None)
            self.cells = max(0, min(MAX_CELLS, int(num(item.get('cells'), 0, MAX_CELLS) or 0)))
            for c in range(1, self.cells + 1):
                s.add_path('/Voltages/Cell%d' % c, None)
        s.register()
        self.svc = s
        self.apply_cat(item)
        log.info('angelegt: %s (%s, Nummer %d)', s.get_name(), self.name, inst)

    def apply_cat(self, item):
        s = self.svc
        self.name = text(item.get('n') or self.id)
        s['/CustomName'] = self.name
        if self.kind == 'tank':
            s['/FluidType'] = int(num(item.get('fluid'), 0, 11) or 0)
            cap = num(item.get('cap'), 0, 100000)          # Liter (Gas: kg)
            s['/Capacity'] = round(cap / 1000.0, 4) if cap else None
        elif self.kind == 'temperature':
            tt = num(item.get('tt'), 0, 6)                 # 0 = Akku ist gültig (nicht "or 2")
            s['/TemperatureType'] = int(tt) if tt is not None else 2
        elif self.kind == 'gps':
            pass
        else:
            cap = num(item.get('cap'), 0, 100000)          # Ah
            s['/InstalledCapacity'] = cap

    def apply_st(self, v):
        s = self.svc
        if not isinstance(v, dict):
            return
        if self.kind == 'tank':
            lvl = num(v.get('l'), 0, 100)
            s['/Level'] = round(lvl, 1) if lvl is not None else None
            cap = s['/Capacity']
            s['/Remaining'] = round(cap * lvl / 100.0, 4) if (cap and lvl is not None) else None
            s['/Status'] = 0 if lvl is not None else 1
        elif self.kind == 'temperature':
            t = num(v.get('t'), -60, 150)
            s['/Temperature'] = round(t, 1) if t is not None else None
            h = num(v.get('h'), 0, 100)
            s['/Humidity'] = round(h, 1) if h is not None else None
            p = num(v.get('p'), 300, 1200)
            s['/Pressure'] = round(p, 1) if p is not None else None
            s['/Status'] = 0 if t is not None else 1
        elif self.kind == 'gps':
            # {"lat","lon" Grad, "alt" m, "kmh" km/h, "crs" Grad, "sat", "fix" 0/1}
            lat = num(v.get('lat'), -90, 90)
            lon = num(v.get('lon'), -180, 180)
            fix = bool(v.get('fix', 1)) and lat is not None and lon is not None
            kmh = num(v.get('kmh'), 0, 2000)
            crs = num(v.get('crs'), 0, 360)
            s['/Position/Latitude'] = round(lat, 6) if fix else None
            s['/Position/Longitude'] = round(lon, 6) if fix else None
            s['/Speed'] = round(kmh / 3.6, 2) if (fix and kmh is not None) else None   # Venus: m/s
            s['/Course'] = round(crs, 1) if (fix and crs is not None) else None
            alt = num(v.get('alt'), -1000, 20000)
            s['/Altitude'] = round(alt, 1) if (fix and alt is not None) else None
            sat = num(v.get('sat'), 0, 99)
            s['/NrOfSatellites'] = int(sat) if sat is not None else None
            s['/Fix'] = 1 if fix else 0
        else:
            s['/Soc'] = num(v.get('soc'), 0, 100)
            volt = num(v.get('v'), 0, 1000)
            cur = num(v.get('i'), -10000, 10000)
            s['/Dc/0/Voltage'] = volt
            s['/Dc/0/Current'] = cur
            pw = num(v.get('p'), -1000000, 1000000)
            if pw is None and volt is not None and cur is not None:
                pw = round(volt * cur)
            s['/Dc/0/Power'] = pw
            s['/Dc/0/Temperature'] = num(v.get('t'), -60, 150)
            s['/ConsumedAmphours'] = num(v.get('ah'), -100000, 100000)
            s['/TimeToGo'] = num(v.get('ttg'), 0, 10000000)
            s['/Capacity'] = num(v.get('rem'), 0, 100000)
            cells = v.get('c')
            if isinstance(cells, list) and self.cells:
                vals = [num(c, 0, 10) for c in cells[:self.cells]]
                vals += [None] * (self.cells - len(vals))
                for n, c in enumerate(vals, 1):
                    s['/Voltages/Cell%d' % n] = c
                good = [(c, n) for n, c in enumerate(vals, 1) if c is not None]
                if good:
                    lo, hi = min(good), max(good)
                    s['/System/MinCellVoltage'] = lo[0]
                    s['/System/MaxCellVoltage'] = hi[0]
                    s['/System/MinVoltageCellId'] = 'C%d' % lo[1]
                    s['/System/MaxVoltageCellId'] = 'C%d' % hi[1]
                    s['/System/NrOfCellsPerBattery'] = self.cells
                    s['/Voltages/Sum'] = round(sum(c for c, _ in good), 3)
                    s['/Voltages/Diff'] = round(hi[0] - lo[0], 3)

    def set_connected(self, on):
        if not on and self.kind == 'gps':
            self.svc['/Fix'] = 0        # alte Position nie als gültig stehen lassen (VRM, Geofence)
        if self.svc['/Connected'] != (1 if on else 0):
            self.svc['/Connected'] = 1 if on else 0
            log.info('%s: %s', self.svc.get_name(), 'wieder da' if on else 'kein Lebenszeichen')

    def close(self):
        log.info('entfernt: %s', self.svc.get_name())
        self.svc.__del__()
        self.svc = None
        close_buses(self.buses)


def close_buses(buses):
    """Private D-Bus-Verbindungen eines Dienstes schließen (sonst sammeln sich Verbindungen und Handler an)."""
    for b in buses:
        try:
            b.close()
        except Exception:
            pass
    del buses[:]


def small_int(v):
    """Ganzzahl aus JSON (auch 2.0); bool und alles andere -> None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, float):    # json nimmt auch Infinity/NaN/1e999 an – int() würde dann abbrechen
        return int(v) if math.isfinite(v) and v == int(v) else None
    return v if isinstance(v, int) else None


def sw_spec(it):
    """Katalogeintrag k=sw prüfen und vereinheitlichen (None = unbrauchbar)."""
    t = small_int(it.get('t', 1))
    if t not in SW_TYPES:
        return None
    if t == 4:
        steps = int(num(it.get('max'), 2, 20) or 3)
        if steps > SW_STEPS_MAX:            # Karte zeigt nur 7 Stufen -> Schieberegler 1..max
            it = dict(it, t=7, min=1, max=steps, step=1, dec=0, unit='')
            t = 7
    sp = {'id': clean_id(it.get('id')), 't': t, 'n': text(it.get('n') or it.get('id')),
          'g': text(it.get('g') or '', 32),
          'lock': it.get('lock') is True}   # nur Anzeige (Panel-Schalter mit Rückfrage/Code)
    if t in (3, 7):
        sp['min'] = num(it.get('min'), -10000, 10000)
        sp['max'] = num(it.get('max'), -10000, 10000)
        sp['step'] = num(it.get('step'), 0.001, 10000)
        sp['dec'] = num(it.get('dec'), 0, 3)
    if t == 7:
        sp['unit'] = text(it.get('unit') or '', 16)
    if t == 4:
        sp['max'] = int(num(it.get('max'), 2, 20) or 3)
    if t == 6:
        labels = it.get('labels')
        if not isinstance(labels, list) or not labels:
            return None
        sp['labels'] = [text(x, 24) for x in labels[:MAX_LABELS]]
    return sp


def in_spec(it):
    """Katalogeintrag k=in (Eingang/Melder, nur Anzeige) prüfen und vereinheitlichen (None = unbrauchbar).

    Felder: id, n, t (0..3 oder "diskret"/"wert"/"bereich"/"temp"), g Gruppe, labels[] (nur diskret),
    pl Beschriftung links (optional), unit/dec (Werte), min/max (Balken bei 2 und 3).
    """
    t = it.get('t', 0)
    if isinstance(t, str):
        t = IN_TYPE_NAMES.get(t.strip().lower())
    t = small_int(t)
    if t not in IN_TYPES:
        return None
    sp = {'id': clean_id(it.get('id')), 't': t, 'n': text(it.get('n') or it.get('id')),
          'g': text(it.get('g') or '', 32), 'pl': text(it.get('pl') or '', 24)}
    if t == 0:
        labels = it.get('labels')
        if isinstance(labels, list) and labels:
            sp['labels'] = [text(x, 24) for x in labels[:MAX_LABELS]]
        else:
            sp['labels'] = list(IN_LABELS_DEFAULT)
        return sp
    sp['unit'] = '/Temperature' if t == 3 else text(it.get('unit') or '', 16)   # GX rechnet °C/°F um
    dec = num(it.get('dec'), 0, 3)
    sp['dec'] = int(dec) if dec is not None else (1 if t == 3 else None)
    if t in (2, 3):
        lo = num(it.get('min'), -10000, 10000)
        hi = num(it.get('max'), -10000, 10000)
        if lo is not None and hi is not None and lo >= hi:
            lo = hi = None                  # Unsinn -> Standard des GX (0..100)
        sp['min'], sp['max'] = lo, hi
    return sp


def in_value(sp, v):
    """Wert eines Eingangs prüfen (None = ungültig)."""
    if isinstance(v, bool):
        v = int(v)
    if sp['t'] == 0:
        v = small_int(v)
        return v if v is not None and 0 <= v <= 255 else None
    if sp['t'] == 3:
        return num(v, -60, 150)
    return num(v, -1000000, 1000000)


class SwitchService(object):
    """Alle Schalterkarten und Eingänge eines Panels in einem Dienst com.victronenergy.switch.soc_<panel>.

    Schalter (/SwitchableOutput/<id>): Befehle vom GX gehen nur ans Panel, wenn das Panel im Katalog
    "ctl": true meldet (Schalter „Bedienung vom GX erlauben“ am Panel, ab Werk aus), der Schalter
    nicht "lock": true hat und das Gerät am Panel erreichbar ist (letzter Wert nicht {}). Sonst sind
    die Karten gesperrt (Status-Bit 0x20, Schreiben abgelehnt) und zeigen nur den Zustand.
    velib übernimmt einen angenommenen Schreibwert sofort; nach jeder Nachricht vom Panel wird deshalb
    der zuletzt vom Panel bestätigte Zustand zurückgeschrieben (ein abgelehnter Befehl bleibt nicht stehen).
    Eingänge (/GenericInput/<id>): immer nur Anzeige, nichts davon ist vom GX schreibbar. Der GX zeigt
    sie mit den Schaltern zusammen (ohne Gruppe auf derselben Karte, sonst je Gruppe eine Karte).
    """

    def __init__(self, host, title, specs, ins, send):
        self.host = host
        self.specs = {sp['id']: sp for sp in specs}
        self.ins = {sp['id']: sp for sp in ins}
        self.send = send            # send(dict) -> soc/<host>/set (ohne "r", das ergänzt das Panel-Objekt)
        self.ctl = False
        self.alive = True
        self.rev = None             # Katalog-Revision "r" (für jeden Befehl)
        self.pending = {}           # id -> (wert, revision) für gedrosselte Schieberegler
        self.timer = None
        self.state = {}             # id -> letzter vom Panel bestätigter Ein/Aus-Zustand
        self.dim = {}               # id -> letzter vom Panel bestätigter Wert (Dimming)
        self.off = set(self.specs)  # ids ohne bestätigten Zustand ({} vom Panel oder noch nichts) -> gesperrt
        self.in_val = {}            # id -> letzter gültiger Eingangswert (None = keiner)
        self.in_st = {}             # id -> letzter Status vom Panel (0 ok, 1 Fehler, 2 Batterie schwach)
        self.uid = 'soc_%s' % clean_id(host)
        self.buses = [dbus.SystemBus(private=True), dbus.SystemBus(private=True)]
        self.settings = SettingsDevice(
            self.buses[0],
            {'ci': ['/Settings/Devices/%s_sw/ClassAndVrmInstance' % self.uid,
                    'switch:%d' % DEFAULT_INSTANCE['switch'], 0, 0]},
            lambda *a: None)
        inst = int(str(self.settings['ci']).split(':')[1])
        s = VeDbusService('com.victronenergy.switch.%s' % self.uid,
                          bus=self.buses[1], register=False)
        s.add_path('/Mgmt/ProcessName', 'SimpleOpenCamperGX')
        s.add_path('/Mgmt/ProcessVersion', VERSION)
        s.add_path('/Mgmt/Connection', 'MQTT %s' % host)
        s.add_path('/DeviceInstance', inst)
        s.add_path('/ProductId', 0)
        s.add_path('/ProductName', PRODUCT_NAME)
        s.add_path('/FirmwareVersion', VERSION)
        s.add_path('/HardwareVersion', None)
        s.add_path('/Serial', self.uid + '_sw')
        s.add_path('/CustomName', text(title))
        s.add_path('/Connected', 1)
        s.add_path('/State', MODULE_CONNECTED)
        for sp in specs:
            b = '/SwitchableOutput/%s/' % sp['id']
            t = sp['t']
            s.add_path(b + 'Name', sp['n'])
            s.add_path(b + 'Status', 0)
            # Name auch als CustomName: sonst zeigt der GX bei gesetzter Gruppe „<Panel> | <Name>“ (nicht schreibbar)
            s.add_path(b + 'Settings/CustomName', sp['n'])
            s.add_path(b + 'Settings/Group', sp['g'])
            s.add_path(b + 'Settings/ShowUIControl', 1)
            s.add_path(b + 'Settings/Type', t)
            s.add_path(b + 'Settings/ValidTypes', 1 << t)
            if t in (1, 2, 3, 4):
                s.add_path(b + 'State', None, writeable=True, onchangecallback=self.on_write)
            if t == 1:
                s.add_path(b + 'Settings/Function', 2)          # 2 = manuell
                s.add_path(b + 'Settings/ValidFunctions', 1 << 2)
            if t in (2, 3, 4, 6, 7):
                s.add_path(b + 'Dimming', None, writeable=True, onchangecallback=self.on_write)
            if t == 3:
                s.add_path(b + 'Measurement', None)
            if t in (3, 7):
                for key, path in (('min', 'DimmingMin'), ('max', 'DimmingMax'),
                                  ('step', 'StepSize'), ('dec', 'Decimals')):
                    if sp.get(key) is not None:
                        s.add_path(b + 'Settings/' + path, sp[key])
            if t == 7 and sp.get('unit'):
                s.add_path(b + 'Settings/Unit', sp['unit'])
            if t == 4:
                s.add_path(b + 'Settings/DimmingMax', sp['max'])
            if t == 6:
                s.add_path(b + 'Settings/Labels', sp['labels'])
        for sp in ins:
            # Eingänge: alle Pfade nur lesbar (Name/Gruppe kommen vom Panel; nichts geht ans Panel zurück)
            b = '/GenericInput/%s/' % sp['id']
            t = sp['t']
            s.add_path(b + 'Name', sp['n'])                 # Pflicht – leer = keine Karte
            s.add_path(b + 'Value', None)
            s.add_path(b + 'Status', IN_STATUS_FAULT)       # bis der erste gültige Wert kommt
            s.add_path(b + 'Settings/CustomName', sp['n'])  # wie oben: kein „<Panel> | “ vor dem Namen
            s.add_path(b + 'Settings/Group', sp['g'])
            s.add_path(b + 'Settings/ShowUIInput', 2)
            s.add_path(b + 'Settings/Type', t)
            s.add_path(b + 'Settings/ValidTypes', 1 << t)   # nur dieser Typ -> keine Typwahl am GX
            if sp['pl']:
                s.add_path(b + 'Settings/PrimaryLabel', sp['pl'])
            if t == 0:
                s.add_path(b + 'Settings/Labels', sp['labels'])     # Liste -> D-Bus-Array
            else:
                if sp['unit']:
                    s.add_path(b + 'Settings/Unit', sp['unit'])
                if sp['dec'] is not None:
                    s.add_path(b + 'Settings/Decimals', sp['dec'])
                if t in (2, 3) and sp['min'] is not None:
                    s.add_path(b + 'Settings/RangeMin', sp['min'])
                    s.add_path(b + 'Settings/RangeMax', sp['max'])
        s.register()
        self.svc = s
        log.info('angelegt: %s (%d Schalter, %d Eingänge, Nummer %d)', s.get_name(), len(specs), len(ins), inst)

    def set_access(self, ctl, vrm, rev, specs):
        """ctl: Bedienung erlaubt; vrm: auch in VRM/Fernoberflächen zeigen; rev: Katalog-Revision;
        specs: aktuelle Schalter (Sperren "lock" ändern sich ohne Neuaufbau des Dienstes)."""
        self.ctl = bool(ctl)
        self.rev = rev              # gedrosselte Werte zum alten Katalog verwirft _flush (und setzt sie zurück)
        for sp in specs:
            if sp['id'] in self.specs:
                self.specs[sp['id']]['lock'] = sp['lock']
        show = 1 if vrm else 2      # 1 = alle Oberflächen, 2 = nur lokal (Display, Remote Console im LAN)
        for i in self.specs:
            self.svc['/SwitchableOutput/%s/Settings/ShowUIControl' % i] = show
            self._status(i)
        for i in self.ins:
            self.svc['/GenericInput/%s/Settings/ShowUIInput' % i] = show

    def _usable(self, i):
        """Darf ein Befehl für diesen Schalter ans Panel? (Grund als Text oder '')"""
        if not (self.ctl and self.alive):
            return 'Bedienung am Panel nicht erlaubt oder Panel weg'
        if self.rev is None:
            return 'Panel-Firmware ohne Katalog-Revision'
        sp = self.specs.get(i)
        if sp is None:
            return 'unbekannt'
        if sp['lock']:
            return 'Schalter am Panel gesperrt – nur Anzeige'
        if i in self.off:
            return 'Gerät am Panel nicht erreichbar'
        return ''

    def _status(self, i):
        t = self.specs[i]['t']
        on = self.state.get(i) if t in (1, 2, 3, 4) else (i in self.dim)
        st = SW_STATUS_ON if on else 0
        if self._usable(i):
            st |= SW_STATUS_DISABLED
        self.svc['/SwitchableOutput/%s/Status' % i] = st

    def _in_status(self, i):
        if not self.alive or self.in_val.get(i) is None:
            st = IN_STATUS_FAULT            # Panel weg oder kein gültiger Wert: nichts Falsches als „ok“ zeigen
        else:
            st = self.in_st.get(i, IN_STATUS_OK)
        self.svc['/GenericInput/%s/Status' % i] = st

    def set_alive(self, on):
        if self.alive != on:
            self.alive = on
            self.svc['/Connected'] = 1 if on else 0
            for i in self.specs:
                self._status(i)
            for i in self.ins:
                self._in_status(i)

    # GX -> Panel (D-Bus-Schreibzugriff, z. B. Antippen am GX-Display)
    def on_write(self, path, value):
        parts = path.split('/')         # ['', 'SwitchableOutput', id, 'State'|'Dimming']
        if len(parts) != 4 or parts[1] != 'SwitchableOutput':
            return False
        i, field = parts[2], parts[3]
        why = self._usable(i)
        if why:
            log.info('Befehl abgelehnt (%s): %s', why, path)
            return False
        sp = self.specs[i]
        if isinstance(value, str):          # z. B. dbus-Kommandozeile: Zahl als Text
            try:
                value = float(value)
            except ValueError:
                log.info('Befehl abgelehnt (kein Zahlenwert): %s = %r', path, value)
                return False
        if field == 'State':
            if value not in (0, 1):
                log.info('Befehl abgelehnt (nur 0/1): %s = %r', path, value)
                return False
            self.send({'id': i, 's': int(value), 'r': self.rev})
            return True
        v = num(value)
        if v is None:
            log.info('Befehl abgelehnt (ungültig): %s = %r', path, value)
            return False
        if sp['t'] in (4, 6):
            # Stufenschalter: 1..max (1-basiert wie die Karte), Auswahlliste: Index 0..n-1
            lo, hi = (1, sp['max']) if sp['t'] == 4 else (0, len(sp['labels']) - 1)
            if v != int(v) or v < lo or v > hi:
                return False
            v = int(v)
        elif sp['t'] == 2:
            if v < 0 or v > 100:
                return False
        else:
            lo = sp.get('min')
            hi = sp.get('max')
            if (lo is not None and v < lo) or (hi is not None and v > hi):
                return False
        self.pending[i] = (v, self.rev)
        if self.timer is None:
            self.timer = GLib.timeout_add(SET_THROTTLE_MS, self._flush)
        return True

    def _flush(self):
        self.timer = None
        pend, self.pending = self.pending, {}
        for i, (v, rev) in pend.items():
            why = self._usable(i)       # in den 0,3 s gesperrt, Panel weg oder neuer Katalog -> verwerfen
            if why or rev != self.rev:
                log.info('Befehl verworfen (%s): %s', why or 'Katalog geändert', i)
                if i in self.specs:
                    self.svc['/SwitchableOutput/%s/Dimming' % i] = self.dim.get(i)   # Bestätigtes zurück
                continue
            self.send({'id': i, 'd': v, 'r': rev})
        return False

    # Panel -> GX (Werte aus soc/<host>/st)
    def apply_st(self, i, v):
        if not isinstance(v, dict):
            return
        if i in self.ins:
            self._apply_in(i, v)
            return
        sp = self.specs.get(i)
        if sp is None:
            return
        b = '/SwitchableOutput/%s/' % i
        t = sp['t']
        # Ohne s und d (z. B. {}) ist das Gerät am Panel nicht erreichbar: sperren, bis wieder ein Wert kommt
        if 's' in v or 'd' in v:
            self.off.discard(i)
        else:
            self.off.add(i)
        if 's' in v and t in (1, 2, 3, 4):
            self.state[i] = 1 if v.get('s') in (1, True) else 0
        if 'd' in v and t in (2, 3, 4, 6, 7):
            d = num(v.get('d'), -10000, 10000)
            if d is None:
                self.dim.pop(i, None)
            else:
                self.dim[i] = d
        # Immer den bestätigten Zustand zurückschreiben: velib hat einen angenommenen Schreibwert schon
        # übernommen – lehnt das Panel ab, schickt es den echten Zustand (bzw. {}) und der GX zeigt ihn wieder.
        if t in (1, 2, 3, 4):
            self.svc[b + 'State'] = self.state.get(i)
        if t in (2, 3, 4, 6, 7) and i not in self.pending:
            self.svc[b + 'Dimming'] = self.dim.get(i)
        if 'm' in v and t == 3:
            self.svc[b + 'Measurement'] = num(v.get('m'), -60, 150)
        self._status(i)

    def _apply_in(self, i, v):
        """Eingang: {"v":Wert} und/oder {"st":Status} – nur Werte setzen, nichts neu anlegen."""
        b = '/GenericInput/%s/' % i
        if 'v' in v:
            val = in_value(self.ins[i], v.get('v'))
            self.in_val[i] = val
            self.svc[b + 'Value'] = val
        if 'st' in v:
            st = v.get('st')
            if st is None:
                st = IN_STATUS_OK                   # Panel weiß nichts -> keine Marke
            elif small_int(st) not in (IN_STATUS_OK, IN_STATUS_FAULT, IN_STATUS_BATLOW):
                st = IN_STATUS_FAULT                # unbekannt -> lieber als Fehler zeigen
            self.in_st[i] = small_int(st)
        self._in_status(i)

    def close(self):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None
        log.info('entfernt: %s', self.svc.get_name())
        self.svc.__del__()
        self.svc = None
        close_buses(self.buses)


class Panel(object):
    def __init__(self, host, send):
        self.host = host
        self.send = send        # send(dict) -> soc/<host>/set
        self.devs = {}          # id -> Device
        self.sw = None          # SwitchService
        self.sw_sig = None
        self.cat = None         # letzter Katalog (für BatGuard-Wechsel)
        self.last = time.monotonic()

    def apply_cat(self, cat):
        items = cat.get('items') if isinstance(cat, dict) else None
        if not isinstance(items, list):
            log.warning('%s: Katalog ohne items – ignoriert', self.host)
            return
        self.cat = cat
        try:
            self.apply_switches(cat, items)
        except Exception:                   # Tanks, Akkus, GPS trotzdem übernehmen
            log.exception('%s: Schalter/Eingänge nicht übernommen', self.host)
        bat_ok = GUARD.battery_ok()
        want = {}
        gps = 0
        for it in items[:MAX_ITEMS]:
            if isinstance(it, dict) and it.get('k') in KINDS and it.get('id') is not None:
                if it['k'] == 'bat' and not bat_ok:
                    continue            # Batteriemonitor auf „Automatisch“ -> keine Akkus (BatGuard)
                if it['k'] == 'gps':
                    gps += 1
                    if gps > MAX_GPS:
                        continue
                want[clean_id(it['id'])] = it
        for i in list(self.devs):
            d = self.devs[i]
            if i not in want or KINDS[want[i]['k']] != d.kind or \
               (d.kind == 'battery' and d.cells != int(num(want[i].get('cells'), 0, MAX_CELLS) or 0)):
                d.close()
                del self.devs[i]
        for i, it in want.items():
            try:
                if i in self.devs:
                    self.devs[i].apply_cat(it)
                else:
                    self.devs[i] = Device(self.host, it)
            except BatBlocked as e:
                log.warning('%s/%s: Akku nicht angelegt – der Batteriemonitor des GX zeigt auf ihn '
                            '(Nummer %s)', self.host, i, e)
            except Exception:
                log.exception('%s/%s: konnte nicht angelegt werden', self.host, i)

    def apply_switches(self, cat, items):
        """Schalter (k=sw) und Eingänge (k=in) -> ein Dienst com.victronenergy.switch.soc_<panel>."""
        specs, ins, seen = [], [], set()
        for it in items:
            if len(specs) + len(ins) >= MAX_SWITCHES:
                break
            if not isinstance(it, dict) or it.get('id') is None:
                continue
            k = it.get('k')
            if k == 'sw':
                sp, lst = sw_spec(it), specs
            elif k == 'in':
                sp, lst = in_spec(it), ins
            else:
                continue
            if sp and sp['id'] not in seen:     # ids gelten für Schalter und Eingänge gemeinsam (st)
                seen.add(sp['id'])
                lst.append(sp)
        title = text(cat.get('name') or self.host)
        # Signatur nur aus dem Aufbau: Sperren ("lock") übernimmt set_access ohne Neuaufbau (sonst flackern die Karten)
        sig = json.dumps([title, [{k: v for k, v in sp.items() if k != 'lock'} for sp in specs], ins], sort_keys=True)
        if sig != self.sw_sig:              # Aufbau geändert -> Dienst neu anlegen
            if self.sw:
                self.sw.close()
                self.sw = None
            self.sw_sig = sig
            if specs or ins:
                try:
                    self.sw = SwitchService(self.host, title, specs, ins, self.send)
                except Exception:
                    log.exception('%s: Schalter/Eingänge konnten nicht angelegt werden', self.host)
                    self.sw_sig = None
        if self.sw:
            rev = small_int(cat.get('r'))   # Katalog-Revision; ohne sie bleibt die Bedienung gesperrt
            if rev is not None and not 0 <= rev <= 0xFFFFFFFF:
                rev = None
            self.sw.set_access(cat.get('ctl') is True, cat.get('vrm') is True, rev, specs)

    def apply_st(self, st):
        if not isinstance(st, dict):
            return
        for i, v in st.items():
            ci = clean_id(i)
            d = self.devs.get(ci)
            try:
                if d:
                    d.apply_st(v)
                elif self.sw:
                    self.sw.apply_st(ci, v)
            except Exception:
                log.exception('%s/%s: Wert nicht übernommen', self.host, i)

    def set_alive(self, on):
        for d in self.devs.values():
            d.set_connected(on)
        if self.sw:
            self.sw.set_alive(on)

    def close(self):
        for d in self.devs.values():
            d.close()
        self.devs.clear()
        if self.sw:
            self.sw.close()
            self.sw = None


class Bridge(object):
    def __init__(self, broker, port):
        self.panels = {}
        cid = 'soc-gx-%d' % os.getpid()
        try:        # paho-mqtt 2.x
            self.cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cid)
        except AttributeError:      # paho-mqtt 1.x (ältere Venus-Versionen)
            self.cli = mqtt.Client(client_id=cid)
        self.cli.on_connect = self.on_connect
        self.cli.on_message = self.on_message
        self.cli.reconnect_delay_set(2, 30)
        self.cli.connect_async(broker, port, 60)
        self.cli.loop_start()
        GLib.timeout_add_seconds(10, self.watch)

    # --- MQTT-Thread: nur weiterreichen, alles andere im GLib-Hauptthread ---
    def on_connect(self, cli, ud, flags, rc, props=None):
        log.info('MQTT verbunden (%s)', rc)
        cli.subscribe([('%s/+/cat' % PREFIX, 0), ('%s/+/st' % PREFIX, 0), ('%s/+/hb' % PREFIX, 0)])

    def on_message(self, cli, ud, msg):
        GLib.idle_add(self.handle, msg.topic, bytes(msg.payload))

    # --- GLib-Hauptthread ---
    def handle(self, topic, payload):
        parts = topic.split('/')
        if len(parts) != 3 or parts[0] != PREFIX:
            return False
        host, what = parts[1][:32], parts[2]
        p = self.panels.get(host)
        if p is None:
            if what != 'cat' or not payload:
                return False        # Werte ohne Katalog ignorieren
            if len(self.panels) >= MAX_PANELS:
                log.warning('zu viele Panels – %s ignoriert', host)
                return False
            p = self.panels[host] = Panel(host, lambda cmd, h=host: self.send_set(h, cmd))
            log.info('neues Panel: %s', host)
        if what == 'cat' and not payload:      # Katalog gelöscht -> Panel entfernen
            p.close()
            del self.panels[host]
            log.info('Panel abgemeldet: %s', host)
            return False
        p.last = time.monotonic()
        p.set_alive(True)
        if what in ('cat', 'st'):
            try:
                data = json.loads(payload.decode('utf-8'))
            except Exception:
                log.warning('%s/%s: kein gültiges JSON', host, what)
                return False
            if what == 'cat':
                p.apply_cat(data)
            else:
                p.apply_st(data)
        return False

    def watch(self):
        if GUARD.poll():                    # Batteriemonitor-Einstellung geändert -> Akkus neu prüfen
            for p in self.panels.values():
                if p.cat is not None:
                    p.apply_cat(p.cat)
        for p in self.panels.values():      # fest auf einen unserer Akkus umgestellt -> diesen entfernen
            for i in [i for i, d in p.devs.items() if d.kind == 'battery' and not GUARD.battery_ok(d.inst)]:
                log.warning('%s/%s: Batteriemonitor zeigt auf Panel-Akku – entfernt', p.host, i)
                p.devs.pop(i).close()
        now = time.monotonic()
        for p in self.panels.values():
            if now - p.last > STALE_S:
                p.set_alive(False)
        return True

    def send_set(self, host, cmd):
        """Befehl vom GX ans Panel (nie retained, damit nichts nachträglich schaltet)."""
        log.info('Befehl an %s: %s', host, cmd)
        try:
            self.cli.publish('%s/%s/set' % (PREFIX, host), json.dumps(cmd, separators=(',', ':')), 0, False)
        except Exception:
            log.exception('Befehl nicht gesendet')

    def stop(self):
        try:
            self.cli.loop_stop()
            self.cli.disconnect()
        except Exception:
            pass
        for p in self.panels.values():
            p.close()


def main():
    import argparse
    ap = argparse.ArgumentParser(description='Simple Open Camper – GX-Treiber')
    ap.add_argument('--broker', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=1883)
    ap.add_argument('--debug', action='store_true')
    a = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if a.debug else logging.INFO,
                        format='%(levelname)s %(message)s')
    log.info('soc-gx %s startet', VERSION)
    DBusGMainLoop(set_as_default=True)
    loop = GLib.MainLoop()
    GUARD.poll()                            # vor dem ersten Katalog wissen, ob Akkus erlaubt sind
    app_set = app_settings()                # noqa: F841 – Objekt halten, solange der Treiber läuft
    br = Bridge(a.broker, a.port)

    def bye(*_):
        log.info('beende')
        br.stop()
        loop.quit()
    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)
    loop.run()


if __name__ == '__main__':
    main()
