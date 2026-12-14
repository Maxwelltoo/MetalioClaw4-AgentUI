"""Run only in the temporary acceptance profile. No microphone or persistent history."""
from pathlib import Path
import os, sys, json, socket, time, secrets, re, sqlite3
sys.path.insert(0,str(Path.home()/'.local/lib/metalio'))
from metalio import configuration, AESGCM, PORT, read_exact
from voice_wire import seal, BLOCK
from inbox import exchange


def call(op,body):
    host,key=configuration();cipher=AESGCM(key)
    with socket.create_connection((host,PORT),3) as conn:
        def read(size): return read_exact(conn,size,time.monotonic()+55)
        aad=read(16);nonce=secrets.token_bytes(12)
        param=len(body).to_bytes(4,'big') if op==7 else body
        header=(bytes([1,op,255,0,2,208,2,208,len(param)])+param).ljust(144,b'\0')
        conn.sendall(nonce+cipher.encrypt(nonce,header,aad));aad+=nonce
        if op==7:
            for i in range(0,len(body),BLOCK):conn.sendall(seal(cipher,aad+b'U',i//BLOCK,body[i:i+BLOCK]))
        def chunk(i,n):
            packet=read(n+28)
            return cipher.decrypt(packet[:12],packet[12:],aad+b'R'+i.to_bytes(4,'big'))
        size=int.from_bytes(chunk(0,4),'big')
        if not 0<size<=960000: raise ValueError('length')
        return b''.join(chunk(i//BLOCK+1,min(BLOCK,size-i)) for i in range(0,size,BLOCK))


def main():
    path=Path(os.environ['XDG_RUNTIME_DIR'])/'metalio-codex/acceptance/test.db'
    if not path.is_file():raise RuntimeError('test profile only')
    db=sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)
    ref=json.loads(exchange(b'cli new -'))['ref']
    if not db.execute('SELECT 1 FROM sessions WHERE ref=?',(ref,)).fetchone():raise RuntimeError('profile')
    with db:
        db.executemany('INSERT INTO events(ref,kind,body) VALUES(?,?,?)',[(ref,'user','语音回环验证'),(ref,'agent','你好世界')])
        db.execute("UPDATE sessions SET state='end_turn' WHERE ref=?",(ref,))
    start=time.monotonic();pcm=call(8,ref.encode());mid=time.monotonic();text=call(7,pcm).decode()
    print('PCM bytes',len(pcm),'TTS',round(mid-start,2),'STT',round(time.monotonic()-mid,2))
    if re.sub(r'[^\w]','',text)!='你好世界':raise RuntimeError('mismatch')
    print('synthetic roundtrip passed')

if __name__=='__main__':
    if sys.argv[1:]!=['--live']: raise SystemExit('Use --live for two speech calls')
    try:main()
    except Exception as exc:raise SystemExit(type(exc).__name__)
