"""Prepare one bounded playback request without touching the device or saving media."""
import subprocess

import speech

MAX_TEXT = speech.MAX_TEXT
MAX_INPUT = 4 * 1024 * 1024
MAX_OUTPUT = speech.MAX_OUTPUT


def prepare(text=None, data=None) -> bytes:
    """Return 16 kHz mono S16LE PCM. Run off the event loop. Errors are safe codes."""
    if (text is None) == (data is None):
        raise ValueError('invalid_source')
    if text is not None:
        try:
            return speech.synthesize(text)
        except speech.SpeechError as exc:
            code = str(exc)
        raise ValueError(code)
    if type(data) is not bytes or not data:
        raise ValueError('invalid_audio')
    if len(data) > MAX_INPUT:
        raise ValueError('too_large')
    # No filenames, playlists or network protocols. Decode just past the maximum
    # to distinguish an exact 30-second file from a longer one without truncation.
    try:
        pcm = subprocess.run([
            '/usr/bin/ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-threads', '1',
            '-filter_threads', '1', '-protocol_whitelist', 'pipe',
            '-format_whitelist', 'wav,mp3,ogg,flac,aac,mov,matroska,webm',
            '-i', 'pipe:0', '-map', '0:a:0', '-t', '30.1', '-ac', '1',
            '-ar', str(speech.RATE), '-threads', '1', '-f', 's16le', 'pipe:1'],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=10, check=True, env={'LC_ALL': 'C'}).stdout
    except subprocess.TimeoutExpired:
        raise ValueError('timeout') from None
    except subprocess.CalledProcessError:
        raise ValueError('invalid_audio') from None
    except OSError:
        raise ValueError('unavailable') from None
    if len(pcm) > MAX_OUTPUT:
        raise ValueError('too_long')
    if not pcm or len(pcm) % 2:
        raise ValueError('invalid_audio')
    return pcm
