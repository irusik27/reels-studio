"""Спільні налаштування студії: палітра, стилі субтитрів, робота з часом.

Ці значення ОДНАКОВІ в index.html (редактор) і render.py (фінальний рендер).
Якщо змінюєш тут — зміни і в index.html (об'єкт STYLE на початку скрипта).
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECTS = os.path.join(ROOT, "projects")
RAW = os.path.join(ROOT, "raw")
FONTS = os.path.join(ROOT, "fonts")
SOUNDS = os.path.join(ROOT, "sounds")

W, H = 1080, 1920
FPS = 30

# Акцентні кольори (по колу для фраз): рожевий, жовтий, лайм, блакитний
PALETTE = ["#FF4FA3", "#FFE14D", "#B8FF3D", "#4FD8FF"]
DARK = "#111111"

PRESETS = ["outline", "box", "color", "karaoke"]
MIX_ORDER = ["outline", "box", "outline", "color", "karaoke", "box", "color", "outline"]

FONT_NAME = "Montserrat ExtraBold"
SUB_SIZE = 80          # px на кадрі 1080x1920
SUB_OUTLINE = 6        # товщина обводки
SUB_Y = 1270           # центр рядка субтитрів (≈66% висоти) — вище інтерфейсу Instagram
SUB_MARGIN = 90        # бокові відступи
BOX_PAD = 14           # відступ плашки
HOOK_SIZE = 64
HOOK_Y = 300
NOTE_SIZE = 54
NOTE_Y = 470
POP_MS = 120           # анімація появи фрази
SOUND_VOLUME = 0.35    # гучність звуків відносно голосу


def project_dir(pid):
    return os.path.join(PROJECTS, pid)


def load_project(pid):
    with open(os.path.join(project_dir(pid), "project.json"), encoding="utf-8") as f:
        return json.load(f)


def save_project(p):
    d = project_dir(p["id"])
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "project.json"), "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=1)


def update_index(p, status):
    path = os.path.join(PROJECTS, "index.json")
    items = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            items = json.load(f)
    items = [i for i in items if i["id"] != p["id"]]
    items.insert(0, {"id": p["id"], "title": p.get("title", p["id"]), "status": status})
    with open(path, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)


def phrase_color(p, i):
    """Колір акценту фрази: явний ph["color"] або по колу серед фраз того ж стилю."""
    ph = p["phrases"][i]
    if ph.get("color"):
        return ph["color"]
    st = ph.get("style", "outline")
    n = sum(1 for x in p["phrases"][:i] if x.get("style", "outline") == st)
    off = PRESETS.index(st) if st in PRESETS else 0
    return PALETTE[(n + off) % len(PALETTE)]


def kept_intervals(duration, cuts):
    """Інтервали таймлайну proxy, які лишаються після додаткових вирізів."""
    cuts = sorted([(max(0, c["s"]), min(duration, c["e"])) for c in cuts if c["e"] > c["s"]])
    out, cur = [], 0.0
    for s, e in cuts:
        if s > cur:
            out.append((cur, s))
        cur = max(cur, e)
    if cur < duration:
        out.append((cur, duration))
    return [(s, e) for s, e in out if e - s > 0.02]


def make_mapper(kept):
    """Повертає функцію: час proxy -> час фіналу (None, якщо момент вирізано)."""
    def m(t):
        acc = 0.0
        for s, e in kept:
            if t < s - 1e-6:
                return acc  # потрапили у виріз — притягуємо до наступного шматка
            if t <= e + 1e-6:
                return acc + (t - s)
            acc += e - s
        return acc
    return m


def in_cut(t, kept):
    return not any(s - 1e-6 <= t <= e + 1e-6 for s, e in kept)


def proxy_to_source(segments, t):
    """Час proxy -> час вихідного відео."""
    acc = 0.0
    for s, e in segments:
        if t <= acc + (e - s) + 1e-6:
            return s + (t - acc)
        acc += e - s
    return segments[-1][1]


def probe(path):
    import subprocess
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type",
                          "-of", "json", path], capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    types = [s["codec_type"] for s in d.get("streams", [])]
    return float(d["format"]["duration"]), "audio" in types


def concat_graph(intervals, has_audio, vtail, atail):
    """filter_complex: вирізає інтервали з входу 0, склеює, додає vtail/atail. Виходи [v] і [a]."""
    parts, labels = [], []
    for i, (s, e) in enumerate(intervals):
        parts.append(f"[0:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS[v{i}]")
        if has_audio:
            parts.append(f"[0:a]atrim=start={s:.3f}:end={e:.3f},asetpts=PTS-STARTPTS[a{i}]")
        else:
            parts.append(f"anullsrc=r=48000:cl=mono,atrim=duration={e - s:.3f}[a{i}]")
        labels.append(f"[v{i}][a{i}]")
    parts.append(f"{''.join(labels)}concat=n={len(intervals)}:v=1:a=1[vc][ac]")
    parts.append(f"[vc]{vtail}[v]")
    parts.append(f"[ac]{atail}[a]")
    return ";".join(parts)


COVER = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={FPS}"
