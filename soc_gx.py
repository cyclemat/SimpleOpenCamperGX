#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# Simple Open Camper – GX-Treiber (Venus OS)
#
# Liest die Werte, die ein S.O.C.-Panel per MQTT an den GX schickt, und legt sie als
# eigene D-Bus-Dienste an (Tanks, Temperaturen, Akkus – NUR ANZEIGE).
#
# Topics (Panel -> GX, Broker des GX, Port 1883):
#   soc/<host>/cat   Katalog (retained): {"v":1,"name":"…","items":[{"id","k","n",…}]}
#   soc/<host>/st    Werte:  {"<id>":{…}, …}   (nur geänderte Einträge genügen)
#   soc/<host>/hb    Lebenszeichen (beliebiger Inhalt), spätestens alle 30 s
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

VERSION = '0.3.0'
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
}
DEFAULT_INSTANCE = {'tank': 20, 'temperature': 20, 'battery': 40, 'switch': 60}

# Schalterkarten (com.victronenergy.switch, ab Venus OS v3.70): erlaubte Typen
#  1 Schalter, 2 Dimmer, 3 Solltemperatur, 4 Stufenschalter, 6 Auswahlliste, 7 Schieberegler
SW_TYPES = (1, 2, 3, 4, 6, 7)
MAX_SWITCHES = 32
MAX_LABELS = 16
SW_STATUS_ON = 0x09
SW_STATUS_DISABLED = 0x20
MODULE_CONNECTED = 0x100
SET_THROTTLE_MS = 300   # Schieberegler: höchstens alle 0,3 s einen Befehl ans Panel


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


class Device(object):
    """Ein D-Bus-Dienst für einen Eintrag aus dem Katalog eines Panels."""

    def __init__(self, host, item):
        self.host = host
        self.id = clean_id(item.get('id'))
        self.kind = KINDS[item['k']]
        self.uid = 'soc_%s_%s' % (clean_id(host), self.id)
        self.name = text(item.get('n') or self.id)
        self.cells = 0

        # Eindeutige Gerätenummer über localsettings (vergibt freie Nummern selbst)
        self.settings = SettingsDevice(
            dbus.SystemBus(private=True),
            {'ci': ['/Settings/Devices/%s/ClassAndVrmInstance' % self.uid,
                    '%s:%d' % (self.kind, DEFAULT_INSTANCE[self.kind]), 0, 0]},
            lambda *a: None)
        inst = int(str(self.settings['ci']).split(':')[1])
        self.inst = inst
        if self.kind == 'battery' and not GUARD.battery_ok(inst):
            raise BatBlocked(inst)

        s = VeDbusService('com.victronenergy.%s.%s' % (self.kind, self.uid),
                          bus=dbus.SystemBus(private=True), register=False)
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
        if self.svc['/Connected'] != (1 if on else 0):
            self.svc['/Connected'] = 1 if on else 0
            log.info('%s: %s', self.svc.get_name(), 'wieder da' if on else 'kein Lebenszeichen')

    def close(self):
        log.info('entfernt: %s', self.svc.get_name())
        self.svc.__del__()
        self.svc = None


def sw_spec(it):
    """Katalogeintrag k=sw prüfen und vereinheitlichen (None = unbrauchbar)."""
    t = it.get('t', 1)
    if t not in SW_TYPES:
        return None
    sp = {'id': clean_id(it.get('id')), 't': t, 'n': text(it.get('n') or it.get('id')),
          'g': text(it.get('g') or '', 32)}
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


