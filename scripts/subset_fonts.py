"""Copy compressed glyphs verbatim into a sparse LVGL v9 subset (no re-rasterization)."""
import re
import sys
from pathlib import Path


def subset(source, target, corpus):
    text = source.read_text(encoding='utf8')
    if '.kern_dsc = NULL' not in text:
        raise ValueError('Cannot subset kerning pairs')
    glyphs = list(re.finditer(r'/\* U\+([0-9a-fA-F]+)[^\n]*\*/', text))
    descriptors = re.findall(r'\{\.bitmap_index = (\d+)(,[^}]*\})', text)
    codes = [int(m[1], 16) for m in glyphs]
    if sorted(set(codes)) != codes or len(descriptors) != len(codes) + 1:
        raise ValueError('Unexpected glyph order or descriptors')
    end = text.index('};', glyphs[-1].end())
    kept, data, desc = [], [], ['{.bitmap_index = 0' + descriptors[0][1]]
    size = 0
    for i, (m, code) in enumerate(zip(glyphs, codes)):
        if code not in corpus:
            continue
        start = m.end()
        stop = glyphs[i+1].start() if i+1 < len(glyphs) else end
        payload = text[start:stop].strip().rstrip(',')
        count = len(re.findall(r'0x[0-9a-fA-F]+', payload))
        if i+2 < len(descriptors) and int(descriptors[i+2][0])-int(descriptors[i+1][0]) != count:
            raise ValueError(f'Bitmap span mismatch at {code:x}')
        kept.append(code)
        if payload:
            data.append(payload)
        desc.append('{.bitmap_index = %d' % size + descriptors[i+1][1])
        size += count
    assert set(range(32,127)).issubset(kept) and kept[-1]-kept[0] < 65535
    suffix = text[text.index('#if LVGL_VERSION_MAJOR == 8', end):]
    suffix = re.sub(r'\.cmap_num = \d+,', '.cmap_num = 1,', suffix)
    result = text[:glyphs[0].start()] + ',\n'.join(data) + '\n};\n'
    result += 'static const lv_font_fmt_txt_glyph_dsc_t glyph_dsc[] = {\n' + ',\n'.join(desc) + '\n};\n'
    result += 'static const uint16_t chars[] = {' + ','.join(str(c-kept[0]) for c in kept) + '};\n'
    result += ('static const lv_font_fmt_txt_cmap_t cmaps[] = {{.range_start=%d, .range_length=%d, '
               '.glyph_id_start=1, .unicode_list=chars, .glyph_id_ofs_list=NULL, .list_length=%d, '
               '.type=LV_FONT_FMT_TXT_CMAP_SPARSE_TINY}};\n' % (kept[0], kept[-1]-kept[0]+1, len(kept)))
    result += suffix
    if not target.exists() or target.read_text(encoding='utf8') != result:
        target.write_text(result, encoding='utf8')
    print(source.name, len(kept), 'of', len(codes), 'bitmap bytes', size)


if __name__ == '__main__':
    source, target = map(Path, sys.argv[1:3])
    corpus = set(range(32,127)) | set(map(ord,'年月日星期一二三四五六周上午下午°：，。！？、…'))
    for path in map(Path,sys.argv[3:]):
        for literal in re.findall(r'"([^"\n]*)"', path.read_text(encoding='utf8',errors='ignore')):
            corpus.update(map(ord,literal))
    subset(source,target,corpus)
