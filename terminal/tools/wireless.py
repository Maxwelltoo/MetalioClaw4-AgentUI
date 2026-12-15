"""Windows-only USB enrollment; subsequent commands use authenticated LAN only."""
import argparse
import ctypes as ct
import ipaddress
import os
from pathlib import Path
import secrets
import time


class Blob(ct.Structure):
    _fields_ = [('size', ct.c_uint32), ('data', ct.c_void_p)]


def dpapi(data, encrypt):
    buf = ct.create_string_buffer(data)
    src = Blob(len(data), ct.addressof(buf))
    dst = Blob()
    fn = ct.windll.crypt32.CryptProtectData if encrypt else ct.windll.crypt32.CryptUnprotectData
    if not fn(ct.byref(src), None, None, None, None, 1, ct.byref(dst)):
        raise RuntimeError('Windows user key unavailable')
    try:
        return ct.string_at(dst.data, dst.size)
    finally:
        ct.memset(dst.data, 0, dst.size)
        ct.windll.kernel32.LocalFree(ct.c_void_p(dst.data))


def store():
    return Path(os.environ['LOCALAPPDATA']) / 'Metalio-Claw4' / 'debug.dpapi'


def save(ip, key):
    p = store()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix('.tmp')
    tmp.write_bytes(dpapi(ipaddress.IPv4Address(ip).packed + key, True))
    tmp.replace(p)


def load():
    data = dpapi(store().read_bytes(), False)
    if len(data) != 36:
        raise ValueError('invalid pairing')
    return str(ipaddress.IPv4Address(data[:4])), data[4:]


def main():
    from client import Client, pair
    from power import decode
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['enroll','forget','logs','follow','status','address','receiver','capture','nu','clock'])
    parser.add_argument('--ip', type=ipaddress.IPv4Address)
    args = parser.parse_args()
    if args.action == 'forget':
        pair(control=b'M2FORGET')
        store().unlink(missing_ok=True)
        print('USB revocation acknowledged')
        return
    if args.action == 'enroll':
        key = secrets.token_bytes(32)
        ip = pair(key, persist=True)
        if ip == '0.0.0.0':
            raise RuntimeError('wait for Wi-Fi then repeat enrollment')
        Client((ip,key)).call('status')
        save(ip,key)
        print('paired and verified')
        return
    if args.action == 'address':
        if not args.ip or not args.ip.is_private or args.ip.is_unspecified or args.ip.is_loopback:
            parser.error('supply the device LAN address with --ip')
        key = load()[1]
        Client((str(args.ip),key)).call('status')
        save(args.ip,key)
        return
    c = Client(load())
    if args.action == 'nu':
        from nu1680 import decode as nu_decode
        for i,line in enumerate(c.call('receiver',x=2)[0]['detail'].splitlines()):
            print('last_sample' if not i else 'event',nu_decode(line))
        return
    if args.action in ('receiver','capture'):
        lines = c.call('receiver', x=int(args.action == 'capture'))[0]['detail'].splitlines()
        fields = 'last_ms polls errors changes writes fast_ms before_1e before_15 after_1e after_15'.split()
        header = dict(zip(fields, map(int,lines[0].split()), strict=True))
        for key in fields[6:]:
            header[key] = f'0x{header[key]:02X}' if header[key]>=0 else None
        print(header)
        print('uptime_ms ack60 usb_p12 qi_p13  (-1 unknown)')
        for line in lines[1:]:
            ms,ack,usb,qi = map(int,line.split())
            print(ms,ack,usb,qi)
        return
    if args.action in ('status','clock'):
        c.command(args.action)
        return
    last = 0
    boot = None
    while True:
        try:
            entries = c.call('logs')[0]['detail'].splitlines()
            if c.boot != boot:
                if boot is not None:
                    print('reboot',flush=True)
                last,boot = 0,c.boot
            for line in entries:
                seq,ms,kind,rc,body = line.split(' ',4)
                if int(seq) <= last:
                    continue
                if int(seq)>last+1:
                    print('gap',int(seq)-last-1,flush=True)
                print(seq,ms,kind,rc,decode(body) if kind=='power' else '',flush=True)
                last = int(seq)
        except (OSError,RuntimeError) as err:
            if args.action != 'follow':
                raise
            print('reconnecting',type(err).__name__,flush=True)
            c = Client(load())
        if args.action != 'follow':
            return
        time.sleep(2)


if __name__ == '__main__':
    main()
