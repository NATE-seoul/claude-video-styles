---
name: glass-cards
description: 말하는 사람이 나오는 영상 하나를 세로 1080x1920 영상으로 꾸민다. 말하는 사람 앞에 유리 카드 네 장이 차례로 뜬다. "/glass-cards", "유리 카드 넣어 줘"라고 하면 쓴다.
argument-hint: "[영상 파일] [넣을 글자]"
---

# glass-cards

말하는 사람 앞에 유리 카드 네 장이 차례로 뜬다. 목소리는 원래대로 남고, 원본 파일은 고치지 않는다.

## 순서

1. 영상 파일을 확인한다. 없으면 묻는다.
2. 넣을 글자: `--name` `--handle` `--big`(큰 숫자, 1~3자) `--title` `--sub` `--credit`(Edited by 뒤 이름). 사용자가 말하지 않은 것은 영상 내용에 맞게 정하고, 무엇으로 정했는지 알려 준다. 숫자나 실적은 지어내지 않는다.
3. `--still`로 한 장만 뽑아 직접 열어 본다. 글자가 얼굴을 덮거나 잘리면 글자를 줄이거나 `--start`를 바꾼다.
4. 괜찮으면 `--still`을 빼고 뽑는다. 몇 분 걸리므로 백그라운드로 돌린다.
5. 나온 파일이 어디 있는지 알려 준다.

## 명령

`<엔진>`은 이 SKILL.md가 있는 폴더 옆의 `video-styles` 폴더다(예: `~/.claude/skills/video-styles`). 맥은 `python3`, 윈도우는 `python`(없으면 `py`)을 쓴다.

```
python "<엔진>/scripts/run.py" footage "영상.mp4" --effect glass-cards --name "내 채널" --handle "@my.channel" --big 7 --title "아침 습관" --sub "하루 5분씩" --still
```

- 그 밖에: `--start 3`(3초부터), `--length 8`(8초 동안, 기본 12초, 최대 30초), `--out 파일.mp4`
- 처음 돌리면 필요한 프로그램과 사람을 오려 내는 모델(약 170MB)을 받는다. 받기 전에 사용자에게 알린다. 모두 `~/.cache/video-styles` 한 폴더에 들어가고, 그 폴더를 지우면 없어진다.
- 파이썬(3.10 이상)이 없으면 사용자에게 물어본 뒤 깐다. 윈도우는 `winget install Python.Python.3.13`, 맥은 `brew install python`.

## 잘 나오는 영상

- 한 사람이 가운데에서 말하고 머리부터 가슴까지 나오는 영상. 가로 영상은 얼굴 자리를 세로로 잘라 쓴다.
- 중간에 장면이 바뀌지 않는 구간. 바뀌면 `--start`와 `--length`로 한 장면만 고른다.
- 자막이 박히지 않은 원본.
