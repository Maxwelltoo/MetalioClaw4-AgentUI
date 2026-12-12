"""P4 paired LAN developer client. Secrets live in process memory only."""
import argparse, json, re, secrets, socket, struct, time, statistics, ipaddress
from pathlib import Path
import serial
from serial.tools.list_ports import comports
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from PIL import Image

ROOT = Path(__file__).resolve().parent
A = ROOT / 'm1-demo' / 'main.lua'
B = ROOT / 'nas-b.lua'
OPS = ('status','open','close','deploy','click','snapshot','reset')


def pair(key=None, timeout=12):
    ports = [p.device for p in comports() if (p.vid,p.pid)==(0x303a,0x1001)]
    if len(ports)!=1: raise RuntimeError('connect exactly one P4')
    with serial.Serial(None,115200,timeout=.25,write_timeout=2) as s:
        s.dtr=s.rts=False
        s.port=ports[0]
        s.open()
        s.reset_input_buffer()
        deadline=time.monotonic()+timeout
        send_at=0
        while time.monotonic()<deadline:
            if time.monotonic() >= send_at:
                s.write(b'\n'+(b'M2PAIR1:'+key.hex().encode() if key else b'M2IP?')+b'\n')
                send_at=time.monotonic()+2
            line=s.read_until(size=1024)
            m=re.search(rb'M2_IP=([0-9.]+)',line)
            if m: return str(ipaddress.IPv4Address(m[1].decode()))
            if any(text in line for text in [b'Guru Meditation',b'assert failed',b'Rebooting',b'M2_LISTEN',b'M2 network initialization failed',b'M2 Wi-Fi setup required']):
                print('boot diagnostic:',re.findall(rb'Guru Meditation|assert failed|Rebooting|M2_LISTEN|M2 network initialization failed|M2 Wi-Fi setup required',line))
    raise TimeoutError('No M2 USB reply')


def exact(s,n):
    data=bytearray()
    while len(data)<n:
        block=s.recv(n-len(data))
        if not block: raise ConnectionError('Incomplete M2 record')
        data.extend(block)
    return bytes(data)


class Client:
    def __init__(self):
        key=secrets.token_bytes(32)
        self.ip=pair(key)
        if self.ip=='0.0.0.0': raise RuntimeError('Configure Wi-Fi on the device first')
        self.cipher=AESGCM(key)
        self.boot=None

    def call(self,op,body=b'',x=0,y=0, *,fail=False,truncate=False,wrong_key=False):
        if len(body)>12288: raise ValueError('12 KiB limit')
        start=time.monotonic()
        with socket.create_connection((self.ip,8792),timeout=10) as sock:
            nonce=exact(sock,11)
            cipher=AESGCM(secrets.token_bytes(32)) if wrong_key else self.cipher
            msg=cipher.encrypt(nonce+b'\0',struct.pack('!BHH',OPS.index(op),x,y)+body,None)
            sock.sendall(struct.pack('!I',len(msg))+(msg[:9] if truncate else msg))
            if truncate or wrong_key:
                sock.shutdown(socket.SHUT_WR)
                if sock.recv(1): raise RuntimeError('invalid message accepted')
                return
            def record(i):
                n,=struct.unpack('!I',exact(sock,4))
                if not 16<n<=16400: raise ValueError('record size')
                return cipher.decrypt(nonce+bytes([i]),exact(sock,n),None)
            fields=record(1).decode(errors='replace').split(' ',7)
            ok,n,boot,ram,block,psram,psblock=map(int,fields[:7])
            if self.boot is None: self.boot=boot
            if boot!=self.boot: raise RuntimeError('unexpected reboot')
            if bool(ok)==fail: raise RuntimeError(f'{op}: {fields[7]}')
            if n not in (0,720*720*2): raise RuntimeError('unexpected frame size')
            pixels=b''.join(record(2+i) for i in range((n+16383)//16384))
            if len(pixels)!=n: raise RuntimeError('truncated frame')
            return dict(op=op,ok=ok,detail=fields[7],ms=round((time.monotonic()-start)*1000),heap=[ram,block,psram,psblock]),pixels

    def command(self,op,*args,**kwargs):
        data,_=self.call(op,*args,**kwargs)
        print(data,flush=True)
        return data

    def snapshot(self,path):
        data,pixels=self.call('snapshot')
        image=Image.frombytes('RGB',(720,720),pixels,'raw','BGR;16')
        image.save(path)
        print(path,data['ms'],'ms',flush=True)
        return image


def regression(c):
    a,b=A.read_bytes(),B.read_bytes()
    out=ROOT/'m2-results';out.mkdir(exist_ok=True)
    c.command('reset')
    c.command('deploy',a)
    assert '37%' in c.command('click',x=180,y=510)['detail']
    first=c.snapshot(out/'a.png')
    assert '/     B' in c.command('deploy',b)['detail']
    assert '37%' in c.command('click',x=180,y=510)['detail']
    second=c.snapshot(out/'b.png')
    assert first.tobytes()!=second.tobytes()
    assert '--%' in c.command('click',x=390,y=510)['detail']
    c.command('deploy',b'invalid lua (((',fail=True)
    c.call('deploy',a,truncate=True)
    c.call('deploy',a,wrong_key=True)
    assert '/     B' in c.command('status')['detail']
    assert 'HOME' in c.command('click',x=590,y=510)['detail']
    assert '/     B' in c.command('open')['detail']
    rows=[]
    for i in range(30):
        data=c.command('deploy',a if i%2==0 else b)
        assert ('/     B' in data['detail'])==(i%2==1)
        assert data['ms']<5000
        rows.append(data)
        (out/'rounds.json').write_text(json.dumps(rows,indent=2))
    print('median/max ms',statistics.median(r['ms'] for r in rows),max(r['ms'] for r in rows))
    print('last five median minus first five median', [statistics.median(r['heap'][j] for r in rows[-5:])-statistics.median(r['heap'][j] for r in rows[:5]) for j in range(4)])
    c.command('click',x=180,y=510)
    c.snapshot(out/'final.png')


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('op',choices=OPS+('probe','test','watch'))
    p.add_argument('args',nargs='*')
    args=p.parse_args()
    if args.op=='probe':
        print('Wi-Fi ready' if pair()!='0.0.0.0' else 'USB ready, Wi-Fi offline')
        raise SystemExit
    c=Client()
    if args.op=='test': regression(c)
    elif args.op=='click': c.command('click',x=int(args.args[0]),y=int(args.args[1]))
    elif args.op=='snapshot': c.snapshot(args.args[0] if args.args else 'terminal.png')
    elif args.op in ('deploy','watch'):
        path=Path(args.args[0]) if args.args else B
        prev=None
        while True:
            script=path.read_bytes()
            if script!=prev:
                try: c.command('deploy',script)
                except RuntimeError as e:
                    if args.op!='watch': raise
                    print(e)
                prev=script
            if args.op!='watch': break
            time.sleep(.3)
    else: c.command(args.op)
