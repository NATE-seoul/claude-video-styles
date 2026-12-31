# -*- coding: utf-8 -*-
"""긴 대화 영상에서 고른 대목만 잘라 세로 1080x1920 영상으로 만든다. 말하는 얼굴을 따라가고 말에 맞춰 자막이 켜진다.
1) python run.py podcast listen 영상.mp4                  → 영상.words.json, 영상.txt(시각이 붙은 받아쓰기)
2) python run.py podcast cut 영상.mp4 --parts 62.4-81.0 --title "제목" --out 결과.mp4
"""
import argparse, json, os, shutil, subprocess, sys, time
import multiprocessing as mp
from pathlib import Path

HERE = Path(__file__).resolve().parent
FONTS = HERE.parent / 'assets' / 'fonts'
FPS = 30


def ffmpeg():
    p = shutil.which('ffmpeg')
    if p:
        return p
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def say(*a):
    print(*a, flush=True)


def listen(a):
    from faster_whisper import WhisperModel
    src = Path(a.video).expanduser().resolve()
    wav = src.with_suffix('.listen.wav')
    t0 = time.time()
    subprocess.run([ffmpeg(), '-v', 'error', '-y', '-i', str(src), '-vn', '-ac', '1', '-ar', '16000', str(wav)], check=True)
    try:
        m = WhisperModel(a.model, device='cpu', compute_type='int8', cpu_threads=max(2, (os.cpu_count() or 4) // 2))
        segs, info = m.transcribe(str(wav), language=a.lang, word_timestamps=True, vad_filter=True, condition_on_previous_text=False)
        words, lines, last = [], [], 0
        for s in segs:
            lines.append(f'[{s.start:7.1f} - {s.end:7.1f}] {s.text.strip()}')
            words += [dict(w=w.word.strip(), s=round(w.start, 3), e=round(w.end, 3)) for w in s.words or [] if w.word.strip()]
            if s.end - last > 300:
                last = s.end
                say(f'  받아쓰기 {s.end / 60:.0f}분 / {info.duration / 60:.0f}분 ({time.time() - t0:.0f}초 걸림)')
    finally:
        wav.unlink(missing_ok=True)
    src.with_suffix('.words.json').write_text(json.dumps(words, ensure_ascii=False), encoding='utf-8')
    src.with_suffix('.txt').write_text('\n'.join(lines), encoding='utf-8')
    say(f"완성: {src.with_suffix('.txt')} ({info.duration / 60:.1f}분 영상, {time.time() - t0:.0f}초 걸림)")


def looks(cv2, np, src, a, b):
    """a~b초를 0.2초마다 보고 [시작, 끝, 얼굴들]로 나눈다. 장면이 바뀌면 새로 나눈다."""
    c = cv2.VideoCapture(str(src))
    D = [cv2.CascadeClassifier(cv2.data.haarcascades + n) for n in ('haarcascade_frontalface_default.xml', 'haarcascade_frontalface_alt2.xml')]
    P = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_profileface.xml')
    shots, prev, t = [], None, a
    while t < b:
        c.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, f = c.read()
        if not ok:
            break
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        s = 640 / g.shape[1]
        g = cv2.equalizeHist(cv2.resize(g, None, fx=s, fy=s))
        th = cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2HSV), (48, 27), interpolation=cv2.INTER_AREA).astype(np.float32)
        cut = prev is None or np.abs(th - prev).mean() > 26
        prev = th
        fs = []
        for q in [r for d in D for r in d.detectMultiScale(g, 1.1, 6, minSize=(34, 34))] or list(P.detectMultiScale(g, 1.1, 5, minSize=(34, 34))):
            x, y, w, h = [v / s for v in q]
            if all(abs(x + w / 2 - p[0]) > .8 * w for p in fs):
                fs.append((x + w / 2, y + h / 2, h))
        if cut:
            shots.append([t, t, []])
        shots[-1][1] = t + .2
        shots[-1][2].append(fs)
        t += .2
    W, H = c.get(3), c.get(4)
    out = []
    for s0, s1, L in shots:
        groups = []                                      # 자주 보인 얼굴 자리만 남긴다
        for fs in L:
            for p in fs:
                for g in groups:
                    if abs(np.median([q[0] for q in g]) - p[0]) < .9 * p[2]:
                        g.append(p)
                        break
                else:
                    groups.append([p])
        groups = [tuple(np.median(np.array(g), 0)) for g in groups if len(g) >= max(1, .45 * len(L))]
        groups = sorted(sorted(groups, key=lambda g: -g[2])[:2])
        if len(groups) == 2 and (abs(groups[0][0] - groups[1][0]) < H * .45 or min(g[2] for g in groups) < .55 * max(g[2] for g in groups)):
            groups = [max(groups, key=lambda g: g[2])]
        out.append([s0, s1, groups])
    # 얼굴을 못 찾은 짧은 조각은 앞 조각의 자리를 쓴다
    for i, o in enumerate(out):
        if not o[2] and i:
            o[2] = out[i - 1][2] if len(out[i - 1][2]) == 1 else []
    return out, int(W), int(H)


