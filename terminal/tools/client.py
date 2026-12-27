"""P4 paired LAN developer client. Secrets live in process memory only."""
import re, secrets, socket, struct, time, ipaddress
import serial
from serial.tools.list_ports import comports
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from PIL import Image

OPS = ('status','open','close','deploy','click','snapshot','reset','nas','install','drawer','power','logs','receiver','clock','peripherals','standby')


def pair(key=None, timeout=12, *, persist=False, control=None):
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
                s.write(b'\n'+((b'M2SAVE1:' if persist else b'M2PAIR1:')+key.hex().encode() if key else (control or b'M2IP?'))+b'\n')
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
    def __init__(self, credentials=None):
        import os
        if credentials is None and os.name=='nt':
            from wireless import load,store
            if store().is_file(): credentials=load()
        if credentials is None:
            key=secrets.token_bytes(32)
            self.ip=pair(key)
        else:
            self.ip,key=credentials
        if self.ip=='0.0.0.0': raise RuntimeError('Configure Wi-Fi on the device first')
        self.cipher=AESGCM(key)
        self.boot=None

    def call(self,op,body=b'',x=0,y=0, *,fail=False,truncate=False,wrong_key=False):
        if len(body)>(32768 if op=='install' else 12288): raise ValueError('request too large')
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

    def peripherals(self):
        """Raw TCA9555 levels. Counts reflect successful writes, not measured power."""
        data,_ = self.call('peripherals')
        values = list(map(int, data['detail'].split()))
        names = ('GPS_POWER','CAM_PWDN','PA','BT_POWER','RST_4G','PA_SWITCH')
        fields = ('target','written','readback','active_ms','transitions','write_failures')
        if len(values) != 38 or values[0] != 1:
            raise ValueError('unknown peripheral report')
        return dict(uptime_ms=values[1], pins={
            name: dict(zip(fields, values[2+6*i:8+6*i])) for i,name in enumerate(names)})

    def standby(self):
        """Read the authenticated standby history for this boot."""
        from standby import decode
        data, _ = self.call('standby')
        return decode(data['detail'], self.boot)

    def snapshot(self,path,*,system=False):
        data,pixels=self.call('snapshot',x=int(system))
        image=Image.frombytes('RGB',(720,720),pixels,'raw','BGR;16')
        image.save(path)
        print(path,data['ms'],'ms',flush=True)
        return image
