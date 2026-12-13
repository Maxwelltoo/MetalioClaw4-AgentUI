"""Destructive device test. Replaces the installed script with the clear-button example."""
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
A = ROOT / 'examples/nas/main.lua'
B = ROOT / 'examples/nas/clear.lua'

def regression(c):
    a,b=A.read_bytes(),B.read_bytes()
    out=ROOT/'results';out.mkdir(exist_ok=True)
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
