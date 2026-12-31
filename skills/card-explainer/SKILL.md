---
name: card-explainer
description: 주제 하나만 주면 카드가 넘어가는 세로 설명 영상(1080x1920)을 만든다. 찍은 영상이 필요 없다. "/card-explainer 커피 마시면 왜 잠이 깰까", "이거 설명 영상으로 만들어 줘"라고 하면 쓴다.
argument-hint: "[주제]"
---

# card-explainer

주제를 카드 4~7장으로 풀어 카메라가 카드 사이를 옮겨 다니는 영상을 만든다. 찍어 둔 영상이 없어도 된다.

## 순서

1. 주제를 받는다. 모르는 사실은 검색해 확인한다. 확인하지 못한 숫자는 쓰지 않는다.
2. 아래 꼴로 `내용.json`을 쓴다. 지금 작업하는 폴더에 두되, 이름은 주제에 맞게 짓는다(예: `커피.json`). 이미 있는 파일은 덮어쓰지 않는다.
3. `--still`로 몇 장면을 뽑아 직접 열어 본다. 숫자는 초이고, 전체 길이도 함께 알려 준다. 그림은 `내용-card-explainer-1.jpg`처럼 저장된다. 글자가 넘치면 줄인다.
4. `--still`을 빼고 영상을 뽑는다. 보통 1분 안에 끝난다.
5. 나온 파일이 어디 있는지 알려 준다. 사실이나 숫자를 확인하지 못한 것이 있으면 함께 알린다.

## 내용.json

```json
{"accent": "#ff5c26", "scenes": [
 {"type": "title",   "text": "커피 마시면\n왜 잠이 깰까?", "icon": "<path d='M17 8h1a4 4 0 1 1 0 8h-1'/><path d='M3 8h14v9a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4Z'/>"},
 {"type": "flow",    "text": "원래는 이렇게\n졸려요", "items": ["아데노신이 쌓인다", "뇌의 자리에 앉는다", "졸음이 온다"]},
 {"type": "compare", "text": "카페인이 자리를\n먼저 차지해요", "a": {"label": "커피 전", "text": "졸음 신호\n도착"}, "b": {"label": "커피 후", "text": "졸음 신호\n못 앉음"}},
 {"type": "number",  "value": 5, "unit": "시간", "text": "지나도 절반이 남아요", "sub": "그래서 늦은 커피가 밤잠을 막아요"},
 {"type": "point",   "text": "커피는\n점심까지만", "sub": "덧붙일 말 한 줄", "icon": "<path .../>"}]}
```

- 첫 카드는 보는 사람이 궁금해할 물음이다. 마지막 카드는 바로 해 볼 것 하나다.
- 카드 하나에 생각 하나. 한 줄은 10자 안팎, 두 줄까지. 줄은 `\n`으로 나눈다.
- `flow`는 3~4칸, `compare`는 딱 둘.
- `icon`은 24x24 칸에 선으로 그린 SVG 조각이다(선 굵기 2, 색 없음). `title`, `point`, `number`에 넣는다. 카드 내용과 맞는 것을 직접 그린다.
- 첫 카드는 2.2초, 나머지는 2.6초 보인다. 글이 많으면 그 카드에 `"sec": 3.4`처럼 늘린다.

## 명령

`<엔진>`은 이 SKILL.md가 있는 폴더 옆의 `video-styles` 폴더다(예: `~/.claude/skills/video-styles`). 맥은 `python3`, 윈도우는 `python`(없으면 `py`)을 쓴다.

```
python "<엔진>/scripts/run.py" scenes 내용.json --style card-explainer --still 1,3,5
python "<엔진>/scripts/run.py" scenes 내용.json --style card-explainer --out 결과.mp4
```

- 읽은 목소리나 음악이 있으면 `--voice 파일.mp3`로 넣는다. 없으면 소리 없는 영상이 나온다.
- 처음 돌리면 필요한 프로그램을 받는다. 받기 전에 사용자에게 알린다. 모두 `~/.cache/video-styles` 한 폴더에 들어가고, 그 폴더를 지우면 없어진다.
- 파이썬(3.10 이상)이 없으면 사용자에게 물어본 뒤 깐다. 윈도우는 `winget install Python.Python.3.13`, 맥은 `brew install python`.
