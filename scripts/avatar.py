"""Анімований ролик з аватаром Ірини: голос -> projects/<id>/avatar.json -> final.mp4 (1080x1920).

  python3 scripts/avatar.py prep "<файл або посилання>" <id> --title "<тема>" --niche rehab|blog
  python3 scripts/avatar.py frames <id> 0.3 2.5 7    # подивитися кадри на цих секундах -> raw/<id>/frames.jpg
  python3 scripts/avatar.py render <id>              # final.mp4
Дії аватара (actions) і рядки субтитрів (phrases) — у avatar.json, опис у CLAUDE.md.
"""
import argparse, array, base64, io, json, math, os, random, re, subprocess, sys, wave
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, RAW, FPS, project_dir, update_index, write_json, read_json
from prep import download, transcribe

SR, GAP, PAD_A, PAD_B, TAIL = 48000, 0.30, 0.08, 0.13, 0.9


def path(pid): return os.path.join(project_dir(pid), "avatar.json")


def read_wav(p):
    w = wave.open(p); a = array.array("h", w.readframes(w.getnframes())); return a


def write_wav(p, a):
    w = wave.open(p, "wb"); w.setparams((1, 2, SR, 0, "NONE", "")); w.writeframes(a.tobytes()); w.close()


def envelope(a, n):
    e = []
    for i in range(n):
        q = a[max(0, int((i / FPS - .02) * SR)):int((i / FPS + .03) * SR)]
        e.append(math.sqrt(sum(x * x for x in q[::4]) / max(1, len(q[::4]))))
    m = sorted(e)[int(.95 * (len(e) - 1))] or 1
    return [round(min(1, x / m), 3) for x in e]


def group(words):
    """Чернетка субтитрів: 2–4 слова, останнє слово — прописне. Claude потім поправляє вручну."""
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        if not nxt or re.search(r"[.!?,…]$", w[0]) or nxt[1] - w[2] > .25 or len(cur) == 4:
            out.append(cur); cur = []
    ph = []
    for k, g in enumerate(out):
        e = min(g[-1][2] + .6, out[k + 1][0][1] - .08) if k + 1 < len(out) else g[-1][2] + TAIL
        clean = lambda t: re.sub(r"[.,…]+$", "", t)
        lines = [{"text": " ".join(clean(w[0]) for w in g[:-1]), "t": g[0][1], "dx": -130}] if len(g) > 1 else []
        lines.append({"text": clean(g[-1][0]), "t": g[-1][1], "script": True, "dx": 30, "size": 210})
        ph.append({"s": round(max(0, g[0][1] - .08), 2), "e": round(max(e, g[-1][2]), 2), "lines": lines})
    return ph


