"""Explicitly opt into one synthetic TTS -> ASR round trip, never uses a microphone."""
from pathlib import Path
import resource
import sys
import time

if 'speech' not in sys.modules:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import speech


def main():
    if sys.argv[1:] != ['--live']:
        raise SystemExit('Pass --live for one synthetic cloud speech round trip')
    phrase = '你好世界'
    stage = 'tts'
    start = time.monotonic()
    try:
        audio = speech.synthesize(phrase)
        if not 0 < len(audio) <= speech.MAX_INPUT or len(audio) % 2 or not any(audio):
            raise speech.SpeechError('invalid_audio')
        print('tts pcm_bytes', len(audio), 'seconds', round(time.monotonic()-start, 2), flush=True)
        start = time.monotonic()
        stage = 'stt'
        result = speech.transcribe(audio)
        matched = ''.join(c for c in result if c.isalnum()) == phrase
        print('stt matched', matched, 'seconds', round(time.monotonic()-start, 2),
              'max_child_rss_kib', resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss, flush=True)
        return 0 if matched else 1
    except speech.SpeechError as exc:
        print(stage, str(exc), flush=True)
        return 1
    except Exception:
        print(stage, 'unavailable', flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
