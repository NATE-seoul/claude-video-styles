# -*- coding: utf-8 -*-
"""말하는 사람 영상 하나에 스타일 하나를 입혀 세로 1080x1920 mp4로 뽑는다.
쓰는 법: python run.py footage 영상.mp4 --effect neon-text --word WATCH
"""
import argparse, json, math, os, shutil, subprocess, sys, time, urllib.request
import multiprocessing as mp
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FONTS = ROOT / 'assets' / 'fonts'
MODEL = Path(os.environ.get('STYLES_HOME') or Path.home() / '.cache' / 'video-styles') / 'u2net_human_seg.onnx'
MODEL_URL = 'https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net_human_seg.onnx'
NAMES = ['neon-text', 'glass-cards', 'photo-orbit', 'red-timeline', 'split-board', 'checklist-card']
NEED = {'glass-cards': 'bg', 'photo-orbit': 'bmc', 'red-timeline': 'brc', 'split-board': 'b', 'neon-text': 'bw', 'checklist-card': 'bk'}
# 유리 카드 자리(608x1080 기준: x, y, 너비, 높이, 모서리). 화면 그리는 v.html에도 이 값을 그대로 넘긴다
GLASS = [(28, 664, 272, 262, 40), (314, 664, 266, 124, 36), (314, 802, 266, 124, 36), (94, 944, 420, 84, 42)]
CHECK = (54, 676, 500, 316, 40)
W, H = 1216, 2160          # 재질을 계산하는 크기
FPS = 30


def ffmpeg():
    p = shutil.which('ffmpeg')
    if p:
        return p
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def say(*a):
    print(*a, flush=True)


