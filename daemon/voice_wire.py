"""One authenticated half-duplex speech transaction per device connection."""
import json
import re
import secrets
import threading
import time

BLOCK=4096
LIMIT=threading.BoundedSemaphore(1)


def seal(cipher, aad, index, data):
    nonce=secrets.token_bytes(12)
    return nonce+cipher.encrypt(nonce,data,aad+index.to_bytes(4,'big'))


def receive(conn, cipher, aad, size, read):
    deadline=time.monotonic()+12
    data=bytearray()
    while len(data)<size:
        packet=read(conn,min(BLOCK,size-len(data))+28,deadline)
        data.extend(cipher.decrypt(packet[:12],packet[12:],aad+(len(data)//BLOCK).to_bytes(4,'big')))
    return bytes(data)


def speak(ref):
    from inbox import exchange
    from speech import synthesize
    if not re.fullmatch(b'[0-9a-f]{12}',ref): raise ValueError('ref')
    msg=json.loads(exchange(b'cli speak '+ref))['text']
    return synthesize(msg)


def handle(conn,cipher,request,aad,read):
    op=request[1]
    if request[0]!=1 or op not in (7,8) or any(request[21:]): raise ValueError('voice header')
    if not LIMIT.acquire(blocking=False):
        conn.sendall(seal(cipher,aad+b'R',0,bytes(4)));return
    try:
        try:
            if op==7:
                size=int.from_bytes(request[9:13],'big')
                if request[8]!=4 or any(request[13:21]) or size%2 or not 3200<=size<=480000: raise ValueError('duration')
                from speech import transcribe
                pcm=receive(conn,cipher,aad+b'U',size,read)
                result=' '.join(transcribe(pcm).split())
                if len(result)>256: raise ValueError('transcript too long')
                payload=result.encode()
            else:
                if request[8]!=12: raise ValueError('reference')
                payload=speak(request[9:21])
                if len(payload)>960000 or len(payload)%2: raise ValueError('audio length')
        except Exception:
            payload=b''
        conn.settimeout(5)
        conn.sendall(seal(cipher,aad+b'R',0,len(payload).to_bytes(4,'big')))
        for offset in range(0,len(payload),BLOCK):
            conn.sendall(seal(cipher,aad+b'R',1+offset//BLOCK,payload[offset:offset+BLOCK]))
    finally: LIMIT.release()
