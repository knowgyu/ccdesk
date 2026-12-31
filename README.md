# ccdesk

tmux 안에서 Claude Code 대화를 목록으로 보고 여는 도구예요. 지난 대화를 누르면 오른쪽에서 진짜 Claude Code가 이어서 열려요. 여러 대화를 켜 두어도 무엇이 끝났고 무엇이 내 답을 기다리는지 목록에서 바로 보여요.

![ccdesk를 쓰는 모습. 목록에서 지난 대화를 눌러 이어서 열고, 일을 시킨 뒤 다른 대화로 옮겨요. 앞 대화가 끝나 초록 점이 뜨고, 다른 대화에는 답이 필요하다는 노란 느낌표가 떠요. 화면을 둘로 나눠 그 대화를 열고 답하면, 다시 일을 이어서 하고 표시가 빈 동그라미로 바뀌어요.](docs/images/demo.webp)

## 화면 보기

![ccdesk 화면 설명. 왼쪽 목록에는 작업 중인 대화가 위에 모여 있고, 그 아래에 나머지 대화가 폴더별로 있어요. 맨 위에 새 대화 시작, 하나로/둘로 보기, 목록 접기 단추가 있고, 대화 줄 오른쪽 끝의 ×로 대화를 꺼요. 목록 아래에는 보고 있는 대화의 요약이 있어요. 제목 앞의 표시는 안 볼 때 끝남, 열어 봄, 작업 중, 내 답을 기다림을 뜻해요. 오른쪽 두 칸은 진짜 Claude Code 화면이고, 제목이 파란 칸에 글자가 입력돼요.](docs/images/screen.png)

| 표시 | 뜻 |
|---|---|
| `⠹` (돌아가요) | 작업 중이에요 |
| `!` | 내 확인이나 답을 기다려요 |
| `●` | 안 보는 사이에 끝났어요. 열어 보면 `○`로 바뀌어요 |
| `○` | 끝난 것을 열어 봤고, 아직 답하지 않았어요 |
| `·` | 켜져 있지만 상태를 몰라요 |
| 없음 | 꺼져 있거나, 열어 보기만 했어요. 오른쪽에 언제 마지막으로 이야기했는지 나와요 |

목록을 접으면 가장 급한 표시 하나가 대신 보여요. `!`, `●`, 작업 중 순서예요.

다른 tmux 창에 있어도 아래 창 이름에서 볼 수 있어요. `ccdesk !1 ●2`는 답을 기다리는 대화가 1개, 안 보는 사이에 끝난 대화가 2개라는 뜻이에요. 창 이름을 직접 바꾸면 수는 나오지 않아요.

목록은 위에서부터 이렇게 나뉘어요.

- **고정:** 우클릭해서 맨 위에 고정한 대화예요.
- **작업 중:** 켠 뒤로 한 번이라도 말을 건 대화예요. 제목 아랫줄에 상태와 폴더가 나와요. `끝났어요 40분`처럼 1분이 넘으면 지난 시간도 붙고, 열어 봐도 이어서 세요. 볼일이 끝난 대화는 `×`로 끄세요. 원래 폴더로 돌아가서 여기에는 볼일이 남은 대화만 남아요.
- **폴더별 대화:** 나머지 대화예요. git worktree에서 한 대화도 원래 폴더에 나오고, 제목 옆에 `⎇ worktree 이름`이 붙어요.
- **보관함:** 보관한 대화가 있을 때만 나와요.

### 보고 있는 대화의 요약

목록 아래에는 지금 입력하는 대화의 요약이 나와요. 내용이 없는 항목은 나오지 않고, 창이 낮으면 아래 항목부터 빠져요.

- **마지막으로 시킨 일:** 내가 마지막으로 보낸 말이에요.
- **할 일:** Claude가 만든 할 일 목록에서 끝난 수와 지금 하는 일이에요. 다 끝나면 사라져요.
- **바뀐 파일:** 이 대화에서 Claude가 편집 도구로 고친 파일이에요. 최근 것부터 나와요. 명령을 돌려서 바뀐 파일이나 하위 에이전트가 고친 파일은 들어가지 않아요.
- **대화 길이:** 모델이 마지막 답에서 알려준 토큰 수예요. 모델 서버가 알려주지 않으면 나오지 않거나 맞지 않을 수 있어요.

## 시작하기

Linux에서 써요. tmux 3.2 이상, Python 3.8 이상, Claude Code가 있어야 해요. 직접 확인한 환경은 WSL의 Ubuntu, tmux 3.4, Python 3.12예요. Windows에서는 WSL 안에서 쓰세요.

