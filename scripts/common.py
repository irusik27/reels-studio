"""Спільні налаштування студії: палітра, стилі субтитрів, робота з часом.

Ці значення ОДНАКОВІ в index.html (редактор) і render.py (фінальний рендер).
Якщо змінюєш тут — зміни і в index.html (об'єкт STYLE на початку скрипта).
"""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECTS = os.path.join(ROOT, "projects")
RAW = os.path.join(ROOT, "raw")
FONTS = os.path.join(ROOT, "fonts")
SOUNDS = os.path.join(ROOT, "sounds")
MEMES = os.path.join(ROOT, "memes")
REFS = os.path.join(ROOT, "references")

W, H = 1080, 1920
FPS = 30

# Акцентні кольори (по колу для фраз): рожевий, жовтий, лайм, блакитний
PALETTE = ["#FF4FA3", "#FFE14D", "#B8FF3D", "#4FD8FF"]
DARK = "#111111"

# Колірні теми ролика (поле project["theme"]; немає поля — "neon"). ОДНАКОВІ з STYLE.THEMES в index.html.
# text — акценти тексту (обводка/колір/караоке), plate — плашки (box, тези), hook — плашка хука, dark — темний текст
THEMES = {
    "neon": {"text": PALETTE, "plate": PALETTE, "hook": "#FFFFFF", "dark": DARK},
    # брендбук ST Clinic: білий, червоний, оксамитовий зелений, золото
    "st": {"text": ["#E8C35A", "#E8343F"], "plate": ["#0E5E3C", "#B5162B", "#D4AF37", "#FFFFFF"],
           "hook": "#0E5E3C", "dark": "#0B3D2A"},
}
DEFAULT_THEME = "st"   # для нових роликів (prep.py)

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
NOTE_Y = 1040          # тези — на рівні грудей: між обличчям і субтитрами
POP_MS = 120           # анімація появи фрази
SOUND_VOLUME = 0.35    # гучність звуків відносно голосу

# Вставки (меми): "full" — на весь кадр, "window" — віконце зверху по центру
MEME_W, MEME_H = 720, 1280   # формат файлів у memes/
MEME_MAX = 3.0               # максимальна довжина мема, с
WIN_W = 540                  # ширина віконця на кадрі 1080x1920
WIN_Y = 110                  # відступ віконця зверху
WIN_BORDER = 8               # біла рамка віконця
MEME_DB = -6                 # гучність звуку мема відносно його нормалізованого рівня


_TR = dict(zip("абвгґдеєжзиіїйклмнопрстуфхцчшщьюяыэё",
               ["a", "b", "v", "h", "g", "d", "e", "ie", "zh", "z", "y", "i", "i", "i", "k", "l", "m", "n", "o",
                "p", "r", "s", "t", "u", "f", "kh", "ts", "ch", "sh", "shch", "", "iu", "ia", "y", "e", "io"]))


def slugify(text, maxlen=40):
    """«Біль у коліні» -> "bil-u-kolini" (латиниця, для імен файлів)."""
    t = "".join(_TR.get(c, c) for c in text.lower().replace("'", "").replace("’", ""))
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t[:maxlen].strip("-") or "item"


def read_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")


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


def theme(p):
    return THEMES.get(p.get("theme"), THEMES["neon"])


def ink(p, bg):
    """Колір тексту на плашці bg: темний на світлій, білий на темній."""
    h = bg.lstrip("#")
    r, g, b = (int(h[k:k + 2], 16) / 255 for k in (0, 2, 4))
    return theme(p)["dark"] if 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.45 else "#FFFFFF"


def card_color(p, j):
    c = p["cards"][j]
    if c.get("kind") == "hook":
        return c.get("color") or theme(p)["hook"]
    pl = theme(p)["plate"]
    return c.get("color") or pl[j % len(pl)]


def phrase_color(p, i):
    """Колір акценту фрази: явний ph["color"] або по колу серед фраз того ж стилю (box — з плашок теми)."""
    ph = p["phrases"][i]
    if ph.get("color"):
        return ph["color"]
    st = ph.get("style", "outline")
    pal = theme(p)["plate" if st == "box" else "text"]
    n = sum(1 for x in p["phrases"][:i] if x.get("style", "outline") == st)
    off = PRESETS.index(st) if st in PRESETS else 0
    return pal[(n + off) % len(pal)]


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
# Фінальний рендер (без «pro»): апскейл lanczos + різкість. Вихідник менший за 1080 (стиснутий месенджером/завантаженням) —
# легкий шумодав від «квадратиків» і сильніша різкість; повноцінний 1080+ — лише легка різкість. Колір не змінюється.
COVER_UP = (f"hqdn3d=1.2:1.2:5:5,scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},"
            f"setsar=1,fps={FPS},cas=0.8,unsharp=5:5:0.5:5:5:0")
COVER_HD = f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setsar=1,fps={FPS},cas=0.4"

# «Проф. якість» (project["look"] == "pro"): шумодав → апскейл lanczos → різкість → м'яка S-крива, глибина, віньєтка
PRO_VIDEO = (f"hqdn3d=1.2:1.2:5:5,scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},"
             f"setsar=1,fps={FPS},cas=0.8,unsharp=5:5:0.5:5:5:0,"
             "curves=master='0/0 0.15/0.125 0.5/0.5 0.85/0.88 1/1',eq=saturation=1.02,vibrance=intensity=0.05,"
             "vignette=angle=PI/5,deband")
# голос «як у студії»: прибрати гул і бубніння, додати розбірливості, прибрати свист, зрівняти динаміку
PRO_AUDIO = ("equalizer=f=250:t=q:w=1:g=-2,equalizer=f=3500:t=q:w=1.2:g=2.5,treble=g=1.5:f=9000,deesser,"
             "acompressor=threshold=-20dB:ratio=3:attack=10:release=150:makeup=2")