def box(face, W, H, ar):
    """얼굴이 위에서 40% 자리에 오게 가로세로 비율 ar(너비/높이)로 자른다."""
    full = min(H, W / ar)
    if face is None:
        ch, cx, cy = full, W / 2, H * .4
    else:
        ch, (cx, cy) = min(full, max(face[2] * 3.4, full * .62)), face[:2]
    cw = ch * ar
    x, y = min(max(cx - cw / 2, 0), W - cw), min(max(cy - ch * .40, 0), H - ch)
    return [int(v) for v in (x, y, cw, ch)]


def crops(job):
    src, a, n, off, shots, W, H, tmp = job
    import cv2, numpy as np
    p = subprocess.Popen([ffmpeg(), '-v', 'error', '-ss', f'{a:.3f}', '-i', src, '-vf', f'fps={FPS}', '-frames:v', str(n), '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-'], stdout=subprocess.PIPE)
    last = None
    for k in range(n):
        d = p.stdout.read(W * H * 3)
        if len(d) == W * H * 3:
            last = np.frombuffer(d, np.uint8).reshape(H, W, 3)
        if last is None:
            break
        t = a + k / FPS
        S = next((s for s in shots if s[0] <= t < s[1]), shots[-1])
        if len(S[2]) == 2:
            ims = [(box(f, W, H, 1080 / 960), 960) for f in S[2]]
        else:
            ims = [(box(S[2][0] if S[2] else None, W, H, 9 / 16), 1920)]
        o = np.vstack([cv2.resize(last[y:y + h, x:x + w], (1080, hh), interpolation=cv2.INTER_LANCZOS4 if h < hh else cv2.INTER_AREA) for (x, y, w, h), hh in ims])
        if len(ims) == 2:
            o[955:965] = 12
        cv2.imencode('.jpg', o, [1, 94])[1].tofile(f'{tmp}/b{off + k}.jpg')
    p.stdout.close()
    p.wait()


def shoot(job):
    i, step, n, tmp, cfg = job
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport=dict(width=1080, height=1920))
        pg.goto((Path(tmp) / 'page.html').as_uri())
        pg.evaluate('c=>setup(c)', cfg)
        for k in range(i, n, step):
            pg.evaluate('k=>render(k)', k)
            pg.screenshot(path=f'{tmp}/o{k:05d}.jpg', type='jpeg', quality=95)
        b.close()