class SwitchService(object):
    """Alle Schalterkarten eines Panels in einem Dienst com.victronenergy.switch.soc_<panel>.

    Befehle vom GX gehen nur ans Panel, wenn das Panel im Katalog "ctl": true meldet
    (Schalter „Bedienung vom GX erlauben“ am Panel, ab Werk aus). Sonst sind die Karten gesperrt.
    """

    def __init__(self, host, title, specs, send):
        self.host = host
        self.specs = {sp['id']: sp for sp in specs}
        self.send = send            # send(dict) -> soc/<host>/set
        self.ctl = False
        self.alive = True
        self.pending = {}           # id -> (feld, wert) für gedrosselte Schieberegler
        self.timer = None
        self.state = {}             # id -> letzter Ein/Aus-Zustand vom Panel
        self.uid = 'soc_%s' % clean_id(host)
        self.settings = SettingsDevice(
            dbus.SystemBus(private=True),
            {'ci': ['/Settings/Devices/%s_sw/ClassAndVrmInstance' % self.uid,
                    'switch:%d' % DEFAULT_INSTANCE['switch'], 0, 0]},
            lambda *a: None)
        inst = int(str(self.settings['ci']).split(':')[1])
        s = VeDbusService('com.victronenergy.switch.%s' % self.uid,
                          bus=dbus.SystemBus(private=True), register=False)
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
            s.add_path(b + 'Settings/CustomName', '')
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
        s.register()
        self.svc = s
        log.info('angelegt: %s (%d Schalter, Nummer %d)', s.get_name(), len(specs), inst)

    def set_access(self, ctl, vrm):
        """ctl: Bedienung erlaubt; vrm: auch in VRM/Fernoberflächen zeigen."""
        self.ctl = bool(ctl)
        show = 1 if vrm else 2      # 1 = alle Oberflächen, 2 = nur lokal (Display, Remote Console im LAN)
        for i in self.specs:
            self.svc['/SwitchableOutput/%s/Settings/ShowUIControl' % i] = show
            self._status(i)

    def _status(self, i):
        st = SW_STATUS_ON if self.state.get(i) else 0
        if not (self.ctl and self.alive):
            st |= SW_STATUS_DISABLED
        self.svc['/SwitchableOutput/%s/Status' % i] = st

    def set_alive(self, on):
        if self.alive != on:
            self.alive = on
            self.svc['/Connected'] = 1 if on else 0
            for i in self.specs:
                self._status(i)

    # GX -> Panel (D-Bus-Schreibzugriff, z. B. Antippen am GX-Display)
    def on_write(self, path, value):
        parts = path.split('/')         # ['', 'SwitchableOutput', id, 'State'|'Dimming']
        if len(parts) != 4 or not (self.ctl and self.alive):
            log.info('Befehl abgelehnt (Bedienung am Panel nicht erlaubt oder Panel weg): %s', path)
            return False
        i, field = parts[2], parts[3]
        sp = self.specs.get(i)
        if sp is None:
            return False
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
            self.send({'id': i, 's': int(value)})
            return True
        v = num(value)
        if v is None:
            log.info('Befehl abgelehnt (ungültig): %s = %r', path, value)
            return False
        if sp['t'] in (4, 6):
            hi = sp['max'] if sp['t'] == 4 else len(sp['labels']) - 1
            if v != int(v) or v < 0 or v > hi:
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
        self.pending[i] = v
        if self.timer is None:
            self.timer = GLib.timeout_add(SET_THROTTLE_MS, self._flush)
        return True

    def _flush(self):
        self.timer = None
        pend, self.pending = self.pending, {}
        for i, v in pend.items():
            self.send({'id': i, 'd': v})
        return False

    # Panel -> GX (Werte aus soc/<host>/st)
    def apply_st(self, i, v):
        sp = self.specs.get(i)
        if sp is None or not isinstance(v, dict):
            return
        b = '/SwitchableOutput/%s/' % i
        t = sp['t']
        if 's' in v and t in (1, 2, 3, 4):
            on = 1 if v.get('s') in (1, True) else 0
            self.state[i] = on
            self.svc[b + 'State'] = on
        if 'd' in v and t in (2, 3, 4, 6, 7) and i not in self.pending:
            self.svc[b + 'Dimming'] = num(v.get('d'), -10000, 10000)
        if 'm' in v and t == 3:
            self.svc[b + 'Measurement'] = num(v.get('m'), -60, 150)
        if t in (6, 7) and i not in self.state:
            self.state[i] = 1
        self._status(i)

    def close(self):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None
        log.info('entfernt: %s', self.svc.get_name())
        self.svc.__del__()
        self.svc = None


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
        self.apply_switches(cat, items)
        bat_ok = GUARD.battery_ok()
        want = {}
        for it in items[:MAX_ITEMS]:
            if isinstance(it, dict) and it.get('k') in KINDS and it.get('id') is not None:
                if it['k'] == 'bat' and not bat_ok:
                    continue            # Batteriemonitor auf „Automatisch“ -> keine Akkus (BatGuard)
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
        specs = []
        for it in items:
            if isinstance(it, dict) and it.get('k') == 'sw' and it.get('id') is not None:
                sp = sw_spec(it)
                if sp and sp['id'] not in [x['id'] for x in specs]:
                    specs.append(sp)
            if len(specs) >= MAX_SWITCHES:
                break
        title = text(cat.get('name') or self.host)
        sig = json.dumps([title, specs], sort_keys=True)
        if sig != self.sw_sig:              # Aufbau geändert -> Dienst neu anlegen
            if self.sw:
                self.sw.close()
                self.sw = None
            self.sw_sig = sig
            if specs:
                try:
                    self.sw = SwitchService(self.host, title, specs, self.send)
                except Exception:
                    log.exception('%s: Schalter konnten nicht angelegt werden', self.host)
                    self.sw_sig = None
        if self.sw:
            self.sw.set_access(cat.get('ctl') is True, cat.get('vrm') is True)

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
