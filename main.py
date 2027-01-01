#!/usr/bin/env python3
"""
HIGH KID - discord username generator and checker
single-file terminal application.

- in-memory settings only (no config files, no logs, no folders)
- cinematic waterfall + zoom startup, matching shutdown
- length presets 4L / 4C / 5C / 6C / 7C / 8C / custom
- direct, paced availability checks that honour HTTP 429 Retry-After
- Q or Ctrl+C stops a run and keeps partial results
"""

import importlib.util
import os
import random
import shutil
import string
import subprocess
import sys
import time
from pathlib import Path

APP_NAME = "HIGH KID"
VERSION = "3.0"


# --------------------------------------------------------------------------
# dependency bootstrap (requests only)
# --------------------------------------------------------------------------
def ensure_dependencies():
    if importlib.util.find_spec("requests") is not None:
        return
    print(f"[{APP_NAME}] installing missing package: requests")
    cmd = [sys.executable, "-m", "pip", "install", "--user", "requests"]
    try:
        subprocess.check_call(cmd)
    except subprocess.CalledProcessError:
        try:
            subprocess.check_call([sys.executable, "-m", "ensurepip", "--upgrade"])
            subprocess.check_call(cmd)
        except subprocess.CalledProcessError:
            print(f"[{APP_NAME}] install failed. run manually: {' '.join(cmd)}")
            sys.exit(1)


ensure_dependencies()

import getpass  # noqa: E402
import requests  # noqa: E402


# --------------------------------------------------------------------------
# terminal privileges and basic helpers
# --------------------------------------------------------------------------
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
REV = "\033[7m"

CLEAR_SCREEN = "\033[2J\033[H"
CLEAR_LINE = "\r\033[K"
HIDE_CURSOR = "\033[?25l"
SHOW_CURSOR = "\033[?25h"

ANIM_FPS = 30

SESSION = {
    "started": time.time(),
    "runs": 0,
    "generated": 0,
    "checked": 0,
    "available": 0,
}


def enable_ansi():
    """turn on virtual-terminal processing and utf-8 output on windows."""
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if os.name != "nt":
        return
    os.system("")
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:
        pass


def clear_screen():
    sys.stdout.write(CLEAR_SCREEN)
    sys.stdout.flush()


def get_cols():
    try:
        return shutil.get_terminal_size((100, 30)).columns
    except Exception:
        return 100


def get_rows():
    try:
        return shutil.get_terminal_size((100, 30)).lines
    except Exception:
        return 30


