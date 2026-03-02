import curses
import time
import random
import os
import math

# -----------------------------
# 전역 상수 설정 (게임 규격 / 물리값)
# -----------------------------
WIDTH = 30              # 게임 맵의 가로 칸 수
HEIGHT = 20             # 화면에 보이는 세로 칸 수
GRAVITY = 1             # 매 프레임마다 아래로 당기는 중력 가속도
JUMP_VEL = -3           # 점프 시 위로 주는 초기 속도(음수 = 위로 이동)

# 맵 요소를 그릴 때 사용할 문자들
GROUND_CHAR = "-"       # 일반 발판
SPIKE_CHAR = "^"        # 가시 발판
PLAYER_CHAR = "@"       # 플레이어
CEIL_CHAR = "v"         # 천장(위쪽 영역)
STAR_CHAR = "*"         # 별

# 스폰 관련 확률 및 제한
SPIKE_PROB = 0.2        # SAFE_SPIKE_DEPTH 아래에서는 발판이 가시일 확률
SAFE_SPIKE_DEPTH = 40   # 이 깊이 전까지는 가시 발판이 나오지 않음
STAR_PROB = 0.4         # 발판 하나당 별이 생성될 확률
STAR_VALUE = 50         # 별 하나당 점수

# 점수 저장용 파일 이름
SCORES_FILE = "TOP10.txt"

# 카메라 / 자동 스크롤 관련
CAM_FOLLOW_MAX = int(HEIGHT * 0.7)  # 플레이어가 화면 아래쪽 70% 를 넘으면 카메라가 따라 내려감
IDLE_SCROLL_BASE = 0.02             # 플레이어가 안 움직일 때 기본으로 내려가는 카메라 속도
IDLE_SCROLL_SCALE = 0.0005          # 깊이가 깊어질수록 자동 스크롤 속도가 점점 빨라지는 비율
IDLE_SCROLL_MAX = 0.2               # 자동 스크롤 속도의 최대값


# ==================================
# curses 출력 시 안전하게 문자 / 문자열 쓰기
# (범위를 벗어나도 에러 안 터지게)
# ==================================
def safe_addch(stdscr, y, x, ch, attr=0):
    """
    단일 문자 출력 (좌표가 화면 밖이면 예외를 무시)
    stdscr.addch()는 범위 밖에 찍으면 예외를 던지므로 try/except로 감싼 함수
    """
    try:
        stdscr.addch(int(y), int(x), ch, attr)
    except:
        pass

def safe_addstr(stdscr, y, x, s, attr=0):
    """
    문자열 출력 버전
    마찬가지로 좌표가 화면을 벗어나면 그냥 무시
    """
    try:
        stdscr.addstr(int(y), int(x), s, attr)
    except:
        pass


# ==================================
# SCORE SYSTEM (점수 저장 / 불러오기 / 갱신)
# ==================================
def load_scores():
    """
    TOP10.txt 파일에서 점수 목록을 읽어오는 함수.
    파일이 없으면 빈 리스트 반환.

    파일 형식:
    total depth star_score star_count name...
    """
    if not os.path.exists(SCORES_FILE):
        return []

    scores = []
    with open(SCORES_FILE, "r", encoding="utf-8") as f:
        for line in f:
            parts = line.strip().split()
            # 최소 5개(총점, 깊이, 별점수, 별개수, 이름...) 는 있어야 유효한 기록
            if len(parts) < 5:
                continue
            total = int(parts[0])
            depth = int(parts[1])
            star_score = int(parts[2])
            star_count = int(parts[3])
            # 이름은 공백이 포함될 수 있으므로 나머지를 합친다.
            name = " ".join(parts[4:])
            scores.append({
                "total": total,
                "depth": depth,
                "star_score": star_score,
                "star_count": star_count,
                "name": name,
            })

    # total 점수 기준으로 내림차순 정렬 후 상위 10개 반환
    scores.sort(key=lambda s: s["total"], reverse=True)
    return scores[:10]


def save_scores(scores):
    """
    점수 리스트를 total 기준으로 정렬하여 상위 10개만 파일에 저장.
    저장 이후 잘린 리스트를 다시 반환.
    """
    scores = sorted(scores, key=lambda s: s["total"], reverse=True)[:10]
    with open(SCORES_FILE, "w", encoding="utf-8") as f:
        for s in scores:
            f.write(
                f"{s['total']} {s['depth']} {s['star_score']} "
                f"{s['star_count']} {s['name']}\n"
            )
    return scores


