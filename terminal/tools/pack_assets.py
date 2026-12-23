"""Pack one application's assets/*.png as a validated MA2 palette/RLE section."""
import argparse
from itertools import groupby
from pathlib import Path
import re
import struct

MAX_PACKAGE = 32768
MAX_SCRIPT = MAX_PACKAGE - 104
MAX_ASSETS = 12288


def pack_icon(path):
    from PIL import Image
    if path.is_symlink() or not path.is_file() or not re.fullmatch('[a-z][a-z0-9_-]{0,23}', path.stem):
        raise ValueError(f'invalid asset name: {path.name}')
    with Image.open(path, formats=['PNG']) as source:
        w, h = source.size
        if not (1 <= w <= 192 and 1 <= h <= 192) or getattr(source, 'is_animated', False):
            raise ValueError(f'expected static PNG up to 192x192: {path.name}')
        image = source.convert('RGBA')
    # Ignore RGB in fully transparent source pixels. Keep an exact transparent
    # swatch when quantizing so shadows do not become a rectangular matte.
    rgba = image.tobytes()
    visible = [rgba[i:i+4] for i in range(0, len(rgba), 4) if rgba[i+3]]
    clear = len(visible) != w*h
    if len(set(visible)) > 16-clear:
        strip = Image.frombytes('RGBA', (len(visible), 1), b''.join(visible))
        strip = strip.quantize(colors=16-clear, method=Image.Quantize.FASTOCTREE,
                               dither=Image.Dither.NONE).convert('RGBA').tobytes()
        visible = [strip[i:i+4] for i in range(0, len(strip), 4)]
    palette = {b'\0'*4: 0} if clear else {}
    colors = iter(visible)
    indices = [palette.setdefault(next(colors), len(palette)) if alpha else 0 for alpha in rgba[3::4]]
    runs = bytearray()
    for index, group in groupby(indices):
        remaining = sum(1 for _ in group)
        while remaining:
            n = min(271, remaining)
            runs.append((min(15, n-1) << 4) | index)
            if n >= 16:
                runs.append(n-16)
            remaining -= n
    name = path.stem.encode('ascii')
    return (struct.pack('<BBBBH', len(name), w, h, len(palette), len(runs)) + name +
            b''.join(bytes((b, g, r, a)) for r, g, b, a in palette) + runs)


def pack_assets(folder):
    root = folder/'assets'
    if root.is_symlink():
        raise ValueError('expected private assets directory')
    if not root.exists():
        return b''
    icons = sorted((p for p in root.iterdir() if p.suffix.lower() == '.png'), key=lambda p: p.stem)
    if len({p.stem for p in icons}) != len(icons):
        raise ValueError('duplicate asset name')
    if not icons:
        return b''
    if len(icons) > 16:
        raise ValueError('at most 16 PNG assets per app')
    out = b'MA2' + bytes([len(icons)]) + b''.join(pack_icon(p) for p in icons)
    if len(out) > MAX_ASSETS:
        raise ValueError(f'asset section {len(out)} exceeds {MAX_ASSETS} bytes')
    return out


def body(folder, script, metadata=b''):
    if not 0 < len(script) <= MAX_SCRIPT or b'\0' in script:
        raise ValueError('invalid app body')
    script.decode('utf-8')
    if metadata and (not metadata.startswith(b'M2\x02\x00') or len(metadata) > 400):
        raise ValueError('invalid package metadata')
    assets = pack_assets(folder)
    data = metadata + script + (b'\0' + assets if assets else b'')
    if 104 + len(data) > MAX_PACKAGE:
        raise ValueError(f'package {104+len(data)} exceeds {MAX_PACKAGE} bytes')
    return data


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('folder', type=Path)
    ap.add_argument('output', type=Path, nargs='?', help='raw asset section for native tests')
    args = ap.parse_args()
    script = (args.folder/'main.lua').read_bytes()
    payload = body(args.folder, script)
    assets = payload.partition(b'\0')[2]
    print(f'{args.folder.name}: script={len(script)} assets={len(assets)} package={104+len(payload)}/{MAX_PACKAGE}')
    if args.output is not None:
        args.output.write_bytes(assets)
