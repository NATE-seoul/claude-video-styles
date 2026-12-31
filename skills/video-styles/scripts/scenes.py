# -*- coding: utf-8 -*-
"""찍은 영상 없이 글과 숫자만으로 세로 1080x1920 영상을 만든다.
쓰는 법: python run.py scenes 내용.json --style card-explainer|big-numbers|big-text --out 결과.mp4
내용.json을 쓰는 법은 스타일마다 SKILL.md에 있다."""
import argparse, json, os, shutil, subprocess, sys, time
import multiprocessing as mp
from pathlib import Path

HERE = Path(__file__).resolve().parent
FONTS = HERE.parent / 'assets' / 'fonts'
STYLES = ['card-explainer', 'big-numbers', 'big-text']
FPS = 30


def ffmpeg():
    p = shutil.which('ffmpeg')
    if p:
        return p
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def shoot(job):
    i, step, n, tmp, cfg, only = job
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport=dict(width=1080, height=1920))
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.goto((HERE / 's.html').as_uri())
        n = max(1, round(pg.evaluate('c=>setup(c)', cfg) * FPS))
        for k in ([int(t * FPS) for t in only] if only else range(i, n, step)):
            pg.evaluate('t=>render(t)', k / FPS)
            pg.screenshot(path=f'{tmp}/o{k:05d}.jpg', type='jpeg', quality=95)
        b.close()
        if errs:
            raise RuntimeError(errs[0])
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('spec', help='내용을 적은 json')
    ap.add_argument('--style', required=True, choices=STYLES)
    ap.add_argument('--out')
    ap.add_argument('--voice', help='읽은 목소리나 음악 파일. 있으면 영상에 넣는다')
    ap.add_argument('--still', help='이 시각(초)들의 그림만 뽑는다. 예: 1,3.5')
    a = ap.parse_args()
    f = Path(a.spec).expanduser().resolve()
    try:
        spec = json.loads(f.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError) as e:
        sys.exit(f'내용 파일을 읽지 못했습니다: {e}')
    out = Path(a.out).expanduser().resolve() if a.out else f.with_name(f'{f.stem}-{a.style}.mp4')
    tmp = out.parent / f'.styles-{out.stem}-{os.getpid()}'
    tmp.mkdir(parents=True, exist_ok=True)
    cfg = dict(style=a.style, spec=spec, fonts=FONTS.as_uri())
    t0 = time.time()
    try:
        if a.still:
            ts = [float(x) for x in a.still.split(',')]
            n = shoot((0, 1, 0, str(tmp), cfg, ts))
            for t in ts:
                q = out.with_name(f'{out.stem}-{t:g}.jpg')
                shutil.copy(tmp / f'o{int(t * FPS):05d}.jpg', q)
                print('한 장:', q, flush=True)
            print(f'전체 길이 {n / FPS:.1f}초', flush=True)
            return
        S = min(4, max(1, (os.cpu_count() or 4) // 3))
        with mp.get_context('spawn').Pool(S) as p:
            n = p.map(shoot, [(i, S, 0, str(tmp), cfg, None) for i in range(S)])[0]
        snd = ['-i', str(Path(a.voice).expanduser().resolve()), '-map', '0:v', '-map', '1:a', '-c:a', 'aac', '-b:a', '192k'] if a.voice else []
        subprocess.run([ffmpeg(), '-v', 'error', '-y', '-framerate', str(FPS), '-i', str(tmp / 'o%05d.jpg'), *snd, '-t', f'{n / FPS:.3f}', '-vf', 'scale=in_range=pc:out_range=tv,format=yuv420p',
                        '-c:v', 'libx264', '-crf', '17', '-preset', 'medium', '-colorspace', 'bt709', '-movflags', '+faststart', str(out)], check=True)
        print(f'완성: {out} ({n / FPS:.1f}초 영상, {time.time() - t0:.0f}초 걸림)', flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding='utf-8')
    main()
