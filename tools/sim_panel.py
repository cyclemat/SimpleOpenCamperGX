#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Simple Open Camper – Panel-Simulator für den GX-Treiber.

Schickt erfundene Werte an den MQTT-Broker eines GX (ohne Panel, ohne Zusatzpakete) und führt
Befehle vom GX (soc/<panel>/set) aus – wie ein echtes Panel mit „Bedienung vom GX erlauben“.

  python sim_panel.py <GX-Adresse> [Minuten] [--nur-anzeigen] [--vrm] [--ohne-gps]
  python sim_panel.py <GX-Adresse> --weg      Katalog löschen (Test-Geräte verschwinden)
"""
import json
import math
import select
import socket
import struct
import sys
import time

HOST = 'simpanel'


def enc_len(n):
    out = b''
    while True:
        b = n % 128
        n //= 128
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out


def s(x):
    b = x.encode()
    return struct.pack('>H', len(b)) + b


def pkt(t, body):
    return bytes([t]) + enc_len(len(body)) + body


class Mqtt(object):
    def __init__(self, host):
        self.sock = socket.create_connection((host, 1883), timeout=10)
        body = s('MQTT') + bytes([4, 0x02]) + struct.pack('>H', 60) + s('soc-sim-%d' % int(time.time()))
        self.sock.sendall(pkt(0x10, body))
        ack = self.sock.recv(4)
        if len(ack) < 4 or ack[0] != 0x20 or ack[3] != 0:
            raise SystemExit('MQTT-Anmeldung abgelehnt: %r' % ack)
        self.buf = b''

    def pub(self, topic, payload, retain=False):
        if not isinstance(payload, bytes):
            payload = json.dumps(payload, separators=(',', ':'), ensure_ascii=False).encode()
        self.sock.sendall(pkt(0x30 | (1 if retain else 0), s(topic) + payload))

    def sub(self, topic):
        self.sock.sendall(pkt(0x82, struct.pack('>H', 1) + s(topic) + b'\x00'))

    def ping(self):
        self.sock.sendall(b'\xc0\x00')

    def poll(self, wait):
        """Eingehende PUBLISH-Pakete bis zu <wait> s lesen -> Liste (topic, payload)."""
        out = []
        end = time.time() + wait
        while True:
            left = end - time.time()
            if left <= 0:
                break
            r, _, _ = select.select([self.sock], [], [], left)
            if not r:
                break
            data = self.sock.recv(4096)
            if not data:
                raise ConnectionError('Verbindung zum GX getrennt')
            self.buf += data
            while len(self.buf) >= 2:
                mult, ln, i = 1, 0, 1
                while True:
                    if i >= len(self.buf):
                        return out
                    b = self.buf[i]
                    ln += (b & 127) * mult
                    mult *= 128
                    i += 1
                    if not b & 128:
                        break
                if len(self.buf) < i + ln:
                    break
                typ, body = self.buf[0], self.buf[i:i + ln]
                self.buf = self.buf[i + ln:]
                if typ >> 4 == 3:
                    tl = struct.unpack('>H', body[:2])[0]
                    off = 2 + tl + (2 if typ & 0x06 else 0)
                    out.append((body[2:2 + tl].decode(), body[off:]))
        return out


MODES = ['Aus', 'Eco', 'Hoch', 'Boost']
WATER = ['Aus', 'Eco 40 °C', 'Heiß 60 °C', 'Boost']
ENERGY = ['Gas', 'Elektro 900 W', 'Elektro 1800 W', 'Mix 900 W', 'Mix 1800 W']


REV = 4711     # Katalog-Revision "r": der Treiber schickt sie in jedem Befehl zurück


def catalog(ctl, vrm):
    return {'v': 1, 'name': 'Simulator', 'ctl': ctl, 'vrm': vrm, 'r': REV, 'items': [
        {'id': 'w1', 'k': 'tank', 'n': 'Frischwasser', 'fluid': 1, 'cap': 100},
        {'id': 'w2', 'k': 'tank', 'n': 'Abwasser', 'fluid': 2, 'cap': 80},
        {'id': 'g1', 'k': 'tank', 'n': 'Gas', 'fluid': 8, 'cap': 11},
        {'id': 't1', 'k': 'temp', 'n': 'Innen', 'tt': 3},
        {'id': 't2', 'k': 'temp', 'n': 'Kühlschrank', 'tt': 1},
        {'id': 'b1', 'k': 'bat', 'n': 'Testakku', 'cells': 4, 'cap': 200},
        {'id': 'gps', 'k': 'gps', 'n': 'GPS Panel'},
        # Schalterkarten
        {'id': 'l1', 'k': 'sw', 't': 1, 'n': 'Licht Küche', 'g': 'Licht'},
        {'id': 'l2', 'k': 'sw', 't': 2, 'n': 'Licht Wohnraum', 'g': 'Licht'},
        {'id': 'p1', 'k': 'sw', 't': 1, 'n': 'Wasserpumpe', 'g': 'Wasser'},
        # Heizung (Truma Combi) als Gruppe von Karten
        {'id': 'h1', 'k': 'sw', 't': 3, 'n': 'Raumtemperatur', 'g': 'Truma Combi',
         'min': 5, 'max': 30, 'step': 0.5, 'dec': 1},
        {'id': 'h2', 'k': 'sw', 't': 6, 'n': 'Heizstufe', 'g': 'Truma Combi', 'labels': MODES},
        {'id': 'h3', 'k': 'sw', 't': 6, 'n': 'Warmwasser', 'g': 'Truma Combi', 'labels': WATER},
        {'id': 'h4', 'k': 'sw', 't': 6, 'n': 'Energie', 'g': 'Truma Combi', 'labels': ENERGY},
        {'id': 'h5', 'k': 'sw', 't': 4, 'n': 'Lüfter', 'g': 'Truma Combi', 'max': 5},   # Stufen 1..max, Karte höchstens 7
        # gesperrter Schalter (am Panel mit Code/Rückfrage) – am GX nur Anzeige
        {'id': 'a1', 'k': 'sw', 't': 1, 'n': 'Alarmanlage', 'g': 'Alarm', 'lock': True},
        {'id': 'a2', 'k': 'in', 't': 0, 'n': 'Alarm ausgelöst', 'g': 'Alarm', 'labels': ['/no', '/yes']},
        # E-Block (z. B. Schaudt/CBE) als Gruppe
        {'id': 'e1', 'k': 'sw', 't': 1, 'n': 'Pumpe', 'g': 'E-Block'},
        {'id': 'e2', 'k': 'sw', 't': 1, 'n': 'Innenlicht', 'g': 'E-Block'},
        {'id': 'e3', 'k': 'sw', 't': 1, 'n': 'Außenlicht', 'g': 'E-Block'},
        {'id': 'e4', 'k': 'sw', 't': 6, 'n': 'Batterie', 'g': 'E-Block', 'labels': ['Aufbau', 'Fahrzeug']},
        {'id': 'e5', 'k': 'in', 't': 1, 'n': 'Aufbaubatterie', 'g': 'E-Block', 'unit': 'V', 'dec': 2},
        {'id': 'e6', 'k': 'in', 't': 1, 'n': 'Starterbatterie', 'g': 'E-Block', 'unit': 'V', 'dec': 2},
        # Eingänge/Melder (GenericInput, nur Anzeige; geprüft mit Venus OS v3.90-beta21)
        {'id': 'i1', 'k': 'in', 't': 0, 'n': 'Tür Eingang', 'g': 'Melder', 'labels': ['Zu', 'Offen']},
        {'id': 'i2', 'k': 'in', 't': 0, 'n': 'Fenster Bad', 'g': 'Melder', 'labels': ['/closed', '/open']},
        {'id': 'i3', 'k': 'in', 't': 0, 'n': 'Wassermelder', 'g': 'Melder', 'labels': ['/ok', '/alarm']},
        {'id': 'i4', 'k': 'in', 't': 0, 'n': 'Bewegung', 'g': 'Melder', 'labels': ['/no', '/yes'],
         'pl': 'Bewegung / Motion'},
        {'id': 'i5', 'k': 'in', 't': 3, 'n': 'Außen', 'g': 'Melder', 'min': -20, 'max': 40, 'dec': 1},
        {'id': 'i6', 'k': 'in', 't': 2, 'n': 'Feuchte Bad', 'g': 'Melder', 'unit': '%', 'min': 0, 'max': 100},
    ]}


SW = {'l1': {'s': 0}, 'l2': {'s': 1, 'd': 40}, 'p1': {'s': 0},
      'h1': {'s': 1, 'd': 21.0}, 'h2': {'d': 1}, 'h3': {'d': 1}, 'h4': {'d': 0}, 'h5': {'s': 1, 'd': 3},
      'a1': {'s': 1}, 'e1': {'s': 0}, 'e2': {'s': 1}, 'e3': {'s': 0}, 'e4': {'d': 0}}
LOCKED = ('a1',)


def values(t):
    w = 0.5 + 0.5 * math.sin(t / 60.0)
    cells = [round(3.30 + 0.02 * math.sin(t / 20.0 + k), 3) for k in range(4)]
    cur = round(-6 + 10 * math.sin(t / 45.0), 2)
    volt = round(sum(cells), 2)
    room = round(19.5 + 1.5 * math.sin(t / 50.0), 1)
    st = {
        'w1': {'l': round(20 + 70 * w, 1)},
        'w2': {'l': round(80 - 60 * w, 1)},
        'g1': {'l': round(55 + 5 * math.sin(t / 90.0), 1)},
        't1': {'t': room, 'h': round(48 + 5 * math.sin(t / 70.0), 1)},
        't2': {'t': round(5 + 1.0 * math.sin(t / 30.0), 1)},
        'b1': {'soc': round(70 + 10 * w, 1), 'v': volt, 'i': cur, 'p': round(volt * cur),
               't': 14.5, 'c': cells, 'ah': -42.0, 'rem': 150.0},
    }
    for i, v in SW.items():
        st[i] = dict(v)
    st['h1']['m'] = room
    # GPS: langsame Runde um einen Punkt (Testposition, keine echte)
    st['gps'] = {'lat': round(51.0 + 0.001 * math.sin(t / 60.0), 6),
                 'lon': round(10.0 + 0.0015 * math.cos(t / 60.0), 6),
                 'alt': 210.0, 'kmh': 12.0, 'crs': round((t * 6) % 360), 'sat': 9, 'fix': 1}
    # Melder mit wechselnden Zuständen
    st['i1'] = {'v': int(t // 20) % 2}                         # Tür alle 20 s auf/zu
    st['i2'] = {'v': 1 if (t % 90) < 30 else 0}                 # Fenster 30 s von 90 s offen
    wet = (t % 120) >= 100                                      # Wassermelder 20 s von 120 s Alarm
    st['i3'] = {'v': 1 if wet else 0, 'st': 2 if (t % 240) >= 180 else 0}   # zeitweise Batterie schwach
    st['i4'] = {'v': 1 if (t % 15) < 5 else 0}                  # Bewegung
    st['i5'] = {'v': round(8 + 4 * math.sin(t / 80.0), 1)}
    st['i6'] = {'v': round(60 + 20 * math.sin(t / 40.0))}
    st['a2'] = {'v': 0}
    st['e5'] = {'v': round(13.2 + 0.2 * math.sin(t / 30.0), 2)}
    st['e6'] = {'v': round(12.6 + 0.1 * math.sin(t / 50.0), 2)}
    return st


def do_set(cmd):
    i = cmd.get('id')
    if cmd.get('r') != REV:
        print('  abgelehnt (Katalog-Revision passt nicht):', cmd)
        return
    if i in LOCKED:
        print('  FEHLER: Befehl für gesperrten Schalter angekommen (Treiber hätte ihn ablehnen müssen):', cmd)
        return
    if i not in SW:
        print('  unbekannter Befehl', cmd)
        return
    if 's' in cmd:
        SW[i]['s'] = 1 if cmd['s'] else 0
    if 'd' in cmd:
        SW[i]['d'] = cmd['d']
    print('  Befehl vom GX ausgeführt:', cmd)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    gx = sys.argv[1]
    base = 'soc/%s/' % HOST
    m = Mqtt(gx)
    if '--weg' in sys.argv:
        m.pub(base + 'cat', b'', retain=True)
        time.sleep(1)
        print('Katalog gelöscht – Test-Geräte werden entfernt.')
        return
    args = [a for a in sys.argv[2:] if not a.startswith('--')]
    mins = float(args[0]) if args else 5
    ctl = '--nur-anzeigen' not in sys.argv
    cat = catalog(ctl, '--vrm' in sys.argv)
    if '--ohne-gps' in sys.argv:        # keine Testposition (landet sonst evtl. in VRM)
        cat['items'] = [it for it in cat['items'] if it.get('k') != 'gps']
    m.pub(base + 'cat', cat, retain=True)
    m.sub(base + 'set')
    print('Katalog gesendet (%d Einträge, Bedienung vom GX %s), %g min ...'
          % (len(cat['items']), 'erlaubt' if ctl else 'gesperrt', mins))
    t0 = time.time()
    last_hb = last_st = -100
    while time.time() - t0 < mins * 60:
        t = time.time() - t0
        changed = False
        try:
            for topic, payload in m.poll(0.5):
                if topic == base + 'set':
                    try:
                        do_set(json.loads(payload.decode('utf-8')))
                        changed = True
                    except ValueError:
                        pass
            st = values(t)
            if '--ohne-gps' in sys.argv:
                st.pop('gps', None)
            if changed or t - last_st >= 5:
                m.pub(base + 'st', st)
                last_st = t
            if t - last_hb >= 30:
                m.pub(base + 'hb', b'1')
                m.ping()
                last_hb = t
        except (OSError, ConnectionError) as e:
            # Verbindung weg (z. B. Tailscale/WLAN kurz unterbrochen): neu verbinden, Katalog/Abo erneuern
            print('Verbindung getrennt (%s) – verbinde neu ...' % e)
            time.sleep(3)
            try:
                m = Mqtt(gx)
                m.pub(base + 'cat', cat, retain=True)
                m.sub(base + 'set')
                last_hb = last_st = -100
                print('wieder verbunden')
            except OSError as e2:
                print('noch nicht erreichbar (%s)' % e2)
    print('fertig (Katalog bleibt; Geräte zeigen nach 90 s „nicht verbunden“).')


if __name__ == '__main__':
    main()
