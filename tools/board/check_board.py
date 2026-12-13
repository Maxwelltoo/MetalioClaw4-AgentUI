"""Run one explicit USB self-test at a time. Print only board check results."""
import argparse
import re
import time
import serial
from serial.tools.list_ports import comports


def connect():
    ports = [p.device for p in comports() if (p.vid, p.pid) == (0x303a, 0x1001)]
    if len(ports) != 1:
        raise serial.SerialException('Expected one P4 USB console')
    link = serial.Serial(baudrate=115200, timeout=.4, write_timeout=2)
    link.port = ports[0]
    link.dtr = link.rts = False
    link.open()
    return link


def check(name):
    end = time.monotonic() + {'cell': 240, 'sleep': 1200, 'battery': 55}.get(name, 75)
    sent = False
    rounds = set()
    while time.monotonic() < end:
        try:
            with connect() as port:
                if not sent:
                    port.reset_input_buffer()
                    port.write(f'\nCHECK {name}\n'.encode())
                    sent = True
                while time.monotonic() < end:
                    raw = port.readline(512)
                    if b'Guru Meditation' in raw or b'assert failed:' in raw or b'abort() was called' in raw:
                        raise RuntimeError('Device fault during '+name)
                    if b'BoardCheck: ' not in raw:
                        continue
                    result = raw.split(b'BoardCheck: ',1)[1].split(b'\x1b')[0].strip().decode('ascii','replace')
                    print(result, flush=True)
                    if result.startswith(('busy','worker allocation failed')):
                        return False
                    if result.startswith('end '+name+' '):
                        return result.endswith('ok=1')
                    cell = re.fullmatch(r'cell round=([12]) link=1 wifi_off=1 tcp=1',result)
                    if cell:
                        rounds.add(cell[1])
                        if len(rounds)==2:
                            return True
                    elif result.startswith('cell round='):
                        return False
        except serial.SerialException:
            time.sleep(.7)
    raise TimeoutError(name)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checks',nargs='+',choices=['storage','camera','audio','idle','battery','report','wifi','cell','sleep'])
    failed=[]
    for test in parser.parse_args().checks:
        if not check(test):
            failed.append(test)
    if failed:
        raise SystemExit('Failed: '+', '.join(failed))