def update_scores(total, depth, star_score, star_count, name):
    """
    새 점수를 기존 점수 파일에 반영하는 함수.
    1) 기존 점수들 로드
    2) 새 점수 append
    3) save_scores로 정렬 및 상위 10개만 저장
    """
    scores = load_scores()
    scores.append({
        "total": total,
        "depth": depth,
        "star_score": star_score,
        "star_count": star_count,
        "name": name,
    })
    scores = save_scores(scores)
    return scores


# ==================================
# PLATFORM GENERATION (발판 / 별 생성)
# ==================================
def generate_platforms(platforms, stars, next_y, cam_y):
    """
    카메라 위치 cam_y를 기준으로,
    화면 아래쪽 일정 범위까지 발판과 별을 생성하는 함수.

    platforms: 기존 발판 리스트 (수정됨)
    stars: 기존 별 리스트 (수정됨)
    next_y: 다음 발판을 생성할 기준 y 값 (아래로 내려가며 증가)
    cam_y: 현재 카메라의 세로 위치 (실수 혹은 정수)

    반환값: 갱신된 next_y
    """
    # cam_y + HEIGHT + 10 까지 발판을 미리 뽑아둔다.
    while next_y < cam_y + HEIGHT + 10:
        # 이전 발판과의 세로 간격(3~6칸)
        gap = random.randint(3, 6)
        next_y += gap

        # 발판 기본 폭 (5~10칸)
        base_w = random.randint(5, 10)

        # 일정 깊이 이후에는 확률적으로 가시 발판 생성
        if next_y > SAFE_SPIKE_DEPTH and random.random() < SPIKE_PROB:
            p_type = "spike"
            # 가시는 폭을 조금 줄여서 더 빡세게
            w = random.randint(3, base_w)
        else:
            p_type = "ground"
            w = base_w

        # 발판의 왼쪽 x 위치 (화면 안에 들어오도록)
        x = random.randint(0, max(0, WIDTH - w))

        # 발판 추가
        platforms.append({"x": x, "y": next_y, "w": w, "type": p_type})

          # 일반 발판 위에는 일정 확률로 별 생성
        if p_type == "ground" and random.random() < STAR_PROB:
            # 발판 안에서 조금 안쪽에 별 x 위치
            sx = x + random.randint(1, max(1, w - 2))
            # 발판 위쪽 2~4 칸 위에 별
            sy = next_y - random.randint(2, 4)
            if sy > 1:  # 너무 위 천장에 붙지 않게
                stars.append({"x": sx, "y": sy})

    return next_y


