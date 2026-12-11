import re
from pathlib import Path

def parse_ts(h, mi, s, ms):
    return int(h)*3600+int(mi)*60+int(s)+int(ms.ljust(3,'0')[:3])/1000.0

def cues(path):
    raw = Path(path).read_text(encoding='utf-8', errors='replace')
    out = []
    time_re = re.compile(r'(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})')
    for block in re.split(r'\n\s*\n', raw.strip()):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        tline = next((ln for ln in lines if '-->' in ln), None)
        if not tline: continue
        m = time_re.search(tline)
        if not m: continue
        start = parse_ts(*m.groups()[:4])
        end = parse_ts(*m.groups()[4:])
        body = ' '.join(ln for ln in lines if '-->' not in ln and not re.fullmatch(r'\d+', ln))
        out.append((start, end, body))
    return out

for name, path in [('A','data/raw/_staging/HtSuA80QTyo.srt'),('B','data/raw/_staging/-FHm2pQmiSM.srt')]:
    cs = cues(path)
    aud = [(s,e,b) for s,e,b in cs if b.upper().startswith('AUDIENCE:')]
    print(name, 'total_aud', len(aud))
    if aud:
        print('  first_aud', aud[0][0], aud[0][2][:80])
        print('  last_aud', aud[-1][0])
    for window in [(0,600),(600,1200),(1200,1800),(1800,2400)]:
        w = [x for x in aud if window[0] <= x[0] < window[1]]
        qs = [x for x in cs if window[0] <= x[0] < window[1] and '?' in x[2]]
        print(f'  window {window}: audience={len(w)} qmarks={len(qs)}')
