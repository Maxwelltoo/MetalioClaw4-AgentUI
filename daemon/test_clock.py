"""NAS <-> paired firmware clock tests; no changes to the host clock or TZ."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import metalio as m


class ClockSync(unittest.TestCase):
    def setUp(self):
        key = os.urandom(32)
        self.cipher = AESGCM(key)
        self.service = m.Service(key, lambda: self.fail('unexpected collector'))

    def request(self, op=9, arg=b''):
        return (struct.pack('!BBBBHHB', 1, op, 42, 0, 720, 720, len(arg)) + arg).ljust(144, b'\0')

    def exchange(self, raw):
        with ThreadPoolExecutor(1) as pool:
            server, peer = socket.socketpair()
            with server, peer:
                peer.settimeout(3)
                worker = pool.submit(self.service.tcp, server)
                challenge = peer.recv(16, socket.MSG_WAITALL)
                nonce = os.urandom(12)
                peer.sendall(nonce + self.cipher.encrypt(nonce, raw, challenge))
                worker.result(timeout=3)
                packet = peer.recv(3105)
                self.assertEqual(len(packet), 172)
                with self.assertRaises(InvalidTag):
                    self.cipher.decrypt(packet[:12], packet[12:], challenge + os.urandom(12))
                return self.cipher.decrypt(packet[:12], packet[12:], challenge + nonce)

    def test_utc_clock_and_telemetry(self):
        instant = datetime(2026, 12, 31, 16, 0, tzinfo=timezone.utc)
        ms = int(instant.timestamp()) * 1000 + 321
        with patch.object(time, 'time_ns', return_value=ms * 1_000_000 + 654321):
            reply = self.exchange(self.request())
        self.assertEqual(reply, (bytes([1, 9, 0, 10]) + struct.pack('!Qh', ms, 480)).ljust(144, b'\0'))
        self.assertEqual(self.service.command({'op': 'battery.read'})['level'], 42)
        self.assertEqual(self.exchange(self.request(0)), b'\x01' + bytes(143))
        self.assertEqual(self.exchange(self.request(10))[:4], bytes([1, 10, 2, 0]))
        self.assertEqual(self.exchange(self.request(9, b'extra'))[:4], bytes([1, 9, 2, 0]))

    def test_invalid_nas_epoch(self):
        for ms in (0, 1735689600000 - 1, 4102444800000):
            with patch.object(time, 'time_ns', return_value=ms * 1_000_000):
                self.assertEqual(self.service.device(self.request()), (m.UNAVAILABLE, b''))
        for ms in (1735689600000, 4102444800000 - 1):
            with patch.object(time, 'time_ns', return_value=ms * 1_000_000):
                self.assertEqual(self.service.device(self.request()), (m.OK, struct.pack('!Qh', ms, 480)))

    @unittest.skipUnless(shutil.which('g++'), 'host C++ compiler not installed')
    def test_firmware_decoder_schedule_and_local_midnight(self):
        source = Path(__file__).resolve().parents[1] / 'main' / 'terminal_host'
        if not (source / 'clock_sync.h').exists():
            self.skipTest('standalone daemon installation')
        ms = int(datetime(2026, 12, 31, 16, 0, tzinfo=timezone.utc).timestamp()) * 1000 + 321
        with patch.object(time, 'time_ns', return_value=ms * 1_000_000):
            reply = self.exchange(self.request())
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / 'clock'
            subprocess.run(['g++', '-std=c++17', '-Wall', '-Werror', '-I', source,
                            '-x', 'c++', '-', '-o', binary], input=CPP.encode(), check=True)
            subprocess.run([binary], input=reply, check=True, env=dict(os.environ, TZ='UTC0'))


CPP = r'''
#include "clock_sync.h"
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <initializer_list>
using namespace agent_ui::terminal::clock_sync;
int main() {
    uint8_t data[144];
    assert(fread(data,1,sizeof(data),stdin)==sizeof(data));
    int64_t instant = 0;
    assert(Decode(data,144,10000,instant));
    assert(instant%1000000==326000);
    time_t seconds=instant/1000000;
    assert(setenv("TZ",kTimezone,1)==0); tzset();
    tm wall{}, utc{};
    assert(localtime_r(&seconds,&wall) && gmtime_r(&seconds,&utc));
    assert(wall.tm_year==127 && wall.tm_mon==0 && wall.tm_mday==1 && wall.tm_hour==0 && wall.tm_min==0);
    assert(utc.tm_year==126 && utc.tm_mon==11 && utc.tm_mday==31 && utc.tm_hour==16);
    assert(!Decode(data,143,0,instant));
    assert(!Decode(data,144,1000001,instant));
    assert(!Decode(data,144,-1,instant));
    for (int i : {0,1,2,3,4,12,13,143}) {
        data[i] ^= 2;
        assert(!Decode(data,144,0,instant));
        data[i] ^= 2;
    }
    uint8_t legacy[144]={1,9,2,0};
    assert(!Decode(legacy,144,0,instant));
    Schedule s;
    assert(!s.Ready(1)); s.connected=true; assert(s.Ready(1));
    s.Snooze(1,false,true); assert(!s.Ready(kLegacyUs));assert(s.Ready(1+kLegacyUs));
    s.Snooze(1,false,false); assert(!s.Ready(kRetryUs));assert(s.Ready(1+kRetryUs));
    s.Snooze(1,true,false); assert(!s.Ready(kRefreshUs));assert(s.Ready(1+kRefreshUs));
    s.Reset(); assert(!s.Ready(2)); s.connected=true;assert(s.Ready(2));
}
'''

if __name__ == '__main__':
    unittest.main()
