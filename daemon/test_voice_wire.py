import socket, sys, threading, time, unittest
from unittest.mock import Mock, patch
from metalio import Service, read_exact
from voice_wire import seal


class VoiceWire(unittest.TestCase):
    def roundtrip(self, op, source, corrupt=False):
        s=Service(bytes(32));a,b=socket.socketpair()
        self.addCleanup(a.close);self.addCleanup(b.close)
        worker=threading.Thread(target=s.tcp,args=(a,));worker.start()
        def read(n): return read_exact(b,n,time.monotonic()+3)
        challenge=read(16);nonce=bytes(12)
        header=(len(source).to_bytes(4,'big') if op==7 else source)
        req=(bytes([1,op,255,0,2,208,2,208,len(header)])+header).ljust(144,b'\0')
        b.sendall(nonce+s.cipher.encrypt(nonce,req,challenge));aad=challenge+nonce
        if op==7:
            for i in range(0,len(source),4096):
                b.sendall(seal(s.cipher,aad+b'U',i//4096+int(corrupt),source[i:i+4096]))
        def get(index,n):
            packet=read(n+28)
            return s.cipher.decrypt(packet[:12],packet[12:],aad+b'R'+index.to_bytes(4,'big'))
        size=int.from_bytes(get(0,4),'big')
        reply=b''.join(get(1+i//4096,min(4096,size-i)) for i in range(0,size,4096))
        worker.join(2);self.assertFalse(worker.is_alive());return reply

    def test_stt(self):
        pcm=bytes(12346);fake=Mock();fake.transcribe.return_value='你好\n世界'
        with patch.dict(sys.modules,speech=fake):
            self.assertEqual(self.roundtrip(7,pcm),'你好 世界'.encode())
            self.assertEqual(self.roundtrip(7,pcm,True),b'')
            self.assertEqual(self.roundtrip(7,bytes(3198)),b'')
            fake.transcribe.assert_called_once_with(pcm)

    def test_tts(self):
        pcm=bytes(8250);fake=Mock();fake.synthesize.return_value=pcm
        with patch.dict(sys.modules,speech=fake),patch('inbox.exchange',return_value=b'{"text":"hello"}'):
            self.assertEqual(self.roundtrip(8,b'123456abcdef'),pcm)
            self.assertEqual(self.roundtrip(8,b'123456abcde?'),b'')
            fake.synthesize.assert_called_once_with('hello')
