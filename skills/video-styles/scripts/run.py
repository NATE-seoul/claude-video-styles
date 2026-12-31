# -*- coding: utf-8 -*-
"""처음이면 필요한 것을 전용 폴더에 깔고, 그다음 고른 스크립트(footage, scenes, podcast)를 돌린다. 컴퓨터에 원래 있던 파이썬 설정은 건드리지 않는다."""
import os, subprocess, sys, venv
from pathlib import Path

HOME = Path(os.environ.get('STYLES_HOME') or Path.home() / '.cache' / 'video-styles')
ENV = HOME / 'venv'
PY = ENV / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
OK = HOME / 'ready-3'
os.environ['PLAYWRIGHT_BROWSERS_PATH'] = str(HOME / 'browsers')   # 받는 것은 모두 이 폴더 안에만 둔다
os.environ['HF_HOME'] = str(HOME / 'models')
NEED = ['numpy>=2,<3', 'opencv-python-headless>=4.10,<5', 'pillow>=11', 'onnxruntime>=1.20', 'playwright>=1.50', 'imageio-ffmpeg>=0.5']  # OpenCV 5에는 얼굴 찾기(CascadeClassifier)가 없다


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding='utf-8')
    if sys.version_info < (3, 10):
        sys.exit('파이썬 3.10 이상이 필요합니다. 지금은 ' + sys.version.split()[0])
    if not (OK.exists() and PY.exists()):
        print('처음 한 번만 필요한 것을 깝니다. 몇 분 걸립니다.', flush=True)
        HOME.mkdir(parents=True, exist_ok=True)
        venv.create(ENV, with_pip=True, clear=True)
        subprocess.run([str(PY), '-m', 'pip', 'install', '-q', '--disable-pip-version-check', *NEED], check=True)
        subprocess.run([str(PY), '-m', 'playwright', 'install', 'chromium', '--only-shell'], check=True)
        OK.write_text('ok')
        print('준비 끝.', flush=True)
    if sys.argv[1:] == ['--setup']:
        return
    tool = sys.argv[1] if len(sys.argv) > 1 else ''
    if not Path(__file__).with_name(tool + '.py').exists() or tool in ('', 'run'):
        sys.exit('쓰는 법: run.py footage|scenes|podcast ...')
    if sys.argv[1:3] == ['podcast', 'listen'] and not (HOME / 'ready-listen').exists():
        print('받아쓰기 프로그램을 깝니다. 처음 한 번만 합니다.', flush=True)
        subprocess.run([str(PY), '-m', 'pip', 'install', '-q', '--disable-pip-version-check', 'faster-whisper>=1.2,<2', 'av==16.1.0'], check=True)
        (HOME / 'ready-listen').write_text('ok')
    env = dict(os.environ, PYTHONUTF8='1', STYLES_HOME=str(HOME))
    sys.exit(subprocess.run([str(PY), str(Path(__file__).with_name(tool + '.py')), *sys.argv[2:]], env=env).returncode)


if __name__ == '__main__':
    main()