# ---------- 1. 영상 읽기, 얼굴 찾기, 가로 화면으로 자르기 ----------
def faces_in(cv2, img):
    out = []
    g = cv2.equalizeHist(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    s = 480 / max(g.shape)
    g = cv2.resize(g, None, fx=s, fy=s)
    for n in ('haarcascade_frontalface_default.xml', 'haarcascade_frontalface_alt2.xml'):
        d = cv2.CascadeClassifier(cv2.data.haarcascades + n)
        r = d.detectMultiScale(g, 1.08, 6, minSize=(28, 28))
        out += [tuple(v / s for v in q) for q in r]
    return max(out, key=lambda q: q[2] * q[3]) if out else None


def framing(src, start, length):
    """얼굴이 가로 가운데로 오게 9:16으로 자를 자리를 정한다. 돌려주는 값은 원본 픽셀 (x, y, w, h)와 얼굴 자리."""
    import cv2, numpy as np
    c = cv2.VideoCapture(str(src))
    fps = c.get(cv2.CAP_PROP_FPS) or 30
    n = int(c.get(cv2.CAP_PROP_FRAME_COUNT))
    dur = n / fps
    end = min(dur, start + length) if length else dur
    fs, size = [], None
    for t in np.linspace(start, max(start, end - .1), 12):
        c.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, f = c.read()
        if not ok:
            continue
        size = f.shape[1], f.shape[0]
        q = faces_in(cv2, f)
        if q:
            fs.append(q)
    if size is None:
        sys.exit('영상을 읽지 못했습니다: ' + str(src))
    vw, vh = size
    full = min(vw, vh * 9 / 16)
    if len(fs) >= 3:
        x, y, w, h = np.median(np.array(fs), 0)
        cx, cy, fh = x + w / 2, y + h / 2, h * 1.12
        cw = min(full, 2 * min(cx, vw - cx))           # 얼굴을 가운데에 두고 남는 가장 넓은 폭
        cw = max(cw, full * .8)                       # 너무 당기지 않는다
        ch = cw * 16 / 9
        # 머리 위에 여백을 조금 두고, 화면이 남으면 아래를 더 보여 준다
        top = cy - max(.34 * ch, .95 * fh)
        found = True
    else:
        cx, cy, fh, cw = vw / 2, vh * .36, vh * .3, full
        ch = cw * 16 / 9
        top = (vh - ch) * .25
        found = False
    left = min(max(cx - cw / 2, 0), vw - cw)
    top = min(max(top, 0), vh - ch)
    return dict(crop=[left, top, cw, ch], face=[(cx - left) / cw, (cy - top) / ch, fh / ch], found=found,
                size=[vw, vh], start=start, length=end - start, dur=dur)


def read_frames(src, info, a, b, w=720, h=1280):
    """잘라 낸 화면의 a~b 프레임(초당 30장으로 맞춘 번호)을 rgb로 읽는다."""
    import numpy as np
    x, y, cw, ch = [int(round(v)) for v in info['crop']]
    vf = f'fps={FPS},crop={cw}:{ch}:{x}:{y},scale={w}:{h}:flags=lanczos,format=rgb24'
    r = subprocess.run([ffmpeg(), '-v', 'error', '-ss', f"{info['start'] + a / FPS:.4f}", '-i', str(src), '-vf', vf,
                        '-frames:v', str(b - a), '-f', 'rawvideo', '-'], capture_output=True)
    f = np.frombuffer(r.stdout, np.uint8)
    return f[:len(f) // (w * h * 3) * (w * h * 3)].reshape(-1, h, w, 3)


# ---------- 2. 사람만 오려 내기 ----------
def get_model():
    if MODEL.exists() and MODEL.stat().st_size > 100_000_000:
        return
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    say('사람 오려 내는 모델을 받습니다(약 170MB, 처음 한 번만).')
    tmp = MODEL.with_suffix('.part')
    urllib.request.urlretrieve(MODEL_URL, tmp)
    tmp.replace(MODEL)


def matte(src, info, n, out, only=None):
    """프레임마다 사람 자리(0~255)를 320x320으로 구해 .npy 한 장에 모은다."""
    import numpy as np, onnxruntime as ort, cv2
    get_model()
    so = ort.SessionOptions()
    so.log_severity_level = 3
    s = ort.InferenceSession(str(MODEL), so, providers=['CPUExecutionProvider'])
    name = s.get_inputs()[0].name
    mean, std = np.array([.485, .456, .406], np.float32), np.array([.229, .224, .225], np.float32)
    A = np.zeros((n, 320, 320), np.float32)
    if only:
        for k in only:
            A[k] = 0
    for a in range(0, n, 60):
        for i, f in enumerate(read_frames(src, info, a, min(n, a + 60), 360, 640)):
            if only and a + i not in only:
                continue
            x = cv2.resize(f, (320, 320), interpolation=cv2.INTER_AREA).astype(np.float32)
            x = (x / max(x.max(), 1) - mean) / std
            p = s.run(None, {name: x.transpose(2, 0, 1)[None]})[0][0, 0]
            A[a + i] = (p - p.min()) / (p.max() - p.min() + 1e-6)
        if not only:
            say(f'  사람 오려 내기 {min(n, a + 60)}/{n}')
    if only:
        np.save(out, (A * 255).astype(np.uint8))
        return
    # 앞뒤 프레임과 섞어 테두리 떨림을 줄인다
    B = A * .5 + np.concatenate([A[:1], A[:-1]]) * .25 + np.concatenate([A[1:], A[-1:]]) * .25
    np.save(out, (B * 255).astype(np.uint8))


# ---------- 3. 재질 만들기 ----------
class Mat:
    def __init__(self, text, face):
        import numpy as np, cv2
        self.np, self.cv = np, cv2
        def G(a, s):                                   # 크게 흐릴 때는 줄여서 계산한다(결과는 거의 같고 훨씬 빠르다)
            d = 4 if s >= 24 else 2 if s >= 6 else 1
            if d == 1:
                return cv2.GaussianBlur(a, (0, 0), s)
            h, w = a.shape[:2]
            q = cv2.GaussianBlur(cv2.resize(a, (w // d, h // d), interpolation=cv2.INTER_AREA), (0, 0), s / d)
            return cv2.resize(q, (w, h), interpolation=cv2.INTER_LINEAR)
        self.G = G
        self.yy, self.xx = np.mgrid[0:H, 0:W].astype(np.float32)
        self.noise = self.G(np.random.default_rng(7).normal(0, 1, (H, W)).astype(np.float32), .8)[..., None]
        self.vig = 1 - .34 * np.clip((((self.xx / W - .5) / .72) ** 2 + ((self.yy / H - .48) / .80) ** 2), 0, 1)[..., None]
        self.text, self.face = text, face
        self.cache = {}

    lum = lambda s, a: a @ s.np.array([.2126, .7152, .0722], s.np.float32)
    lin = lambda s, a: s.np.clip(a, 0, None) ** 2.2
    srgb = lambda s, a: s.np.clip(a, 0, None) ** (1 / 2.2)
    grain = lambda s, a, k=.011: a + s.noise * k * 1.7

    def base(self, f, al):
        """원본 프레임 → 선명하게, 사람 테두리 다듬기, 뒤 배경은 살짝 흐리고 어둡게."""
        np, cv2, G = self.np, self.cv, self.G
        im = f.astype(np.float32) / 255
        if al is None:
            im = np.clip(cv2.resize(im, (W, H), interpolation=cv2.INTER_LANCZOS4), 0, 1)
            im = np.clip(im + (im - G(im, 2.2)) * .35, 0, 1)
            im = im + (im * im * (3 - 2 * im) - im) * .35
            return None, None, None, np.clip(im * self.vig, 0, 1)
        # 원본 그림을 보고 머리카락 테두리를 맞춘다(guided filter)
        p = cv2.resize(al, (720, 1280), interpolation=cv2.INTER_CUBIC).astype(np.float32) / 255
        g = self.lum(im)
        box = lambda a: cv2.boxFilter(a, -1, (17, 17))
        mg, mp_ = box(g), box(p)
        k = (box(g * p) - mg * mp_) / (box(g * g) - mg * mg + 1.5e-3)
        p = np.clip(box(k) * g + box(mp_ - k * mg), 0, 1)
        im = np.clip(cv2.resize(im, (W, H), interpolation=cv2.INTER_LANCZOS4), 0, 1)
        im = np.clip(im + (im - G(im, 2.2)) * .35, 0, 1)
        m = G(cv2.resize(p, (W, H), interpolation=cv2.INTER_CUBIC), 2.0)
        m = np.clip((m - .40) / .5, 0, 1)
        m = m * m * (3 - 2 * m)
        K = np.ones((3, 3))
        wide_m = cv2.dilate(m, K, iterations=16)
        inv = 1 - np.clip(G(wide_m, 3) * 1.3, 0, 1)[..., None]
        a, b = im * inv, inv[..., 0]
        bg = (G(a, 8) + G(a, 40) * .02 + G(a, 160) * 1e-4) / (G(b, 8) + G(b, 40) * .02 + G(b, 160) * 1e-4 + 1e-7)[..., None]
        core = (G(m, 1) > .97).astype(np.float32)
        wide = G(im * core[..., None], 7) / (G(core, 7)[..., None] + 1e-3)
        e = np.clip((m - .1) / .9, 0, 1)[..., None]
        fg = im * e + wide * (1 - e)                    # 테두리에 묻은 배경 색 걷기
        c = lambda a, k: a + (a * a * (3 - 2 * a) - a) * k
        bg = c(np.clip(bg, 0, 1), .45) * np.array([1.0, .97, .94], np.float32) * .90 * self.vig
        fg = c(np.clip(fg, 0, 1), .32) * np.array([1.01, 1.0, .98], np.float32) * (.94 + .06 * self.vig)
        m3 = m[..., None]
        bg, fg = np.clip(bg, 0, 1), np.clip(fg, 0, 1)
        return bg, fg, m, bg * (1 - m3) + fg * m3

    # 유리: 가장자리에서 뒤 화면이 꺾이고 빛이 맺힌다
    def lens(self, x, y, w, h, r, edge):
        np = self.np
        x, y, w, h, r = [int(round(v * 2)) for v in (x, y, w, h, r)]
        qx = np.abs(self.xx - (x + w / 2)) - w / 2 + r
        qy = np.abs(self.yy - (y + h / 2)) - h / 2 + r
        d = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r
        gy, gx = np.gradient(d)
        ins = np.clip(.5 - d, 0, 1)[..., None]
        k = np.clip(1 + d / edge, 0, 1) ** 2.2
        s = np.s_[max(y - 2, 0):y + h + 2, max(x - 2, 0):x + w + 2]
        sheen = np.clip(1 - (self.yy - y) / (h * .9) - (self.xx - x) / (w * 1.5) * .5, 0, 1)[..., None] * .085
        n = -gx * .55 - gy * .83
        rim, inner = np.exp(-((d + 2) / 1.5) ** 2), np.exp(-((d + 7) / 6) ** 2)
        up, dn = np.clip(n, 0, 1), np.clip(-n, 0, 1)
        add = sheen + (rim * (.20 + .75 * up ** 1.6 + .38 * dn ** 3))[..., None] + (inner * (.10 * up + .05 * dn))[..., None]
        maps = [((self.xx - gx * k * edge * 2.3 * q)[s], (self.yy - gy * k * edge * 2.3 * q)[s]) for q in (1.12, 1.0, .88)]
        return s, maps, add[s], ins[s]

    def put(self, img, soft, p, tint=(1, 1, 1), ta=.10, dim=.80):
        np, cv2 = self.np, self.cv
        s, maps, add, ins = p
        b = np.stack([cv2.remap(soft[..., i], *maps[i], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT) for i in range(3)], -1)
        b = b * dim * (1 - ta) + np.array(tint, np.float32) * ta + add
        img[s] = img[s] * (1 - ins) + np.clip(b, 0, 1) * ins

    def g(self, bg, fg, m, comp):
        L = self.cache.get('g')
        if L is None:
            L = self.cache['g'] = [self.lens(*p, 32) for p in GLASS]
        o = comp * .93
        s = self.G(o, 11)
        for p in L:
            # 밝은 배경에서도 흰 글자가 읽히게, 카드 자리의 밝기를 보고 어둡게 깐다
            v = float(self.lum(s[p[0]]).mean())
            t = min(max((v - .30) / .45, 0), 1)
            self.put(o, s, p, tint=(1 - t * .92,) * 3, ta=.10 + .34 * t, dim=.80 - .16 * t)
        return self.grain(o, .008)

    def k(self, bg, fg, m, comp):
        if 'k' not in self.cache:
            self.cache['k'] = self.lens(*CHECK, 26)
        o = comp.copy()
        self.put(o, self.G(comp, 16), self.cache['k'], (.05, .045, .04), .60, .62)
        return self.grain(o, .009)

    def duo(self, L, st):
        np = self.np
        ks = [s[0] for s in st]
        return np.stack([np.interp(L, ks, [s[1][i] for s in st]) for i in range(3)], -1).astype(np.float32)

    def r(self, bg, fg, m, comp):
        np = self.np
        xx, yy, m3 = self.xx, self.yy, m[..., None]
        if 'r' not in self.cache:
            self.cache['r'] = ((1 - .55 * np.clip(1 - yy / H / .30, 0, 1))[..., None] * (1 - .55 * np.clip((yy / H - .62) / .38, 0, 1))[..., None],
                               (1 - .30 * np.clip((yy / H - .66) / .34, 0, 1))[..., None])
        lt, low = self.cache['r']
        Lb = self.lum(bg)
        Lb = Lb * min(1.4, .34 / max(float(Lb.mean()), .05))          # 배경이 밝은 방이어도 빨강이 날아가지 않게
        db = self.duo(Lb, [(0, (.045, .004, .008)), (.30, (.27, .018, .016)), (.62, (.72, .065, .035)), (1, (.98, .30, .16))])
        df = self.duo(self.lum(fg), [(0, (.055, .006, .010)), (.25, (.30, .045, .035)), (.55, (.78, .27, .19)), (.85, (1.0, .72, .58)), (1, (1, .88, .78))])
        df = df * .80 + fg * .20 * np.array([1.15, .8, .72], np.float32)
        return self.grain(db * lt * (1 - m3) + df * low * m3, .014)

    def drop(self):
        """네온 글자 자리를 내려고 사람을 아래로 내리는 만큼(화면 높이에 대한 비율)."""
        return round(min(max(.27 - (self.face[1] - self.face[2] * .62), 0), .17), 4)

    def tube(self):
        """네온 글자. 글자 너비를 화면에 맞추고, 머리 위쪽이 글자 앞에 오게 높이를 잡는다."""
        np, cv2, G = self.np, self.cv, self.G
        from PIL import Image, ImageDraw, ImageFont
        t = self.text['word']
        fn = 'EBGaramond-Italic.ttf' if all(ord(c) < 128 for c in t) else 'Pretendard-ExtraBold.otf'
        size = 470
        f = ImageFont.truetype(str(FONTS / fn), size)
        w = f.getlength(t)
        size = int(min(size, size * W * .80 / w))
        f = ImageFont.truetype(str(FONTS / fn), size)
        w = f.getlength(t)
        gl = Image.new('L', (W, H))
        d = ImageDraw.Draw(gl)
        fx, fy, fh = self.face
        # 글자 가운데 높이를 이마 언저리에. 위로 잘리지 않게 한다
        cy = max(size * .42 + 120, (fy + self.drop() - fh * .80) * H)
        cap = d.textbbox((0, 0), t, f, anchor='ls')
        d.text(((W - w) / 2, cy + (cap[3] - cap[1]) / 2 - cap[3]), t, font=f, fill=255, anchor='ls')
        T = np.array(gl).astype(np.float32) / 255
        big = cv2.resize(T, (W * 2, H * 2), interpolation=cv2.INTER_CUBIC) > .5
        a = cv2.distanceTransform(big.astype(np.uint8), cv2.DIST_L2, 5)
        b = cv2.distanceTransform((~big).astype(np.uint8), cv2.DIST_L2, 5)
        ds = cv2.resize(np.where(big, -a, b).astype(np.float32), (W, H), interpolation=cv2.INTER_AREA) / 2
        tube = np.clip(1 - np.abs(ds) / 5.4, 0, 1)
        tube = np.sqrt(np.clip(1 - (1 - tube) ** 2, 0, 1))
        hot, body = np.exp(-(ds / 2.3) ** 2), np.clip(.5 - ds, 0, 1) * .10
        return (tube, hot, (G(tube, 14) * 1.1 + G(tube, 46) * 1.8 + G(tube, 130) * 2.6)[..., None],
                (G(tube, 5) * .55 + G(tube, 18) * .42 + G(tube, 60) * .22 + body)[..., None],
                (1 - G(np.roll(tube, (14, 8), (0, 1)), 5) * .25 * (1 - np.clip(tube * 2, 0, 1)))[..., None],
                np.exp(-np.clip(self.yy - max(cy - size * .4, 0), 0, None) / (H * .42)),
                (1 - .62 * np.clip((self.yy / H - .45) / .55, 0, 1))[..., None])

    def w(self, bg, fg, m, comp):
        np, G = self.np, self.G
        d = int(self.drop() * H)
        if d:
            sh = lambda a: np.concatenate([np.repeat(a[:1], d, 0), a[:-d]])
            bg, fg, m = sh(bg), sh(fg), np.concatenate([np.zeros_like(m[:d]), m[:-d]])
        if 'w' not in self.cache:
            self.cache['w'] = self.tube()
        tube, hot, spill, halo, shade, fall, leg = self.cache['w']
        col = np.array([1.0, .235, .085], np.float32)
        lb = self.lin(bg)
        lb = lb * min(1.6, .06 / max(float(lb.mean()), .01))          # 밝은 방도 밤처럼
        lf, m3 = self.lin(fg), m[..., None]
        lf = lf * min(1.5, .22 / max(float(lf[m > .9].mean()) if (m > .9).any() else .22, .02))
        L = (lb * np.array([.075, .070, .080], np.float32) + (lb * .75 + .05) * spill * col * 4.2 + halo * col) * shade
        L = L * (1 - tube[..., None]) + tube[..., None] * (np.array([1.0, .36, .17], np.float32) + hot[..., None] * np.array([.55, .62, .55], np.float32))
        rim = np.clip(m - np.roll(G(m, 4), (8, 0), (0, 1)), 0, 1) * m ** 3 * .8 + np.clip(m - G(m, 7), 0, 1) * .45 * m ** 3
        F = lf * (np.array([.50, .46, .46], np.float32) * leg) + (rim * fall * 1.05)[..., None] * col * np.array([1, 1.35, 1.5], np.float32) + lf * (fall * .55)[..., None] * col
        N = L * (1 - m3) + F * m3
        N = N + G(np.clip(N - .7, 0, None), 22) * .7
        return self.grain(self.srgb(1 - np.exp(-N * 1.35)), .013)


def work(job):
    src, info, text, need, a, b, tmp, only = job
    import cv2, numpy as np
    cv2.setNumThreads(2)
    M = Mat(text, info['face'])
    A = np.load(f'{tmp}/matte.npy', mmap_mode='r') if need != 'b' else None

    def sv(k, n, x, size=(1080, 1920)):
        x = (np.clip(cv2.resize(np.clip(x, 0, 1).astype(np.float32), size, interpolation=cv2.INTER_AREA), 0, 1) * 255 + .5).astype(np.uint8)
        if x.shape[2] == 4:
            cv2.imencode('.png', x[..., [2, 1, 0, 3]], [16, 2])[1].tofile(f'{tmp}/{k}{n}.png')
        else:
            cv2.imencode('.jpg', x[..., ::-1], [1, 95])[1].tofile(f'{tmp}/{k}{n}.jpg')
    I = read_frames(src, info, a, b)
    for j in range(len(I)):
        n = a + j
        if only and n not in only:
            continue
        bg, fg, m, comp = M.base(I[j], None if A is None else A[n])
        sv('b', n, M.grain(comp))
        if 'm' in need:
            sv('m', n, np.dstack([np.clip(M.grain(fg), 0, 1), m]))
        if 'c' in need:
            m3 = m[..., None]
            sv('c', n, np.clip(bg * 1.12 * (1 - m3) + fg * m3, 0, 1), (540, 960))
        for k in 'gkrw':
            if k in need and (not only or only[n]):
                sv(k, n, getattr(M, k)(bg, fg, m, comp))
    return len(I)


# ---------- 4. 화면 그려 영상으로 묶기 ----------
def shoot(job):
    i, step, n, tmp, cfg = job
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport=dict(width=608, height=1080), device_scale_factor=16 / 9)
        pg.goto((Path(tmp) / 'page.html').as_uri())
        pg.evaluate('c=>setup(c)', cfg)
        for k in range(i, n, step):
            pg.evaluate('k=>render(k)', k)
            pg.screenshot(path=f'{tmp}/o{k:05d}.jpg', type='jpeg', quality=96)
        b.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('video')
    ap.add_argument('--effect', required=True, help=' | '.join(NAMES) + ' | all')
    ap.add_argument('--out', help='나갈 파일. 안 쓰면 영상 옆에 <이름>-<효과>.mp4')
    ap.add_argument('--start', type=float, default=0, help='몇 초부터')
    ap.add_argument('--length', type=float, default=12, help='몇 초 동안(기본 12초, 최대 30초)')
    ap.add_argument('--name', default='내 채널')
    ap.add_argument('--handle', default='@my.channel')
    ap.add_argument('--big', default='6', help='glass-cards 큰 숫자(1~3자)')
    ap.add_argument('--title', default='효과 여섯 가지')
    ap.add_argument('--sub', default='영상은 하나')
    ap.add_argument('--credit', default='Claude', help='Edited by 뒤에 들어갈 이름')
    ap.add_argument('--episode', default='EP 1')
    ap.add_argument('--series', default='새 시리즈 시작')
    ap.add_argument('--lines', default='넘기기 전에|이것만|보세요', help='split-board 세 줄. | 로 나눈다. 가운데 줄에 초록 칸')
    ap.add_argument('--word', default='WATCH', help='neon-text 네온 글자(영어 3~8자가 가장 예쁘다)')
    ap.add_argument('--items', default='첫 1초 잡기|효과 넣기|쇼츠 올리기', help='checklist-card 세 줄')
    ap.add_argument('--still', action='store_true', help='영상 대신 가운데 장면 한 장만 빨리 뽑아 본다')
    ap.add_argument('--keep', action='store_true')
    a = ap.parse_args()
    src = Path(a.video).expanduser().resolve()
    if not src.exists():
        sys.exit('영상 파일이 없습니다: ' + str(src))
    effs = NAMES if a.effect == 'all' else a.effect.split(',')
    for e in effs:
        if e not in NAMES:
            sys.exit(f'없는 효과입니다: {e}\n쓸 수 있는 효과: ' + ', '.join(NAMES))
    text = dict(name=a.name, handle=a.handle, big=a.big, title=a.title, sub=a.sub, credit=a.credit, episode=a.episode, series=a.series,
                lines=(a.lines.split('|') + ['', '', ''])[:3], word=a.word, items=(a.items.split('|') + ['', '', ''])[:3])
    t0 = time.time()
    info = framing(src, a.start, min(a.length, 30))
    n = max(1, int(info['length'] * FPS) - 1)
    if n < 45:
        sys.exit('영상이 너무 짧습니다. 1.5초보다 긴 구간이 필요합니다.')
    fx, fy, fh = info['face']
    say(f"영상 {info['size'][0]}x{info['size'][1]}, {info['length']:.1f}초, 얼굴 " + ('찾음' if info['found'] else '못 찾음(가운데로 가정)') + f' 가로 {fx:.2f} 세로 {fy:.2f} 크기 {fh:.2f}')
    if info['size'][0] > info['size'][1]:
        say('알림: 가로 영상이라 얼굴이 있는 자리를 세로로 잘라 씁니다.')
    tmp = src.parent / f'.styles-{src.stem}-{os.getpid()}'
    tmp.mkdir(exist_ok=True)
    try:
        only = None
        if a.still:                                   # 한 장만 볼 때는 그 장에 쓰는 프레임만 만든다
            k0 = int(n * .6)
            only = {k0: True}
            if set(effs) & {'photo-orbit', 'red-timeline'}:
                m2 = 2 * n - 2
                for o in (0, 31, 14, 52, 70, 40, 22):
                    q = (k0 + o) % m2
                    only.setdefault(q if q < n else m2 - q, False)
                for x, w in ((20, 126), (150, 150), (304, 118), (426, 106)):
                    for i in range(math.ceil(w / 46)):
                        only.setdefault(int(math.floor((x + i * 46) / 552 * (n - 1) + .5)), False)
        need = ''.join(sorted(set(''.join(NEED[e] for e in effs))))
        if need != 'b':
            matte(src, info, n, str(tmp / 'matte.npy'), only)
        cpu = os.cpu_count() or 4
        P = max(1, min(cpu // 2, 10))
        size = 8
        jobs = [(str(src), info, text, need, i, min(n, i + size), str(tmp), only) for i in range(0, n, size) if not only or any(i <= k < i + size for k in only)]
        done = 0
        with mp.get_context('spawn').Pool(min(P, len(jobs))) as p:
            for c in p.imap_unordered(work, jobs):
                done += c
                if not only and done // 40 != (done - c) // 40:
                    say(f'  빛과 재질 만들기 {done}/{n}')
        shutil.copy(HERE / 'v.html', tmp / 'page.html')
        if done < n and not only:
            n = done
        for e in effs:
            cfg = dict(effect=e, n=n, text=text, face=info['face'], glass=GLASS, check=CHECK, drop=Mat.drop(argparse.Namespace(face=info['face'])), fonts=FONTS.as_uri(), fps=FPS)
            S = 1 if a.still else min(4, max(1, cpu // 3))
            out = Path(a.out).expanduser().resolve() if a.out and len(effs) == 1 else src.parent / f'{src.stem}-{e}.mp4'
            for q in tmp.glob('o*.jpg'):
                q.unlink()
            if a.still:
                k = int(n * .6)
                shoot((k, n, n, str(tmp), cfg))
                out = out.with_suffix('.jpg')
                shutil.copy(tmp / f'o{k:05d}.jpg', out)
            else:
                with mp.get_context('spawn').Pool(S) as p:
                    p.map(shoot, [(i, S, n, str(tmp), cfg) for i in range(S)])
                subprocess.run([ffmpeg(), '-v', 'error', '-y', '-framerate', str(FPS), '-i', str(tmp / 'o%05d.jpg'), '-ss', str(info['start']), '-t', f'{n / FPS:.3f}', '-i', str(src),
                                '-map', '0:v', '-map', '1:a?', '-vf', 'scale=1080:1920:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-crf', '17', '-preset', 'medium',
                                '-colorspace', 'bt709', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', str(out)], check=True)
            say(f'완성: {out} ({time.time() - t0:.0f}초 걸림)')
    finally:
        if not a.keep:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding='utf-8')
    main()
