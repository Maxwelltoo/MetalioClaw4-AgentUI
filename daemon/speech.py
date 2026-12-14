"""Synchronous Linux speech bridge. Run on a worker thread, never on the event loop."""
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import threading
import time
import wave

RATE = 16000
MAX_INPUT = 15 * RATE * 2
MAX_OUTPUT = 30 * RATE * 2
MAX_TEXT = 300
TIMEOUT = 45
_BIN = Path.home() / 'workspace/bin'
_PYTHON = '/usr/bin/python3'
_FFMPEG = '/usr/bin/ffmpeg'
_SLOT = threading.BoundedSemaphore(1)

# User-installed dependencies are available to the helper interpreter, not to
# the isolated daemon. The approved TTS wrapper initializes its own environment.
# ASR shares that initialization in its child only, without running TTS main().
_BOOT = '''import os, runpy, sys, resource, tempfile
tempfile.tempdir = os.getcwd()  # Never fall back to disk if /dev/shm fills up.
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
resource.setrlimit(resource.RLIMIT_FSIZE, (8388608, 8388608))
wrapper, script = sys.argv[1:3]
if wrapper != script:
    runpy.run_path(wrapper, run_name="speech_config")
sys.argv = sys.argv[2:]
runpy.run_path(script, run_name="__main__")
'''


class SpeechError(RuntimeError):
    """The message is an allowlisted code suitable for an untrusted client."""


def _run(argv, root, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise SpeechError('timeout')
    env = dict(PATH='/usr/bin:/bin', HOME=str(Path.home()), LANG='C.UTF-8',
               TMPDIR=str(root), TEMP=str(root), TMP=str(root), XDG_CACHE_HOME=str(root),
               OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', MKL_NUM_THREADS='1',
               NUMEXPR_NUM_THREADS='1', PYTHONDONTWRITEBYTECODE='1')
    if argv[0] == _PYTHON and os.environ.get('DASHSCOPE_API_KEY'):
        env['DASHSCOPE_API_KEY'] = os.environ['DASHSCOPE_API_KEY']
    proc = subprocess.Popen(argv, cwd=root, env=env, start_new_session=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, umask=0o077)
    try:
        status = proc.wait(timeout=remaining)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()
        raise SpeechError('timeout') from None
    if status:
        raise SpeechError('unavailable')


def _helper(name, *args):
    return [_PYTHON, '-B', '-P', '-c', _BOOT, _BIN / 'tts.py', _BIN / name, *args]


def _stt(root, deadline, pcm):
    source = root / 'input.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        stream.writeframes(pcm)
    _run(_helper('qwen_asr_stt.py', source, '--output_dir', root, '--language', 'zh'), root, deadline)
    with (root / 'transcript.txt').open('rb') as stream:
        raw = stream.read(4097)
    if len(raw) > 4096:
        raise SpeechError('too_long')
    text = ' '.join(raw.decode('utf-8').split())
    if not text or not text.isprintable():
        raise SpeechError('no_speech')
    return text


def _tts(root, deadline, text):
    source, audio, out = root / 'input.txt', root / 'voice.wav', root / 'voice.pcm'
    source.write_text(text, encoding='utf-8')
    _run(_helper('tts.py', source, audio, '--provider', 'qwen', '--model', 'qwen3-tts-flash',
                 '--voice', 'Cherry', '--format', 'wav'), root, deadline)
    # Decode slightly past the cap to distinguish overlong replies from exactly 30s.
    _run([_FFMPEG, '-nostdin', '-v', 'error', '-threads', '1', '-filter_threads', '1',
          '-protocol_whitelist', 'file', '-f', 'wav', '-i', audio, '-t', '30.1',
          '-ac', '1', '-ar', str(RATE), '-threads', '1', '-f', 's16le', out], root, deadline)
    with out.open('rb') as stream:
        pcm = stream.read(MAX_OUTPUT + 1)
    if len(pcm) > MAX_OUTPUT:
        raise SpeechError('too_long')
    if not pcm or len(pcm) % 2:
        raise SpeechError('invalid_audio')
    return pcm


def _call(fn, data):
    if not _SLOT.acquire(blocking=False):
        raise SpeechError('busy')
    try:
        with tempfile.TemporaryDirectory(prefix='metalio-speech-', dir='/dev/shm') as tmp:
            return fn(Path(tmp), time.monotonic() + TIMEOUT, data)
    except SpeechError as exc:
        code = str(exc)
    except Exception:
        code = 'unavailable'
    finally:
        _SLOT.release()
    # Outside the handler so no chained traceback contains paths, audio or credentials.
    raise SpeechError(code)


def transcribe(pcm: bytes) -> str:
    """Accept at most 15 s of raw 16 kHz mono PCM S16LE."""
    if type(pcm) is not bytes or not pcm or len(pcm) % 2:
        raise SpeechError('invalid_audio')
    if len(pcm) > MAX_INPUT:
        raise SpeechError('too_long')
    return _call(_stt, pcm)


def synthesize(text: str) -> bytes:
    """Accept up to 300 characters and return at most 30 s of raw PCM S16LE."""
    if type(text) is not str or not text.strip() or '\0' in text:
        raise SpeechError('invalid_text')
    if len(text) > MAX_TEXT:
        raise SpeechError('too_long')
    return _call(_tts, text.strip())