**1. 파일 하나를 받아요.** 서버에서 쓴다면 SSH로 접속해서 치세요.

```bash
mkdir -p ~/.local/bin
curl -fL https://github.com/knowgyu/ccdesk/releases/latest/download/ccdesk -o ~/.local/bin/ccdesk
chmod +x ~/.local/bin/ccdesk
```

서버에서 인터넷이 안 되면 [릴리즈](https://github.com/knowgyu/ccdesk/releases/latest)에서 `ccdesk`를 받아 서버의 `~/.local/bin/`에 복사하고 `chmod +x ~/.local/bin/ccdesk`를 치세요.

**2. Claude Code를 켜는 명령을 정해요.** 평소에 `claude`로 켠다면 할 일이 없으니 3번으로 가세요. 직접 만든 alias처럼 다른 명령으로 켠다면 한 번만 정해 두세요. 아래는 alias 이름이 `claude-deepseek`일 때예요.

```bash
ccdesk set claude-deepseek
```

**3. `tmux`를 켜고, 그 안에서 ccdesk를 켜요.**

```bash
ccdesk
```

새 창이 열려요. 쓰던 창은 그대로 있고, 평소처럼 `Ctrl+b 숫자`로 오갈 수 있어요. 이미 켜져 있을 때 다시 치면 그 창으로 가요.

## 사용하기

| 하고 싶은 일 | 방법 |
|---|---|
| 대화 열기 | 목록에서 대화를 눌러요 |
| 새 세션 열기 | 폴더 줄의 `+`나 맨 위의 `+ 새 세션`을 눌러요 |
| 좌우로 나눠 보기 | `둘로 보기`를 눌러요. 다음에 고른 대화는 새로 생긴 빈 칸에 열리고, 그 뒤로는 마지막으로 누른 쪽에 열려요 |
| 원하는 쪽에 열기 | 대화를 우클릭하고 `왼쪽에 열기`나 `오른쪽에 열기`를 골라요 |
| 대화 끄기 | 켜둔 대화의 `×`를 눌러요. 작업 중이거나 답을 기다리는 대화, 상태를 모르는 대화는 한 번 더 눌러야 꺼져요. 기록은 남아서 다시 열 수 있어요 |
| 맨 위에 두기 | 대화를 우클릭하고 `맨 위에 고정`을 골라요 |
| 목록에서 숨기기 | 대화를 우클릭하고 `보관`을 골라요. 켜져 있으면 꺼져요. 맨 아래 `보관함`에서 누르면 다시 꺼내서 열려요 |
| 아예 지우기 | 대화를 우클릭하고 `삭제`를 고른 뒤, 다시 우클릭해서 `정말 삭제`를 골라요. 되돌릴 수 없어요. 내가 보낸 말은 Claude Code의 입력 기록(`~/.claude/history.jsonl`)에 따로 남아 있을 수 있어요 |
| 폴더 접기와 펴기 | 폴더 이름을 눌러요 |
| 목록 폭, 좌우 비율 바꾸기 | 경계선을 끌어요 |
| 목록 접기와 펴기 | `◂`와 `▸`를 눌러요 |
| 요약 접기와 펴기 | `요약` 줄을 눌러요 |
| 줄 간격 바꾸기 | 목록의 빈 곳을 우클릭하고 `촘촘하게 보기`나 `넓게 보기`를 골라요. 촘촘하게 보면 작업 중인 대화도 한 줄로 나와요 |
| 크기 되돌리기 | 목록의 빈 곳을 우클릭하고 `크기 기본값으로`를 골라요 |
| 키보드로 고르기 | 목록의 빈 곳을 누른 뒤 `↑` `↓` `Enter`를 써요 |

`+`와 `×`는 마우스를 올린 줄에 나타나요. 폴더를 접거나 `둘로 보기`를 누른 뒤에도 바로 이어서 치면 돼요. 입력은 쓰던 대화로 돌아가요.

### 구경만 한 대화는 저절로 꺼져요

지난 대화를 열어 보기만 하고 다른 대화로 넘어가면 3초쯤 뒤에 꺼져요. 기록은 그대로예요. 입력 칸에 써 두고 보내지 않은 글은 사라지니, 남기려면 먼저 보내세요. 한 번이라도 말을 건 대화는 저절로 꺼지지 않아요.

### 창을 닫거나 SSH가 끊기면

- **SSH가 끊겨도** 대화는 계속 돌아요. 다시 접속해서 `tmux attach`를 치세요.
- **ccdesk 창을 닫으면** 그때 보이던 대화는 꺼지고, 뒤에 있던 대화는 계속 돌아요. `tmux ls`에 보이는 `ccdesk-bg`가 뒤에 있는 대화들이에요.
- **새 버전으로 바꿀 때**는 1번처럼 파일을 다시 받고, 다른 tmux 창에서 `ccdesk`를 한 번 더 치세요. 목록만 새 버전으로 바뀌고 대화는 계속 돌아요.

### 다른 tmux 창에 이미 켜둔 대화

목록에서 누르면 껐다 켜지 않고 화면만 ccdesk로 가져와요. 작업 중이어도 끊기지 않아요.

- **돌려보내기:** ccdesk에서 다른 대화를 열면 저절로 원래 창으로 돌아가요. 원래 자리에서 `Enter`를 눌러도 돌아와요.
- **원래 창에서 보기:** 대화를 우클릭하고 `원래 창으로 가기`를 골라요.
- **ccdesk 창을 닫을 때:** 가져와서 보고 있던 대화도 꺼져요. 계속 돌려야 하면 닫기 전에 다른 대화를 열어 돌려보내세요. 꺼져도 원래 자리에는 셸이 남아요.

## 실행 명령 바꾸기

정하지 않으면 `claude`로 켜요. 다른 명령을 쓰려면 셸에서 아래처럼 치세요. ccdesk를 껐다 켤 필요는 없고, 그다음에 여는 대화부터 바뀌어요.

```bash
ccdesk set claude-deepseek
```

- `ccdesk set`만 치면 지금 명령이 나와요.
- `ccdesk set claude --model opus`처럼 인자를 붙여도 돼요.
- 서버마다 따로 저장돼요. 파일은 `~/.config/ccdesk/settings.json`이에요.
- `~/.bashrc`에 있는 alias나 함수도 쓸 수 있어요.
- 환경 변수 `CCDESK_CLAUDE`가 있으면 설정 파일보다 먼저 써요.

## 안 될 때

<details>
<summary>보관한 대화가 없어졌어요</summary>

Claude Code는 오래된 대화 기록을 스스로 지워요. 정하지 않았으면 30일쯤이에요. 보관은 목록에서 숨기기만 해서 이것을 막지 못해요. 더 오래 남기려면 `~/.claude/settings.json`에 `"cleanupPeriodDays": 365`처럼 적으세요.

</details>

<details>
<summary><code>ccdesk</code> 명령을 못 찾아요</summary>

`~/.local/bin/ccdesk`로 쳐 보세요. 이렇게 해서 열리면 `~/.bashrc` 끝에 아래 줄을 넣고 새 창에서 다시 치세요.

```bash
export PATH="$HOME/.local/bin:$PATH"
```

</details>

<details>
<summary><code>claude-deepseek 명령을 찾지 못했어요</code>가 나와요</summary>

[실행 명령](#실행-명령-바꾸기)이 맞는지 보세요. 맞다면 alias가 서버의 `~/.bashrc`에 있는지 보세요. 다른 파일에 있으면 `~/.bashrc`로 옮기세요.

</details>

<details>
<summary>눌러도 반응이 없어요</summary>

tmux의 마우스가 꺼져 있을 수 있어요. `tmux set -g mouse on`을 치세요. 계속 켜 두려면 `~/.tmux.conf`에 `set -g mouse on`을 넣으세요.

</details>

<details>
<summary>요약에 할 일이 안 나와요</summary>

Claude Code는 최신 모델이나 이름을 모르는 모델(로컬 LLM 등)에는 할 일 도구를 기본으로 주지 않아요. 쓰려면 `~/.bashrc`에 아래 줄을 넣고 새 셸에서 ccdesk를 다시 켜세요. 켜도 모델이 할 일을 만들지 않으면 나오지 않아요.

```bash
export CLAUDE_CODE_ENABLE_TODO_TOOLS=1
```

</details>

<details>
<summary>목록 배경이 그림처럼 푸르지 않고 회색이에요</summary>

tmux가 터미널에서 쓸 수 있는 색을 256가지로 알고 있어서 가까운 회색으로 보여주는 거예요. Windows Terminal처럼 모든 색을 내는 터미널이라면 `~/.tmux.conf`에 아래 줄을 넣고, `tmux source-file ~/.tmux.conf`를 친 뒤 `Ctrl+b d`로 나갔다가 `tmux attach`로 다시 들어오세요. tmux 3.3 이상에서 돼요.

```conf
set -as terminal-features ",xterm-256color:RGB"
```

</details>

<details>
<summary>마우스를 올려도 줄이 안 밝아져요</summary>

터미널이 마우스 움직임을 보내지 않는 거예요. 이때는 `+`와 `×`가 모든 줄에 늘 보여서 그대로 쓸 수 있어요.

</details>

<details>
<summary><code>설정 파일을 읽지 못했어요</code>가 나와요</summary>

`~/.config/ccdesk/settings.json`에 쉼표나 따옴표가 잘못 들어갔을 수 있어요. 고칠 때까지 이 파일은 건드리지 않아요. 그동안 화면에서 바꾼 것은 ccdesk를 끄면 사라져요.

</details>

<details>
<summary>목록이 사라졌어요</summary>

왼쪽 끝에 `▸`가 보이면 목록을 접어 둔 거예요. `▸`를 누르면 펴져요. 목록 칸이 아예 없으면 `ccdesk`를 다시 치세요.

</details>

<details>
<summary><code>이 tmux 밖에 이미 켜져 있어요</code>가 나와요</summary>

그 대화가 다른 터미널이나 Claude Code의 백그라운드에서 돌고 있어요. `×`로 끄고 다시 누르면 여기서 열려요.

</details>

<details>
<summary><code>다른 컴퓨터에서 켜져 있을 수 있어요</code>가 나와요</summary>

홈 폴더를 함께 쓰는 다른 서버에서 그 대화를 켠 기록이 있어요. 두 곳에서 이어 가면 기록이 섞이니, 거기서 껐는지 확인하고 한 번 더 누르세요.

</details>

<details>
<summary><code>문제가 생겨서 화면을 다시 그렸어요</code>가 나와요</summary>

예상하지 못한 오류예요. 대화는 그대로 돌고 있어요. `~/.config/ccdesk/error.log`에 마지막 오류가 남으니, 계속되면 그 내용을 [이슈](https://github.com/knowgyu/ccdesk/issues)로 알려 주세요. 폴더 경로가 들어 있으면 지우고 올리세요.

</details>

<details>
<summary>같은 제목이 두 줄 나와요</summary>

`/rename`한 대화에서 `/clear`를 하면 새 대화도 같은 이름을 써요. 빈 입력 칸에서 `←`를 눌러 대화를 백그라운드로 보내도 옛 대화가 따로 남아요.

</details>

<details>
<summary>Claude Code를 업데이트한 뒤 목록이나 표시가 이상해요</summary>

Claude Code의 기록 형식이 바뀌었을 수 있어요. 이 폴더를 통째로 서버에 복사하고, 그 안에서 [시험을 돌리면](#개발하기) 어디가 안 맞는지 나와요.

</details>

## 개발하기

`python3 build.py`를 치면 `src/`를 묶어 `dist/ccdesk`를 만들어요. 무엇을 지켜야 하는지는 [요구사항](docs/requirements.md)에 있어요.

<details>
<summary>시험 돌리기</summary>

Linux에서 돌려요.

```bash
python3 tests/run.py
```

파일 하나로 묶은 다음, 진짜 tmux 안에서 켜서 시험해요. 임시 폴더와 전용 tmux 소켓을 쓰기 때문에 쓰던 tmux와 대화는 건드리지 않아요. 진짜 Claude Code로 하는 시험은 가짜 모델에 연결해서 로그인과 사용량이 필요 없어요. Claude Code가 없으면 이 시험만 건너뛰어요.

- `python3 tests/run.py --source`: 묶지 않은 소스로 돌려요.
- `python3 tests/run.py 제목 Folders`: 이름에 이 글자가 든 시험만 돌려요.
- `-j 2`: 동시에 도는 시험 수를 바꿔요. 기본은 4예요.

</details>

<details>
<summary>이 문서의 그림 다시 만들기</summary>

```bash
python tools/readme/make.py
```

ccdesk와 Claude Code를 임시 홈에서 진짜로 켜고, 그 화면을 적어서 그려요. 모델만 가짜이고 폴더와 대화 내용은 지어냈어요. 1분쯤 걸려요.

- Linux나 Windows에서 돌려요. Windows에서는 화면을 적는 부분만 WSL에서 돌아요.
- 그림을 그리는 쪽에는 Pillow와 한글 글꼴이, 화면을 적는 쪽에는 tmux와 Claude Code가 있어야 해요.
- D2Coding과 Pretendard를 먼저 찾아요. 다른 글꼴은 `CCDESK_README_MONO`와 `CCDESK_README_SANS`에 파일 경로를 적으세요.
- 다른 폴더의 ccdesk로 만들려면 `python tools/readme/make.py 폴더`를 치세요.

</details>

## 라이선스

[MIT](LICENSE)예요. Anthropic이 만들거나 보증하는 프로그램이 아니에요. 이름이 같은 다른 프로그램들과도 관계없어요.
