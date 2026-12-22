#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Simple Open Camper – Panel-Simulator für den GX-Treiber.
# Schickt erfundene Werte an den MQTT-Broker eines GX (ohne Panel, ohne Zusatzpakete).
#   python sim_panel.py <GX-Adresse> [Minuten] [--weg]
#   --weg  löscht den Katalog (Treiber entfernt dann die Test-Geräte) und beendet.
import json
import math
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

    def pub(self, topic, payload, retain=False):
        if not isinstance(payload, bytes):
            payload = json.dumps(payload, separators=(',', ':')).encode()
        self.sock.sendall(pkt(0x30 | (1 if retain else 0), s(topic) + payload))

    def ping(self):
        self.sock.sendall(b'\xc0\x00')


CAT = {'v': 1, 'name': 'Simulator', 'items': [
    {'id': 'w1', 'k': 'tank', 'n': 'Frischwasser', 'fluid': 1, 'cap': 100},
    {'id': 'w2', 'k': 'tank', 'n': 'Abwasser', 'fluid': 2, 'cap': 80},
    {'id': 'g1', 'k': 'tank', 'n': 'Gas', 'fluid': 8, 'cap': 11},
    {'id': 't1', 'k': 'temp', 'n': 'Innen', 'tt': 3},
    {'id': 't2', 'k': 'temp', 'n': 'Kühlschrank', 'tt': 1},
    {'id': 'b1', 'k': 'bat', 'n': 'Testakku', 'cells': 4, 'cap': 200},
]}


def state(t):
    w = 0.5 + 0.5 * math.sin(t / 60.0)
    cells = [round(3.30 + 0.02 * math.sin(t / 20.0 + k), 3) for k in range(4)]
    cur = round(-6 + 10 * math.sin(t / 45.0), 2)
    volt = round(sum(cells), 2)
    return {
        'w1': {'l': round(20 + 70 * w, 1)},
        'w2': {'l': round(80 - 60 * w, 1)},
        'g1': {'l': round(55 + 5 * math.sin(t / 90.0), 1)},
        't1': {'t': round(20.5 + 1.5 * math.sin(t / 50.0), 1), 'h': round(48 + 5 * math.sin(t / 70.0), 1)},
        't2': {'t': round(5 + 1.0 * math.sin(t / 30.0), 1)},
        'b1': {'soc': round(70 + 10 * w, 1), 'v': volt, 'i': cur, 'p': round(volt * cur),
               't': 14.5, 'c': cells, 'ah': -42.0, 'rem': 150.0},
    }


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__ or 'python sim_panel.py <GX-Adresse> [Minuten] [--weg]')
    gx = sys.argv[1]
    base = 'soc/%s/' % HOST
    m = Mqtt(gx)
    if '--weg' in sys.argv:
        m.pub(base + 'cat', b'', retain=True)
        time.sleep(1)
        print('Katalog gelöscht – Test-Geräte werden entfernt.')
        return
    mins = float(sys.argv[2]) if len(sys.argv) > 2 else 5
    m.pub(base + 'cat', CAT, retain=True)
    print('Katalog gesendet (%d Einträge), sende %g min lang Werte ...' % (len(CAT['items']), mins))
    t0 = time.time()
    last_hb = 0
    while time.time() - t0 < mins * 60:
        t = time.time() - t0
        m.pub(base + 'st', state(t))
        if t - last_hb >= 30:
            m.pub(base + 'hb', b'1')
            m.ping()
            last_hb = t
        time.sleep(5)
    print('fertig (Katalog bleibt; Geräte zeigen nach 90 s „nicht verbunden“).')


if __name__ == '__main__':
    main()