def prep(a):
    pid = a.id; src = download(a.src, pid); d = os.path.join(RAW, pid)
    words = transcribe(src, pid, a.lang)
    if not words: sys.exit("НЕМАЄ_МОВИ: у файлі не чути голосу.")
    wav = os.path.join(d, "voice48.wav")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-vn", "-ac", "1", "-ar", str(SR), wav], check=True)
    v = read_wav(wav); segs = []
    for w in words:
        if segs and w["s"] - segs[-1][-1]["e"] <= .35: segs[-1].append(w)
        else: segs.append([w])
    out, tl, T = array.array("h"), [], 0.0
    for k, g in enumerate(segs):
        prev = segs[k - 1][-1]["e"] if k else 0; nxt = segs[k + 1][0]["s"] if k + 1 < len(segs) else len(v) / SR
        s = max(0, prev, g[0]["s"] - PAD_A); e = min(nxt, g[-1]["e"] + PAD_B)
        part = v[int(s * SR):int(e * SR)]; n = 480
        for i in range(min(n, len(part) // 2)):
            part[i] = int(part[i] * i / n); part[-1 - i] = int(part[-1 - i] * i / n)
        for w in g: tl.append([w["w"], round(T + w["s"] - s, 3), round(T + w["e"] - s, 3)])
        gap = TAIL if k + 1 == len(segs) else GAP
        out.extend(part); out.extend(array.array("h", [0]) * int(gap * SR)); T = len(out) / SR
    os.makedirs(project_dir(pid), exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", "-", "-b:a", "160k",
                    os.path.join(project_dir(pid), "voice.m4a")], input=out.tobytes(), check=True)
    sc = {"id": pid, "title": a.title or pid, "version": 1, "niche": a.niche, "script": "vibes", "dur": round(T, 3),
          "words": tl, "phrases": group(tl), "actions": [], "sounds": []}
    write_json(path(pid), sc); update_index(sc, "чернетка")
    print("ТЕКСТ:", " ".join(w[0] for w in tl)); print(f"OK {path(pid)} {T:.1f} c")


def voice(pid):
    p = os.path.join(RAW, pid, "cut.wav"); os.makedirs(os.path.dirname(p), exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", os.path.join(project_dir(pid), "voice.m4a"), "-ac", "1", "-ar", str(SR), p], check=True)
    return p


def check(sc):
    kinds = {"shoulders_up", "relax", "exhale", "eyes_closed", "wink", "look_around", "touch_neck", "point", "wave", "smile", "worry",
             "pain", "surprise", "zoom", "night", "arrows_down", "sparkles", "clock", "chip", "message"}
    for x in sc["actions"]:
        if x["type"] not in kinds: sys.exit(f"НЕВІДОМА_ДІЯ {x['type']}. Є: {', '.join(sorted(kinds))}")
        if not x["e"] > x["s"]: sys.exit(f"ДІЯ {x}: e має бути більше s")


def page(pid, fn):
    from playwright.sync_api import sync_playwright
    sc = read_json(path(pid), None)
    if not sc: sys.exit("НЕМАЄ_СЦЕНИ: спочатку avatar.py prep")
    check(sc); cut = voice(pid); n = int(sc["dur"] * FPS); sc["env"] = envelope(read_wav(cut), n)
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--allow-file-access-from-files"]); g = b.new_page(viewport={"width": 1080, "height": 1920}); err = []
        g.on("pageerror", lambda e: err.append(str(e))); g.add_init_script("window.SCENE=" + json.dumps(sc, ensure_ascii=False))
        g.goto("file://" + os.path.join(ROOT, "avatar", "engine.html"))
        try: g.wait_for_function("window.ready==1", timeout=60000)
        except Exception: sys.exit("АВАТАР_НЕ_ЗАВАНТАЖИВСЯ: " + "; ".join(err))
        fn(sc, n, cut, lambda i: base64.b64decode(g.evaluate(f"frame({i})").split(",")[1])); b.close()


def frames(a):
    def f(sc, n, cut, get):
        d = os.path.join(RAW, a.id, "fr"); os.makedirs(d, exist_ok=True)
        for x in os.listdir(d): os.remove(os.path.join(d, x))
        for k, t in enumerate(a.t): open(os.path.join(d, f"{k:03d}.jpg"), "wb").write(get(min(n - 1, int(t * FPS))))
        out = os.path.join(RAW, a.id, "frames.jpg"); cols = min(5, len(a.t)); rows = -(-len(a.t) // cols)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", os.path.join(d, "%03d.jpg"), "-vf", f"scale=360:-1,tile={cols}x{rows}", "-frames:v", "1", out], check=True); print("OK", out)
    page(a.id, f)


def effects(sc, p):
    """Тихі звуки, згенеровані тут же: дії самі додають свій звук; ще можна sounds: [{t, name}]."""
    o = [0.0] * int(sc["dur"] * SR); rnd = random.Random(1)
    def tone(t0, f, d, k, v, sweep=0):
        for i in range(int(d * SR)):
            j = int(t0 * SR) + i
            if 0 <= j < len(o): t = i / SR; o[j] += v * math.sin(2 * math.pi * (f - sweep * t) * t) * math.exp(-k * t)
    def whoosh(t0, d, v):
        y = z = 0
        for i in range(int(d * SR)):
            j = int(t0 * SR) + i; y += .25 * (rnd.uniform(-1, 1) - y); z += .04 * (y - z)
            if 0 <= j < len(o): o[j] += v * 2 * (y - z) * math.sin(math.pi * i / (d * SR)) ** 2
    play = {"pop": lambda t: tone(t, 900, .12, 32, .13, 3000), "ding": lambda t: (tone(t, 1568, .8, 6, .06), tone(t, 3136, .8, 8, .02)), "whoosh": lambda t: whoosh(t, .5, .16)}
    for a in sc["actions"]:
        k = a["type"]
        if k in ("chip", "clock", "message"): play["pop"](a["s"])
        if k in ("arrows_down",): play["whoosh"](a["s"])
        if k == "exhale": whoosh(a["s"], .6, .09)
        if k in ("wink", "sparkles"): play["ding"](a["s"])
        if k == "clock":
            t = a["s"] + .3
            while t < a["e"] - .1: tone(t, 2300, .03, 160, .07); t += .4
        if k == "message": whoosh(a["s"] + 1.6, .35, .13)
    for x in sc.get("sounds", []): play.get(x["name"], play["pop"])(x["t"])
    write_wav(p, array.array("h", (int(max(-1, min(1, x)) * 32000) for x in o)))


def render(a):
    def f(sc, n, cut, get):
        d = os.path.join(RAW, a.id); vid, fx, out = os.path.join(d, "anim.mp4"), os.path.join(d, "fx.wav"), os.path.join(project_dir(a.id), "final.mp4")
        ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg", "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", vid], stdin=subprocess.PIPE)
        for i in range(n): ff.stdin.write(get(i))
        ff.stdin.close()
        if ff.wait(): sys.exit("ПОМИЛКА_КОДУВАННЯ")
        effects(sc, fx)
        flt = ("[1:a]highpass=f=80,afftdn=nf=-50:nr=8,equalizer=f=250:t=q:w=1:g=-1.5,equalizer=f=3500:t=q:w=1.2:g=2,dynaudnorm=p=0.6:m=12:g=15,"
               "acompressor=threshold=-20dB:ratio=3:attack=8:release=140,loudnorm=I=-14.5:TP=-2:LRA=9,aresample=48000[v];"
               "[v][2:a]amix=2:normalize=0:duration=first,alimiter=limit=0.84:level=0,aformat=channel_layouts=stereo[a]")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", vid, "-i", cut, "-i", fx, "-filter_complex", flt, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", str(n / FPS), "-movflags", "+faststart", out], check=True)
        update_index(sc, "готово"); print(f"OK {out} {os.path.getsize(out) / 1e6:.1f} MB")
    page(a.id, f)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("prep"); p.add_argument("src"); p.add_argument("id"); p.add_argument("--title"); p.add_argument("--niche", choices=["rehab", "blog"], default="rehab"); p.add_argument("--lang", default="uk"); p.set_defaults(f=prep)
    p = sp.add_parser("frames"); p.add_argument("id"); p.add_argument("t", nargs="+", type=float); p.set_defaults(f=frames)
    p = sp.add_parser("render"); p.add_argument("id"); p.set_defaults(f=render)
    a = ap.parse_args(); a.f(a)