# ==================================
# TITLE SCREEN – BIG ASCII + COLOR WAVE
# ==================================
def title_screen(stdscr):
    """
    타이틀 화면:
    - 큰 ASCII 로고를 컬러 웨이브 효과로 출력
    - @ 캐릭터가 좌우로 흔들거리게 연출
    - ENTER 입력 시 True 반환 (게임 시작)
    - Q 입력 시 False 반환 (프로그램 종료)
    """
    curses.curs_set(0)   # 커서 숨기기
    stdscr.nodelay(True) # getch가 non-blocking 되도록
    stdscr.timeout(0)

    # 색상 쌍 초기화
    curses.start_color()
    curses.init_pair(1, curses.COLOR_CYAN, curses.COLOR_BLACK)
    curses.init_pair(2, curses.COLOR_MAGENTA, curses.COLOR_BLACK)
    curses.init_pair(3, curses.COLOR_YELLOW, curses.COLOR_BLACK)
    curses.init_pair(4, curses.COLOR_GREEN, curses.COLOR_BLACK)

    # ASCII 로고 (문자열 리스트)
    TITLE_ASCII = [
" __    __  .__   __.  _______   _______ .______     _______ .______    ______    __    __  .__   __.  _______  ",
"|  |  |  | |  \ |  | |       \ |   ____||   _  \   /  _____||   _  \  /  __  \  |  |  |  | |  \ |  | |       \ ",
"|  |  |  | |   \|  | |  .--.  ||  |__   |  |_)  | |  |  __  |  |_)  ||  |  |  | |  |  |  | |   \|  | |  .--.  |",
"|  |  |  | |  . `  | |  |  |  ||   __|  |      /  |  | |_ | |      / |  |  |  | |  |  |  | |  . `  | |  |  |  |",
"|  `--'  | |  |\   | |  '--'  ||  |____ |  |\  \  |  |__| | |  |\  \ |  `--'  | |  `--'  | |  |\   | |  '--'  |",
" \______/  |__| \__| |_______/ |_______|| _| `._\  \______| | _| `._\ \______/   \______/  |__| \__| |_______/ ",
    ]

    frame = 0  # 애니메이션 프레임 카운트

    while True:
        stdscr.erase()
        h, w = stdscr.getmaxyx()  # 현재 터미널 크기

        # ASCII 를 세로 가운데 정도에 위치시키기
        top = max(1, h // 2 - len(TITLE_ASCII) // 2 - 3)

        # 로고 출력
        for i, line in enumerate(TITLE_ASCII):
            # 줄마다 색이 조금씩 움직이는 웨이브 효과
            color_idx = 1 + ((i + frame // 4) % 3)
            attr = curses.color_pair(color_idx) | curses.A_BOLD
            # 가로 중앙 정렬
            x = max(0, (w - len(line)) // 2)
            safe_addstr(stdscr, top + i, x, line, attr)

        # @ 캐릭터가 좌우로 진동하는 연출
        amp = 12  # 진동 폭
        px = int(w // 2 + amp * math.sin(frame / 10.0))
        py = top + len(TITLE_ASCII) + 1
        safe_addch(stdscr, py, px, "@", curses.color_pair(4) | curses.A_BOLD)

        # 시작 안내 문구 (깜빡이게)
        prompt = "PRESS ENTER TO START"
        if (frame // 8) % 2 == 0:
            safe_addstr(
                stdscr,
                py + 2,
                max(0, (w - len(prompt)) // 2),
                prompt,
                curses.color_pair(3) | curses.A_BOLD,
            )

        # 종료 안내
        tip = "(Q = Quit)"
        safe_addstr(
            stdscr,
            py + 4,
            max(0, (w - len(tip)) // 2),
            tip,
            curses.color_pair(2),
        )

        stdscr.refresh()

        # 키 입력 처리
        key = stdscr.getch()
        if key in (ord('\n'), ord('\r')):  # 엔터 = 시작
            stdscr.nodelay(True)
            stdscr.timeout(0)
            return True
        if key in (ord('q'), ord('Q')):    # Q = 종료
            return False

        frame += 1
        time.sleep(0.08)  # 타이틀 화면 프레임 속도


# ==================================
# MAIN GAME LOOP
# ==================================
def run_game(stdscr):
    """
    실제 게임 한 판을 진행하는 메인 루프.
    - 플레이어 초기화
    - 발판/별 생성 및 갱신
    - 카메라 스크롤 / 충돌 / 점수 계산
    - 죽으면 점수 저장 여부 묻고, 다시 하기/그만하기 리턴
      - 다시 하기는 True, 그만하기는 False 반환
    """
    curses.curs_set(0)
    stdscr.nodelay(True)   # 입력을 논블로킹으로
    stdscr.timeout(0)

    # 색상 설정 (HUD / 점수표용)
    curses.start_color()
    curses.init_pair(1, curses.COLOR_YELLOW, curses.COLOR_BLACK)   # NAME 표시 색
    curses.init_pair(2, curses.COLOR_GREEN, curses.COLOR_BLACK)    # NEW SCORE(총점) 강조 색

    # 기존 최고 점수 로드 (없으면 0)
    scores = load_scores()
    best_total = scores[0]["total"] if scores else 0

    # 플레이어 초기 위치/속도
    px = WIDTH // 2   # x좌표 (정수)
    py = 2.0          # y좌표 (실수) - 아래로 갈수록 값이 커짐
    vy = 0.0          # 세로 속도

    # 발판과 별 리스트
    platforms = []
    stars = []
    next_platform_y = 4  # 다음 발판을 생성할 기준 y

    # 시작 시 발판 하나 수동으로 생성
    platforms.append({"x": 10, "y": 4, "w": 8, "type": "ground"})
    # 그 아래로 자동 생성
    next_platform_y = generate_platforms(platforms, stars, next_platform_y, 0)

    alive = True      # 플레이어 생존 여부
    cam_y = 0.0       # 카메라의 세로 위치 (실수)

    # 점수 관련
    max_depth = py    # 플레이어가 내려간 가장 깊은 y 위치
    star_score = 0    # 별로 얻은 점수
    star_count = 0    # 먹은 별 개수

    # ----------- 메인 게임 루프 -----------
    while alive:
        # 깊이 갱신 (더 아래로 내려갔을 경우만)
        if py > max_depth:
            max_depth = py
        depth_score = int(max_depth)      # 깊이를 정수로 반올림해서 점수화
        total_score = depth_score + star_score  # 총점 = 깊이점수 + 별점수

        moved = False  # 이번 프레임에 플레이어가 좌우/점프 행동을 했는지 여부

        # ---- 입력 처리 (버퍼에 쌓인 키를 다 소비) ----
        while True:
            key = stdscr.getch()
            if key == -1:
                break  # 입력 없음

            if key in (ord('q'), ord('Q')):
                # 게임 도중 Q 누르면 즉시 게임 함수 종료 (False)
                return False

            elif key in (curses.KEY_LEFT, ord('a')):
                # 왼쪽 이동
                px -= 1
                moved = True

            elif key in (curses.KEY_RIGHT, ord('d')):
                # 오른쪽 이동
                px += 1
                moved = True

            elif key == ord(' '):
                # 스페이스 = 점프
                # 현재 캐릭터가 "발판 위"에 있을 때만 점프 허용
                on_platform = False
                for p in platforms:
                    # 발판 y 바로 위에 플레이어가 있는지 확인
                    if int(py)+1 == p["y"] and p["x"] <= px <= p["x"]+p["w"]-1:
                        on_platform = True
                        break
                if on_platform:
                    vy = JUMP_VEL  # 위로 점프 속도
                    moved = True

        # x 좌표 화면 밖으로 나가지 않게 제한
        px = max(0, min(px, WIDTH-1))

        # ---- 물리 연산 (중력 적용 & 이동) ----
        prev_y = py        # 이전 프레임의 y (충돌 체크용)
        vy += GRAVITY      # 아래로 속도 증가
        py += vy           # 위치 갱신
        sy = py - cam_y    # 카메라 기준 플레이어의 화면 내 y좌표(실수)

        # ---- 자동 스크롤 속도 계산 ----
        # 플레이어가 움직이지 않을 때, 맵이 조금씩 내려가게 만들어
        # 가만히 서 있어도 언젠가는 죽도록 유도
        idle_scroll = IDLE_SCROLL_BASE + min(
            IDLE_SCROLL_MAX,
            max_depth * IDLE_SCROLL_SCALE
        )

        # ---- 카메라 따라가기 / 자동 스크롤 ----
        if sy > CAM_FOLLOW_MAX:
            # 플레이어가 화면 아래쪽 70% 기준보다 더 내려가면
            # 카메라를 플레이어를 따라 더 내려줌
            cam_y = py - CAM_FOLLOW_MAX
        else:
            # 플레이어가 얌전히 있으면 카메라가 서서히 내려와서
            # 위에서부터 압박해오는 느낌을 줌
            if not moved:
                cam_y += idle_scroll

        # 카메라가 위로 올라가지는 않도록(음수 방지)
        if cam_y < 0:
            cam_y = 0

        cam_y_int = int(cam_y)            # 그릴 때 사용할 정수 버전 카메라 y
        sy_player = int(py - cam_y_int)   # 플레이어의 화면상 y(정수)

        # ---- 발판과 충돌 처리 (낙하 중일 때만) ----
        if vy >= 0:
            landed = None     # 실제로 착지한 발판
            closest = None    # 플레이어 아래 가장 가까운 발판의 '위쪽' y

            for p in platforms:
                # x 범위에 들어오는 발판만 체크
                if not (p["x"] <= px <= p["x"] + p["w"] - 1):
                    continue
                top = p["y"] - 1  # 발판 바로 위칸의 y
                # 지난 프레임 위치(prev_y)에서 현재 위치(py) 사이에
                # 이 top이 들어오면 '통과하면서 착지한 것'
                if prev_y <= top <= py:
                    # 가장 위(작은 y)에 있는 발판 기준으로 선택
                    if closest is None or top < closest:
                        closest = top
                        landed = p

            if landed:
                if landed["type"] == "spike":
                    # 가시 발판이면 즉사
                    alive = False
                else:
                    # 일반 발판이면 그 위에 올려놓고 속도 0
                    py = closest
                    vy = 0
                    sy_player = int(py - cam_y_int)

        # ---- 별 먹기 처리 ----
        eaten = []
        for s in stars:
            # x 좌표가 같고, 이번 프레임 이동 경로 사이에 별이 있는 경우
            if int(s["x"]) == int(px) and min(prev_y,py) <= s["y"] <= max(prev_y,py):
                eaten.append(s)
                star_score += STAR_VALUE  # 별 점수 추가
                star_count += 1           # 별 개수 카운트
        # 먹은 별은 리스트에서 제거
        for s in eaten:
            if s in stars:
                stars.remove(s)

        # ---- 화면 밖으로 떨어졌는지 체크 ----
        if sy_player <= 0:      # 위로 밀려서 나간 경우(천장에 닿음)
            alive = False
        if sy_player >= HEIGHT: # 화면 아래로 떨어진 경우
            alive = False

        # ---- 새로운 발판/별 생성 & 오래된 것 제거 ----
        next_platform_y = generate_platforms(platforms, stars, next_platform_y, cam_y_int)
        # 카메라 위쪽 2줄 이상 벗어난 발판/별은 제거해서 리스트 크기 관리
        platforms = [p for p in platforms if p["y"] > cam_y_int - 2]
        stars = [s for s in stars if s["y"] > cam_y_int - 2]

        # ---- 화면 그리기 ----
        stdscr.erase()

        # 1) 천장 라인(항상 화면 위에 그려짐)
        for x in range(WIDTH):
            safe_addch(stdscr, 0, x, CEIL_CHAR)

        # 2) 발판 그리기
        for p in platforms:
            sy_p = p["y"] - cam_y_int  # 화면 기준 y
            if 0 <= sy_p < HEIGHT:
                ch = SPIKE_CHAR if p["type"] == "spike" else GROUND_CHAR
                for xx in range(p["x"], p["x"]+p["w"]):
                    safe_addch(stdscr, sy_p, xx, ch)
        # 3) 별 그리기
        for s in stars:
            sy_s = s["y"] - cam_y_int
            if 0 <= sy_s < HEIGHT:
                safe_addch(stdscr, sy_s, s["x"], STAR_CHAR)

        # 4) 플레이어 그리기
        if 0 <= sy_player < HEIGHT:
            safe_addch(stdscr, sy_player, px, PLAYER_CHAR)

        # 5) HUD(점수 표시) 위치 계산
        term_h, term_w = stdscr.getmaxyx()
        hud_x = WIDTH + 2  # 기본적으로 게임 영역 오른쪽 옆에 표시
        # 터미널이 너무 좁으면 HUD를 조금 왼쪽으로
        if hud_x + 20 >= term_w:
            hud_x = WIDTH - 12

        # 6) HUD 그리기
        safe_addstr(stdscr, 1, hud_x, f"Dist : {depth_score}")
        safe_addstr(stdscr, 2, hud_x, f"Stars: {star_count} ({star_score})")
        safe_addstr(stdscr, 3, hud_x, "Total:", curses.A_BOLD)
        safe_addstr(stdscr, 3, hud_x + 7, f"{total_score}", curses.color_pair(2)|curses.A_BOLD)
        safe_addstr(stdscr, 4, hud_x, f"Best : {best_total}")

        stdscr.refresh()
        time.sleep(0.05)  # 게임 프레임 속도 (값 낮추면 더 빠름)

    # ---- 여기까지 왔으면 alive=False, 즉 사망 ----
    total_score = depth_score + star_score

    # 입력을 다시 blocking 모드로 바꿔서
    # 점수 저장 묻는 화면에서 편하게 입력 받기
    stdscr.nodelay(False)
    stdscr.timeout(-1)
    stdscr.erase()
    cy = HEIGHT // 2
    term_h, term_w = stdscr.getmaxyx()

    # 점수 저장 여부 묻기
    msg = "Save your score? (Y/N)"
    safe_addstr(stdscr, cy, max(0,(term_w - len(msg))//2), msg)
    stdscr.refresh()

    choice = None  # True = 저장, False = 저장 안 함
    while choice is None:
        k = stdscr.getch()
        if k in (ord('y'),ord('Y')):
            choice = True
        elif k in (ord('n'),ord('N')):
            choice = False

    # ---- 이름 입력 & 점수 저장 ----
    if choice:
        while True:
            stdscr.erase()
            prompt = "NAME (max 10 chars) : "
            px_n = max(0, (term_w - len(prompt) - 10)//2)
            safe_addstr(stdscr, cy, px_n, prompt)

            curses.echo()  # 입력된 글자 보이게
            raw = stdscr.getstr(cy, px_n + len(prompt), 10)  # 최대 10 글자
            curses.noecho()
            try:
                name = raw.decode("utf-8")
            except:
                name = ""

            name = name.strip()
            if name != "":
                break

            # 빈 이름이면 에러 메시지 띄우고 다시 시도
            safe_addstr(stdscr, cy+2, max(0,(term_w-24)//2), "Name cannot be empty!")
            safe_addstr(stdscr, cy+3, max(0,(term_w-26)//2), "Press any key...")
            stdscr.refresh()
            stdscr.getch()

