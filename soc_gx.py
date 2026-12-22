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
# Ein S.O.C.-Akku wird damit nie BMS für DVCC und übernimmt nicht den Batteriemonitor,
# solange dieser in den Einstellungen fest gewählt ist.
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

VERSION = '0.1.0'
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
DEFAULT_INSTANCE = {'tank': 20, 'temperature': 20, 'battery': 40}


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
            s['/TemperatureType'] = int(num(item.get('tt'), 0, 6) or 2)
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


class Panel(object):
    def __init__(self, host):
        self.host = host
        self.devs = {}          # id -> Device
        self.last = time.monotonic()

    def apply_cat(self, cat):
        items = cat.get('items') if isinstance(cat, dict) else None
        if not isinstance(items, list):
            log.warning('%s: Katalog ohne items – ignoriert', self.host)
            return
        want = {}
        for it in items[:MAX_ITEMS]:
            if isinstance(it, dict) and it.get('k') in KINDS and it.get('id') is not None:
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
            except Exception:
                log.exception('%s/%s: konnte nicht angelegt werden', self.host, i)

    def apply_st(self, st):
        if not isinstance(st, dict):
            return
        for i, v in st.items():
            d = self.devs.get(clean_id(i))
            if d:
                try:
                    d.apply_st(v)
                except Exception:
                    log.exception('%s/%s: Wert nicht übernommen', self.host, i)

    def close(self):
        for d in self.devs.values():
            d.close()
        self.devs.clear()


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
            p = self.panels[host] = Panel(host)
            log.info('neues Panel: %s', host)
        if what == 'cat' and not payload:      # Katalog gelöscht -> Panel entfernen
            p.close()
            del self.panels[host]
            log.info('Panel abgemeldet: %s', host)
            return False
        p.last = time.monotonic()
        for d in p.devs.values():
            d.set_connected(True)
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
        now = time.monotonic()
        for p in self.panels.values():
            if now - p.last > STALE_S:
                for d in p.devs.values():
                    d.set_connected(False)
        return True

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