def cut(a):
    import cv2, numpy as np
    src = Path(a.video).expanduser().resolve()
    wf = Path(a.words).resolve() if a.words else src.with_suffix('.words.json')
    if not wf.exists():
        sys.exit('받아쓰기 파일이 없습니다. 먼저 podcast listen을 돌려 주세요: ' + str(wf))
    words = json.loads(wf.read_text(encoding='utf-8'))
    fix = dict(x.split('=', 1) for x in a.fix.split('|') if '=' in x) if a.fix else {}
    parts = [tuple(float(v) for v in p.split('-')) for p in a.parts.split(',')]
    out = Path(a.out).expanduser().resolve() if a.out else src.with_name(src.stem + '-clip.mp4')
    tmp = out.parent / f'.styles-{out.stem}-{os.getpid()}'
    tmp.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    try:
        caps, jobs, off = [], [], 0
        for p0, p1 in parts:
            # 말이 잘리지 않게 고른 시각을 낱말 경계에 맞춘다
            ws = [w for w in words if w['e'] > p0 + .05 and w['s'] < p1 - .05]
            if not ws:
                sys.exit(f'{p0}~{p1}초에 말이 없습니다.')
            s, e = max(0, ws[0]['s'] - .12), ws[-1]['e'] + .22
            nx = next((w['s'] for w in words if w['s'] >= ws[-1]['e'] - .001 and w is not ws[-1]), e)
            e = max(ws[-1]['e'] + .02, min(e, nx - .02))
            n = int((e - s) * FPS)
            shots, W, H = looks(cv2, np, src, s, e)
            if not shots:
                sys.exit('영상을 읽지 못했습니다.')
            if a.faces:                                  # 얼굴 자리를 직접 받으면 그대로 쓴다
                fs = sorted((float(x) * W, float(y) * H, float(h) * H) for x, y, h in (f.split(',') for f in a.faces.split('|')))[:2]
                shots = [[s, e, fs]]
            say(f'{s:.1f}~{e:.1f}초: 장면 {len(shots)}개, 얼굴 ' + ' '.join(str(len(x[2])) for x in shots))
            jobs.append((str(src), s, n, off, shots, W, H, str(tmp)))
            caps += [dict(w=fix.get(w['w'], w['w']), s=w['s'] - s + off / FPS, e=min(w['e'] - s + off / FPS, (off + n) / FPS)) for w in ws]
            off += n
        for j in jobs:
            crops(j)
        shutil.copy(HERE / 'p.html', tmp / 'page.html')
        cfg = dict(words=caps, title=a.title or '', accent=a.accent, split=all(len(x[2]) == 2 for j in jobs for x in j[4]), fonts=FONTS.as_uri(), n=off, fps=FPS)
        S = min(4, max(1, (os.cpu_count() or 4) // 3))
        with mp.get_context('spawn').Pool(S) as p:
            p.map(shoot, [(i, S, off, str(tmp), cfg) for i in range(S)])
        inp, fl = [], ''
        for i, j in enumerate(jobs):
            d = j[2] / FPS
            inp += ['-ss', f'{j[1]:.3f}', '-t', f'{d:.3f}', '-i', str(src)]
            fl += f'[{i + 1}:a]aresample=48000,apad,atrim=0:{d:.4f},afade=t=in:d=0.02,afade=t=out:st={d - .03:.3f}:d=0.03[a{i}];'
        fl += ''.join(f'[a{i}]' for i in range(len(jobs))) + f'concat=n={len(jobs)}:v=0:a=1,loudnorm=I=-15:TP=-1.5,aresample=48000[a]'
        subprocess.run([ffmpeg(), '-v', 'error', '-y', '-framerate', str(FPS), '-i', str(tmp / 'o%05d.jpg'), *inp, '-filter_complex', fl, '-map', '0:v', '-map', '[a]', '-vf', 'scale=in_range=pc:out_range=tv,format=yuv420p',
                        '-c:v', 'libx264', '-crf', '18', '-preset', 'medium', '-colorspace', 'bt709', '-c:a', 'aac', '-b:a', '192k', '-t', f'{off / FPS:.3f}', '-movflags', '+faststart', str(out)], check=True)
        say(f'완성: {out} ({off / FPS:.1f}초 영상, {time.time() - t0:.0f}초 걸림)')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest='do', required=True)
    l = sp.add_parser('listen')
    l.add_argument('video')
    l.add_argument('--model', default='large-v3-turbo')
    l.add_argument('--lang', default='ko', help='영어면 en')
    c = sp.add_parser('cut')
    c.add_argument('video')
    c.add_argument('--parts', required=True, help='자를 구간(초). 여러 개면 쉼표로: 62.4-81.0,95-103')
    c.add_argument('--title', help='위에 띄울 제목. *별표*로 감싼 말은 색 글자')
    c.add_argument('--words')
    c.add_argument('--fix', help='잘못 받아쓴 낱말 고치기: "틀린말=맞는말|틀린말=맞는말"')
    c.add_argument('--accent', default='#ffe14a')
    c.add_argument('--faces', help='얼굴을 못 찾을 때 직접 적는 자리: "가로,세로,얼굴높이"를 0~1로, 두 사람이면 |로 나눈다. 예: 0.25,0.35,0.3|0.75,0.5,0.4')
    c.add_argument('--out')
    a = ap.parse_args()
    listen(a) if a.do == 'listen' else cut(a)


if __name__ == '__main__':
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding='utf-8')
    main()