def center_lines(lines):
    cols = get_cols()
    out = []
    for line in lines:
        lead = " " * max(0, (cols - len(line)) // 2)
        out.append(lead + line)
    return out


def print_centered(text, style=""):
    cols = get_cols()
    lead = " " * max(0, (cols - len(text)) // 2)
    if style:
        print(f"{lead}{style}{text}{RESET}")
    else:
        print(lead + text)


def pause(prompt="  enter to continue..."):
    try:
        input("\n" + prompt)
    except EOFError:
        pass


def ask_int(prompt, default):
    raw = input(prompt).strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        print(f"  not an integer, keeping {default}")
        return default


def ask_float(prompt, default):
    raw = input(prompt).strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        print(f"  not a number, keeping {default}")
        return default


def clamp_int(value, low, high, fallback):
    if value < low:
        return fallback
    if value > high:
        return high
    return value


# --------------------------------------------------------------------------
# panel drawing (clean ascii/box-drawing layout)
# --------------------------------------------------------------------------
PANEL_TARGET = 70


def fit_width():
    cols = get_cols()
    return max(50, min(PANEL_TARGET, cols - 2))


def pad(text, width):
    return str(text)[:width].ljust(width)


def panel(title, body_lines, width=None):
    width = width or fit_width()
    inner = width - 4
    lines = []
    if title:
        label = f" {title} "
        free = max(0, width - 2 - len(label))
        left = free // 2
        right = free - left
        lines.append("┌" + "─" * left + label + "─" * right + "┐")
    else:
        lines.append("┌" + "─" * (width - 2) + "┐")
    for line in body_lines:
        lines.append("│ " + pad(line, inner) + " │")
    lines.append("└" + "─" * (width - 2) + "┘")
    return lines


def print_panel(title, body_lines):
    lines = panel(title, body_lines)
    cols = get_cols()
    lead = " " * max(0, (cols - len(lines[0])) // 2)
    for line in lines:
        print(lead + line)


# --------------------------------------------------------------------------
# typography - 7 row block font for the brand
# --------------------------------------------------------------------------
FONT = {
    "H": ["#   #", "#   #", "#   #", "#####", "#   #", "#   #", "#   #"],
    "I": ["#####", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "#####"],
    "G": [" ####", "#    ", "#    ", "# ###", "#   #", "#   #", " ####"],
    "K": ["#   #", "#  # ", "# #  ", "##   ", "# #  ", "#  # ", "#   #"],
    "D": ["#### ", "#   #", "#   #", "#   #", "#   #", "#   #", "#### "],
    " ": ["  ", "  ", "  ", "  ", "  ", "  ", "  "],
}

BITMAP_CACHE = {}


def build_text_bitmap(word="HIGH KID"):
    if word in BITMAP_CACHE:
        return BITMAP_CACHE[word]
    glyphs = [FONT[ch] for ch in word]
    rows = []
    for r in range(7):
        rows.append(" ".join(g[r] for g in glyphs))
    width = max(len(row) for row in rows)
    rows = [row.ljust(width) for row in rows]
    BITMAP_CACHE[word] = rows
    return rows


def logo_lines():
    return [row.replace("#", "█") for row in build_text_bitmap()]


# --------------------------------------------------------------------------
# waterfall animation + text overlay
# --------------------------------------------------------------------------
STREAM_CHARS = "01<>[]{}#$%&@*+=/\\|"


class Waterfall:
    def __init__(self, rows, cols):
        self.rows = rows
        self.cols = cols
        self.streams = [self._make_stream(c, start_random=True) for c in range(cols)]

    def _make_stream(self, col, start_random=False):
        length = random.randint(6, 18)
        speed = random.uniform(0.25, 0.75)
        chars = "".join(random.choice(STREAM_CHARS) for _ in range(length + 1))
        if start_random:
            y = random.uniform(-length, self.rows)
        else:
            y = -random.uniform(0, 14)
        return {
            "col": col,
            "y": y,
            "speed": speed,
            "length": length,
            "chars": chars,
            "threshold": random.random(),
        }

    def step(self):
        for idx, stream in enumerate(self.streams):
            stream["y"] += stream["speed"]
            if stream["y"] - stream["length"] > self.rows:
                self.streams[idx] = self._make_stream(idx)

    def draw(self, grid, density=1.0):
        rows = self.rows
        for stream in self.streams:
            if stream["threshold"] > density:
                continue
            head = int(stream["y"])
            length = stream["length"]
            col = stream["col"]
            chars = stream["chars"]
            for d in range(length + 1):
                r = head - d
                if r < 0 or r >= rows:
                    continue
                if d == 0:
                    grid[r][col] = chars[0]
                elif d <= length * 0.5:
                    grid[r][col] = chars[d % len(chars)]
                elif d <= length * 0.85:
                    grid[r][col] = ".:"[(d + col) % 2]


def overlay_bitmap(grid, bitmap, rows, cols, scale=1.0, thresholds=None,
                   progress=1.0, char="█"):
    bh = len(bitmap)
    bw = max(len(r) for r in bitmap)
    out_h = max(1, int(round(bh * scale)))
    out_w = max(1, int(round(bw * scale)))
    top = (rows - out_h) // 2
    left = (cols - out_w) // 2
    for oy in range(out_h):
        sr = min(bh - 1, int(oy / scale))
        row = bitmap[sr]
        for ox in range(out_w):
            sc = min(bw - 1, int(ox / scale))
            if sc >= len(row) or row[sc] != "#":
                continue
            if thresholds is not None and thresholds[sr][sc] > progress:
                continue
            gr = top + oy
            gc = left + ox
            if 0 <= gr < rows and 0 <= gc < cols:
                grid[gr][gc] = char


def ease_out(x):
    x = min(1.0, max(0.0, x))
    return 1.0 - (1.0 - x) ** 3


def animation_size():
    return max(40, get_cols() - 1), max(15, get_rows() - 1)


def write_frame(grid):
    body = "\n".join("".join(row) + "\033[K" for row in grid)
    sys.stdout.write("\033[H" + body)
    sys.stdout.flush()


def startup_animation():
    """waterfall -> reveal HIGH KID -> zoom toward the viewer."""
    try:
        if not sys.stdout.isatty():
            return
    except Exception:
        return

    cols, rows = animation_size()
    fall = Waterfall(rows, cols)
    bitmap = build_text_bitmap()
    bitmap_w = len(bitmap[0])
    thresholds = [
        [random.uniform(0.06, 1.0) for _ in range(bitmap_w)]
        for _ in range(len(bitmap))
    ]

    build_end = 1.45
    reveal_end = 2.55
    hold_end = 3.05
    frame_time = 1.0 / ANIM_FPS

    max_scale = max(3.2, (cols / bitmap_w) * 1.25)
    scales = [1.0]
    s = 1.0
    while s < max_scale:
        s *= 1.22
        scales.append(s)
    zoom_frame_dt = 0.11
    zoom_total = zoom_frame_dt * len(scales)
    total_time = hold_end + zoom_total

    sys.stdout.write(HIDE_CURSOR)
    clear_screen()
    try:
        start = time.perf_counter()
        while True:
            if poll_key() is not None:
                break
            t = time.perf_counter() - start
            if t >= total_time:
                break
            frame_start = time.perf_counter()

            density = 0.0
            reveal_progress = 1.0
            scale = 1.0
            draw_text = False
            use_thresholds = None

            if t < build_end:
                density = 0.16 + 0.84 * ease_out(t / build_end)
            elif t < reveal_end:
                p = (t - build_end) / (reveal_end - build_end)
                density = 1.0 - 0.42 * ease_out(p)
                reveal_progress = ease_out(p)
                use_thresholds = thresholds
                draw_text = True
            elif t < hold_end:
                density = 0.58
                draw_text = True
            else:
                p = (t - hold_end) / zoom_total
                density = max(0.0, 0.5 * (1.0 - p * 1.4))
                idx = min(len(scales) - 1, int((t - hold_end) / zoom_frame_dt))
                scale = scales[idx]
                draw_text = True

            grid = [[" "] * cols for _ in range(rows)]
            fall.step()
            if density > 0.01:
                fall.draw(grid, density)
            if draw_text:
                overlay_bitmap(
                    grid, bitmap, rows, cols, scale,
                    use_thresholds, reveal_progress, char="█",
                )
            write_frame(grid)

            elapsed = time.perf_counter() - frame_start
            if elapsed < frame_time:
                time.sleep(frame_time - elapsed)
    finally:
        sys.stdout.write(SHOW_CURSOR)
        sys.stdout.flush()
        clear_screen()


def shutdown_animation():
    """matching close: streams thin out and fade from the brand."""
    try:
        if not sys.stdout.isatty():
            return
    except Exception:
        return

    cols, rows = animation_size()
    fall = Waterfall(rows, cols)
    bitmap = build_text_bitmap()
    frame_time = 1.0 / ANIM_FPS
    duration = 1.15

    sys.stdout.write(HIDE_CURSOR)
    clear_screen()
    try:
        start = time.perf_counter()
        while True:
            if poll_key() is not None:
                break
            t = time.perf_counter() - start
            if t >= duration:
                break
            frame_start = time.perf_counter()
            p = t / duration
            density = max(0.0, 0.80 * (1.0 - p))
            grid = [[" "] * cols for _ in range(rows)]
            fall.step()
            if density > 0.01:
                fall.draw(grid, density)
            overlay_bitmap(grid, bitmap, rows, cols, 1.0, None, 1.0, char="█")
            write_frame(grid)
            elapsed = time.perf_counter() - frame_start
            if elapsed < frame_time:
                time.sleep(frame_time - elapsed)
    finally:
        sys.stdout.write(SHOW_CURSOR)
        sys.stdout.flush()
        clear_screen()


# --------------------------------------------------------------------------
# keyboard polling and stop handling
# --------------------------------------------------------------------------
def poll_key():
    """return a pressed key without blocking, or None."""
    if os.name == "nt":
        try:
            import msvcrt

            if not msvcrt.kbhit():
                return None
            ch = msvcrt.getwch()
            if ch in ("\x00", "\xe0"):
                msvcrt.getwch()
                return None
            return ch
        except Exception:
            return None
    try:
        import select

        ready, _, _ = select.select([sys.stdin], [], [], 0)
        if ready:
            return sys.stdin.read(1)
    except Exception:
        return None
    return None


def should_stop():
    key = poll_key()
    return bool(key and key.lower() == "q")


def interruptible_sleep(seconds):
    end = time.time() + seconds
    while time.time() < end:
        if should_stop():
            return True
        time.sleep(0.05)
    return False


# --------------------------------------------------------------------------
# in-memory settings
# --------------------------------------------------------------------------
PRESETS = ("4L", "4C", "5C", "6C", "7C", "8C", "CUSTOM")

DEFAULT_SETTINGS = {
    "token": "",
    "preset": "4C",
    "custom_length": 5,
    "count": 125,
    "delay_min": 0.5,
    "delay_max": 0.7,
    "timeout": 5,
    "retries": 2,
}


def default_settings():
    cfg = dict(DEFAULT_SETTINGS)
    env_token = os.environ.get("DISCORD_TOKEN", "").strip()
    if env_token:
        cfg["token"] = env_token
    return cfg


# --------------------------------------------------------------------------
# length presets and username generation
# --------------------------------------------------------------------------
ALPHABET_LETTERS = string.ascii_lowercase
ALPHABET_CHARS = string.ascii_lowercase + string.digits + "_"


def resolve_preset(cfg):
    """return (length, letters_only) for the active preset."""
    preset = str(cfg.get("preset", "4C")).upper()
    if preset == "4L":
        return 4, True
    if preset in ("4C", "5C", "6C", "7C", "8C"):
        return int(preset[0]), False
    length = clamp_int(int(cfg.get("custom_length", 5)), 2, 32, 5)
    return length, False


def preset_display(cfg):
    preset = str(cfg.get("preset", "4C")).upper()
    length, letters = resolve_preset(cfg)
    if preset == "CUSTOM":
        label = f"custom {length}C"
    elif preset == "4L":
        label = "4L"
    else:
        label = preset
    return label, length, letters


def iter_usernames(length, letters_only, count):
    """yield up to `count` unique usernames of exactly `length` characters."""
    alphabet = ALPHABET_LETTERS if letters_only else ALPHABET_CHARS
    seen = set()
    produced = 0
    attempts = 0
    limit = max(count * 50, 1000)
    while produced < count and attempts < limit:
        attempts += 1
        name = "".join(random.choices(alphabet, k=length))
        if name in seen:
            continue
        seen.add(name)
        produced += 1
        yield name


# --------------------------------------------------------------------------
# availability checker (rate-limit compliant, no proxies, no bypass)
# --------------------------------------------------------------------------
ENDPOINTS = [
    "https://discord.com/api/v9/unique-username/username-attempt",
    "https://discord.com/api/v9/users/@me/pomelo-attempt",
]

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def parse_retry_after(response, base_delay=1.0):
    wait = None
    try:
        data = response.json()
        if isinstance(data, dict) and isinstance(data.get("retry_after"), (int, float)):
            wait = float(data["retry_after"])
    except ValueError:
        pass
    if wait is None:
        header = response.headers.get("Retry-After")
        if header:
            try:
                wait = float(header)
            except ValueError:
                wait = None
    if wait is None:
        wait = base_delay
    return max(0.5, wait + 0.4 + random.uniform(0.0, 0.5))


class Checker:
    def __init__(self, config):
        self.token = str(config.get("token", "")).strip()
        self.timeout = float(config.get("timeout", 5))
        self.retries = int(config.get("retries", 2))
        self.auth_failed = False
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": DEFAULT_UA,
                "Accept": "*/*",
                "Accept-Language": "en-US,en;q=0.9",
                "Content-Type": "application/json",
                "Origin": "https://discord.com",
                "Referer": "https://discord.com/channels/@me",
            }
        )

    def _auth_headers(self):
        headers = {}
        if self.token:
            headers["Authorization"] = self.token
        return headers

    def _post(self, username):
        response = None
        for endpoint in ENDPOINTS:
            response = self.session.post(
                endpoint,
                json={"username": username},
                headers=self._auth_headers(),
                timeout=self.timeout,
            )
            if response.status_code != 404:
                return response
        return response

    def check(self, username):
        """return (status, detail).

        status is one of: available, unavailable, unknown, error
        """
        for attempt in range(self.retries + 1):
            try:
                response = self._post(username)
            except requests.RequestException:
                time.sleep(min(1.0 + attempt, 4.0))
                continue

            if response is None:
                return "unknown", "no response"

            if response.status_code == 429:
                time.sleep(parse_retry_after(response))
                continue

            if response.status_code in (200, 201):
                try:
                    data = response.json()
                except ValueError:
                    return "unknown", "invalid json"
                taken = data.get("taken") if isinstance(data, dict) else None
                if taken is True:
                    return "unavailable", "taken"
                if taken is False:
                    return "available", "free"
                return "unknown", "no availability flag"

            if response.status_code in (401, 403):
                self.auth_failed = True
                return "error", f"auth rejected ({response.status_code})"

            if response.status_code in (400, 422):
                return "unknown", "rejected input"

            if response.status_code == 404:
                return "unknown", "endpoint not found"

            if response.status_code >= 500:
                time.sleep(min(1.5 * (attempt + 1), 6.0))
                continue

            return "unknown", f"http {response.status_code}"

        return "unknown", "retries exhausted"


# --------------------------------------------------------------------------
# run screen
# --------------------------------------------------------------------------
def render_status(done, total, results, current):
    bar_width = 22
    ratio = (done / total) if total else 1.0
    filled = int(round(bar_width * ratio))
    bar = "█" * filled + "░" * (bar_width - filled)
    line = (
        f"  [{bar}] {done:>3}/{total:<3}  "
        f"ok {len(results['available']):>3}  "
        f"no {len(results['unavailable']):>3}  "
        f"? {len(results['unknown']):>3}  "
        f"{current}"
    )
    cols = get_cols()
    if len(line) > cols:
        line = line[:cols]
    sys.stdout.write("\r" + line + "\033[K")
    sys.stdout.flush()


def run_check(cfg):
    length, letters_only = resolve_preset(cfg)
    label, _, _ = preset_display(cfg)
    count = int(cfg["count"])
    if count < 1:
        print("  count must be at least 1.")
        return None

    checker = Checker(cfg)
    results = {"available": [], "unavailable": [], "unknown": [], "error": []}
    generated = []
    done = 0
    stop_reason = None

    dmin = max(0.0, float(cfg["delay_min"]))
    dmax = max(0.0, float(cfg["delay_max"]))
    if dmax < dmin:
        dmin, dmax = dmax, dmin

    charset = "letters only" if letters_only else "a-z 0-9 _"
    clear_screen()
    print()
    print_centered("H I G H   K I D", BOLD)
    print_centered("live run", DIM)
    print()
    print_panel(
        "RUN",
        [
            f"  preset     {label}  ({length} chars, {charset})",
            f"  count      {count:<10} pacing    {dmin:.2f} - {dmax:.2f} s",
            f"  timeout    {str(cfg['timeout']) + ' s':<10} retries   {cfg['retries']}",
            "  stop       press Q or Ctrl+C  (partial results kept)",
        ],
    )
    print()
    if not checker.token:
        print(f"  {BOLD}token missing - checks will be rejected.{RESET}")
        print()

    sys.stdout.write(HIDE_CURSOR)
    try:
        for name in iter_usernames(length, letters_only, count):
            if should_stop():
                stop_reason = "q"
                break

            generated.append(name)
            try:
                status, detail = checker.check(name)
            except KeyboardInterrupt:
                results["unknown"].append((name, "interrupted"))
                done += 1
                stop_reason = "ctrl-c"
                break

            results[status].append((name, detail))
            done += 1

            if status == "available":
                sys.stdout.write(CLEAR_LINE)
                print(f"  {BOLD}[+] available{RESET}  {name}")
                sys.stdout.flush()
            elif status == "error":
                sys.stdout.write(CLEAR_LINE)
                print(f"  {BOLD}[!] {detail}{RESET}  {name}")
                sys.stdout.flush()

            render_status(done, count, results, name)

            if checker.auth_failed:
                sys.stdout.write("\n")
                print("  [!] auth rejected - stopping. check your token.")
                stop_reason = "auth"
                break

            if done < count:
                try:
                    if interruptible_sleep(random.uniform(dmin, dmax)):
                        stop_reason = "q"
                        break
                except KeyboardInterrupt:
                    stop_reason = "ctrl-c"
                    break
    except KeyboardInterrupt:
        stop_reason = "ctrl-c"
    finally:
        sys.stdout.write("\n" + SHOW_CURSOR)
        sys.stdout.flush()

    if stop_reason == "q":
        print(f"  stopped by Q - {done} of {count} checked.")
    elif stop_reason == "ctrl-c":
        print(f"  interrupted - {done} of {count} checked.")
    elif stop_reason == "auth":
        print("  stopped on auth error.")
    elif done < count:
        print(f"  pool exhausted - {done} unique names generated.")
    else:
        print(f"  complete - {done} checked.")

    SESSION["runs"] += 1
    SESSION["generated"] += len(generated)
    SESSION["checked"] += done
    SESSION["available"] += len(results["available"])

    return {
        "results": results,
        "generated": len(generated),
        "checked": done,
        "total": count,
        "stopped": stop_reason,
    }


def show_results(run):
    if not run:
        return
    results = run["results"]
    clear_screen()
    print()
    print_centered("H I G H   K I D", BOLD)
    print_centered("results", DIM)
    print()

    summary = [
        f"  generated    {run['generated']}",
        f"  checked      {run['checked']}",
        f"  available    {len(results['available'])}",
        f"  unavailable  {len(results['unavailable'])}",
        f"  unknown      {len(results['unknown'])}",
    ]
    if results["error"]:
        summary.append(f"  errors       {len(results['error'])}")
    print_panel("SUMMARY", summary)
    print()

    if results["available"]:
        print_panel("AVAILABLE", ["  " + name for name, _ in results["available"]])
        print()

    if results["unknown"]:
        lines = [f"  {name}  ({detail})" for name, detail in results["unknown"]]
        shown = lines[:16]
        print_panel("UNKNOWN", shown)
        if len(lines) > len(shown):
            print(f"  ... and {len(lines) - len(shown)} more")
        print()

    if results["error"]:
        lines = [f"  {name}  ({detail})" for name, detail in results["error"]]
        print_panel("ERRORS", lines[:10])
        print()


# --------------------------------------------------------------------------
# menus
# --------------------------------------------------------------------------
def draw_small_header(subtitle):
    clear_screen()
    print()
    print_centered("H I G H   K I D", BOLD)
    print_centered(subtitle, DIM)
    print()


def edit_token(cfg):
    print()
    print("  paste your discord user token below (hidden input).")
    try:
        token = getpass.getpass("  token > ").strip()
    except Exception:
        token = ""
    if token:
        cfg["token"] = token
        print("  token set for this session.")
    else:
        print("  empty, unchanged.")


def length_menu(cfg):
    while True:
        draw_small_header("length preset")
        label, length, letters = preset_display(cfg)
        charset = "letters only" if letters else "a-z 0-9 _"
        print_panel(
            "LENGTH",
            [
                f"  current    {label}  ->  {length} chars  ({charset})",
                "",
                "  [1]  4L     four letters only",
                "  [2]  4C     four characters",
                "  [3]  5C     five characters",
                "  [4]  6C     six characters",
                "  [5]  7C     seven characters",
                "  [6]  8C     eight characters",
                "  [7]  custom length (2-32)",
                "  [0]  back",
            ],
        )
        print()
        choice = input("  high kid > ").strip().lower()
        mapping = {
            "1": "4L",
            "2": "4C",
            "3": "5C",
            "4": "6C",
            "5": "7C",
            "6": "8C",
        }
        if choice == "0":
            return
        if choice in mapping:
            cfg["preset"] = mapping[choice]
            print(f"  preset set to {cfg['preset']}.")
            pause()
        elif choice == "7":
            value = ask_int("  length [2-32]: ", int(cfg.get("custom_length", 5)))
            if 2 <= value <= 32:
                cfg["preset"] = "CUSTOM"
                cfg["custom_length"] = value
                print(f"  custom length set to {value}.")
            else:
                print("  out of range, unchanged.")
            pause()


def settings_menu(cfg):
    while True:
        draw_small_header("settings")
        print_panel(
            "SETTINGS",
            [
                f"  token      {'set' if cfg['token'] else '(empty)'}",
                f"  count      {cfg['count']}",
                f"  delay      {cfg['delay_min']} - {cfg['delay_max']} s",
                f"  timeout    {cfg['timeout']} s",
                f"  retries    {cfg['retries']}",
                "",
                "  [1]  edit token",
                "  [2]  count",
                "  [3]  delay range",
                "  [4]  timeout / retries",
                "  [0]  back",
            ],
        )
        print()
        choice = input("  high kid > ").strip()
        if choice == "0":
            return
        if choice == "1":
            edit_token(cfg)
        elif choice == "2":
            value = ask_int(f"  count [{cfg['count']}]: ", int(cfg["count"]))
            cfg["count"] = clamp_int(value, 1, 5000, int(cfg["count"]))
        elif choice == "3":
            dmin = ask_float(f"  min delay s [{cfg['delay_min']}]: ", float(cfg["delay_min"]))
            dmax = ask_float(f"  max delay s [{cfg['delay_max']}]: ", float(cfg["delay_max"]))
            dmin = max(0.0, dmin)
            dmax = max(0.0, dmax)
            if dmax < dmin:
                dmin, dmax = dmax, dmin
            cfg["delay_min"], cfg["delay_max"] = dmin, dmax
        elif choice == "4":
            timeout = ask_int(f"  timeout s [{cfg['timeout']}]: ", int(cfg["timeout"]))
            retries = ask_int(f"  retries [{cfg['retries']}]: ", int(cfg["retries"]))
            cfg["timeout"] = clamp_int(timeout, 1, 120, int(cfg["timeout"]))
            cfg["retries"] = clamp_int(retries, 0, 10, int(cfg["retries"]))
        else:
            continue
        pause()


def launch_run(cfg):
    if not str(cfg.get("token", "")).strip():
        draw_small_header("start run")
        print("  token missing. open settings [3], set your token, then retry.")
        pause()
        return
    try:
        run = run_check(cfg)
    except KeyboardInterrupt:
        print()
        print("  interrupted.")
        pause()
        return
    if run:
        show_results(run)
        pause("\n  enter to return...")


def main_menu(cfg):
    while True:
        clear_screen()
        print()
        for line in center_lines(logo_lines()):
            print(line)
        print()
        print_centered(f"terminal username lab  //  v{VERSION}", DIM)
        print()

        label, length, letters = preset_display(cfg)
        charset = "a-z only" if letters else "a-z 0-9 _"
        token_state = "SET" if cfg["token"] else "MISSING"
        print_panel(
            "SESSION",
            [
                f"  token    {token_state:<10} preset   {label} ({length} chars, {charset})",
                f"  count    {str(cfg['count']):<10} delay    {cfg['delay_min']} - {cfg['delay_max']} s",
                f"  timeout  {str(cfg['timeout']) + ' s':<10} retries  {cfg['retries']}",
            ],
        )
        print()
        print_panel(
            "COMMANDS",
            [
                "  [1]  Start run        generate and check a fresh batch",
                "  [2]  Length preset    choose 4L - 8C or a custom length",
                "  [3]  Settings         token, count, delay, timeout, retries",
                "  [4]  Quit             shutdown and close session",
            ],
        )
        print()

        try:
            choice = input("  high kid > ").strip()
        except EOFError:
            return

        if choice == "1":
            launch_run(cfg)
        elif choice == "2":
            length_menu(cfg)
        elif choice == "3":
            settings_menu(cfg)
        elif choice == "4":
            return


# --------------------------------------------------------------------------
# screens
# --------------------------------------------------------------------------
def shutdown_screen():
    sys.stdout.write(SHOW_CURSOR)
    clear_screen()
    elapsed = max(0, int(time.time() - SESSION["started"]))
    minutes, seconds = divmod(elapsed, 60)

    print()
    for line in center_lines(logo_lines()):
        print(line)
    print()
    print_centered("session complete", DIM)
    print()
    print_panel(
        "SESSION SUMMARY",
        [
            f"  time         {minutes}m {seconds}s",
            f"  runs         {SESSION['runs']}",
            f"  generated    {SESSION['generated']}",
            f"  checked      {SESSION['checked']}",
            f"  available    {SESSION['available']}",
        ],
    )
    print()
    print_centered("goodbye.", BOLD)
    print()
    sys.stdout.write(SHOW_CURSOR)
    sys.stdout.flush()


# --------------------------------------------------------------------------
# windows launcher helper (vscode integrated terminal -> own window)
# --------------------------------------------------------------------------
def in_vscode_terminal():
    if os.environ.get("TERM_PROGRAM", "").lower() == "vscode":
        return True
    if os.environ.get("VSCODE_INJECTION") == "1":
        return True
    if os.environ.get("VSCODE_IPC_HOOK_CLI"):
        return True
    return False


def relaunch_in_new_terminal():
    if os.name != "nt":
        return False
    script = Path(__file__).resolve()
    env = dict(os.environ)
    env["HIGHKID_RELAUNCHED"] = "1"
    try:
        subprocess.Popen(
            ["cmd", "/k", sys.executable, str(script)],
            env=env,
            creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
            close_fds=True,
        )
        return True
    except Exception:
        return False


def main():
    enable_ansi()
    try:
        sys.stdout.write("\033]0;HIGH KID\033\\")
    except Exception:
        pass
    if (
        os.name == "nt"
        and "--no-relaunch" not in sys.argv
        and os.environ.get("HIGHKID_NO_RELAUNCH") != "1"
        and os.environ.get("HIGHKID_RELAUNCHED") != "1"
        and in_vscode_terminal()
    ):
        if relaunch_in_new_terminal():
            return 0

    cfg = default_settings()
    SESSION["started"] = time.time()
    try:
        startup_animation()
        main_menu(cfg)
    except KeyboardInterrupt:
        pass
    try:
        shutdown_animation()
    except KeyboardInterrupt:
        pass
    shutdown_screen()
    return 0


if __name__ == "__main__":
    sys.exit(main())
