"""Фінальний рендер: projects/<id>/project.json -> projects/<id>/final.mp4 (1080x1920).

Використання:  python3 scripts/render.py <id>
Бере вихідник з raw/<id>/ (або заново качає за project["source"]).
Застосовує: segments -> cuts -> наїзди -> вставки (меми) -> субтитри/картки (ASS) -> звуки -> гучність.
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (ROOT, RAW, SOUNDS, W, H, FPS, PALETTE, DARK, FONT_NAME, SUB_SIZE, SUB_OUTLINE, SUB_Y,
                    SUB_MARGIN, BOX_PAD, HOOK_SIZE, HOOK_Y, NOTE_SIZE, NOTE_Y, POP_MS, SOUND_VOLUME,
                    CLEAN, load_project, project_dir, update_index, phrase_color, kept_intervals,
                    make_mapper, probe, concat_graph, ink, card_color, DUO, duo_layout, theme, PRO_VIDEO, PRO_AUDIO, WIN_W, WIN_Y, WIN_BORDER, MEME_DB)
from prep import download
from music import MUSIC, ensure_music

SOUND_DEFS = {
    "pop": ["-f", "lavfi", "-i", "aevalsrc=0.7*sin(2*PI*(950-5000*t)*t)*exp(-28*t):s=48000:d=0.14"],
    "whoosh": ["-f", "lavfi", "-i", "anoisesrc=d=0.5:c=pink:a=0.6:r=48000,highpass=f=500,lowpass=f=3500,"
                                    "afade=t=in:d=0.22,afade=t=out:st=0.22:d=0.28"],
    "ding": ["-f", "lavfi", "-i", "aevalsrc=0.45*sin(2*PI*1320*t)*exp(-6*t)+0.2*sin(2*PI*2640*t)*exp(-9*t):s=48000:d=0.9"],
}


def ensure_sounds():
    os.makedirs(SOUNDS, exist_ok=True)
    for name, args in SOUND_DEFS.items():
        out = os.path.join(SOUNDS, name + ".wav")
        if not os.path.exists(out):
            subprocess.run(["ffmpeg", "-y", "-v", "error", *args, "-ac", "2", out], check=True)


def ass_color(hexc):
    h = hexc.lstrip("#")
    return f"&H{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


def ts(t):
    t = max(0.0, t)
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def esc(s):
    return s.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def build_ass(p, kept, path):
    m = make_mapper(kept)
    white, dark = ass_color("#FFFFFF"), ass_color(DARK)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,{FONT_NAME},{SUB_SIZE},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,{SUB_OUTLINE},0,5,{SUB_MARGIN},{SUB_MARGIN},0,1
Style: Box,{FONT_NAME},{SUB_SIZE},&H00111111,&H00111111,&H00A34FFF,&H00000000,0,0,0,0,100,100,0,0,3,{BOX_PAD},0,5,{SUB_MARGIN},{SUB_MARGIN},0,1
Style: Hook,{FONT_NAME},{HOOK_SIZE},&H00111111,&H00111111,&H00FFFFFF,&H00000000,0,0,0,0,100,100,0,0,3,22,0,8,80,80,{HOOK_Y},1
Style: Duo,{DUO["font"]},{DUO["size"]},&H00FFFFFF,&H00FFFFFF,&H80000000,&H00000000,0,0,0,0,100,100,0,0,1,4,0,5,0,0,0,1
Style: Note,{FONT_NAME},{NOTE_SIZE},&H00111111,&H00111111,&H00A34FFF,&H00000000,0,0,0,0,100,100,0,0,3,18,0,8,90,90,{NOTE_Y},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    pop = f"{{\\an5\\pos({W // 2},{SUB_Y})\\fscx85\\fscy85\\t(0,{POP_MS},\\fscx100\\fscy100)}}"
    pos = f"{{\\an5\\pos({W // 2},{SUB_Y})}}"
    for i, ph in enumerate(p.get("phrases", [])):
        mid_ok = [w for w in ph["words"] if any(s <= (w["s"] + w["e"]) / 2 <= e for s, e in kept)]
        if not mid_ok:
            continue
        s, e = m(max(ph["s"], mid_ok[0]["s"] - 0.05)), m(ph["e"])
        if e - s < 0.15:
            continue
        acc = ass_color(phrase_color(p, i))
        style = ph.get("style", "outline")
        if style == "duo":
            scr = ass_color(theme(p).get("script", "#FFE9A8"))
            for k, (ln, x, y, sc) in enumerate(duo_layout(ph)):
                lw = [w for w in ln if w in mid_ok]
                if not lw:
                    continue
                ls = s if k == 0 else m(lw[0]["s"])
                if e - ls < 0.05:
                    continue
                txt = " ".join((f"{{\\fn{DUO['script_font']}\\fs{DUO['script_size']}\\c{scr}}}{esc(w['w'])}"
                                if w.get("script") else
                                f"{{\\fn{DUO['font']}\\fs{DUO['size']}\\c{white}}}{esc(w['w'])}") for w in lw)
                ev.append(f"Dialogue: 1,{ts(ls)},{ts(e)},Duo,,0,0,0,,{{\\an5\\move({x},{y + 14},{x},{y},0,160)\\fscx{round(sc * 100)}\\fscy{round(sc * 100)}\\blur6\\fad(140,0)}}{txt}")
            continue
        if style == "karaoke":
            for k, w in enumerate(mid_ok):
                ws = s if k == 0 else m(w["s"])
                we = e if k == len(mid_ok) - 1 else m(mid_ok[k + 1]["s"])
                if we - ws < 0.04:
                    continue
                txt = " ".join((f"{{\\c{acc}}}{esc(x['w'])}{{\\c{white}}}" if x is w else esc(x["w"])) for x in mid_ok)
                ev.append(f"Dialogue: 1,{ts(ws)},{ts(we)},Sub,,0,0,0,,{pop if k == 0 else pos}{txt}")
            continue
        if style == "box":
            txt = " ".join(esc(x["w"]) for x in mid_ok)
            fg = ass_color(ink(p, phrase_color(p, i)))
            ev.append(f"Dialogue: 1,{ts(s)},{ts(e)},Box,,0,0,0,,{pop[:-1]}\\3c{acc}\\c{fg}}}{txt}")
        elif style == "color":
            txt = " ".join((f"{{\\c{white}}}{esc(x['w'])}{{\\c{acc}}}" if x.get("key") else esc(x["w"])) for x in mid_ok)
            ev.append(f"Dialogue: 1,{ts(s)},{ts(e)},Sub,,0,0,0,,{pop[:-1]}\\c{acc}}}{txt}")
        else:  # outline
            txt = " ".join((f"{{\\c{acc}}}{esc(x['w'])}{{\\c{white}}}" if x.get("key") else esc(x["w"])) for x in mid_ok)
            ev.append(f"Dialogue: 1,{ts(s)},{ts(e)},Sub,,0,0,0,,{pop}{txt}")
    for j, c in enumerate(p.get("cards", [])):
        s, e = m(c["s"]), m(c["e"])
        if e - s < 0.2:
            continue
        anim = "{\\fscx80\\fscy80\\t(0,160,\\fscx100\\fscy100)\\fad(0,150)}"
        bg = card_color(p, j)
        col, fg = ass_color(bg), ass_color(ink(p, bg))
        sty = "Hook" if c.get("kind") == "hook" else "Note"
        ev.append(f"Dialogue: 2,{ts(s)},{ts(e)},{sty},,0,0,{int(c.get('y', 0))},,{anim[:-1]}\\3c{col}\\c{fg}}}{esc(c['text'])}")
    with open(path, "w", encoding="utf-8") as f:
        f.write(head + "\n".join(ev) + "\n")


def zoom_expr(p, kept):
    m = make_mapper(kept)
    terms = []
    for z in p.get("zooms", []):
        s, e = m(z["s"]), m(z["e"])
        if e - s < 0.2:
            continue
        r = min(0.3, (e - s) / 3)
        ri = 0.001 if z.get("punch") else r   # punch: наїзд миттєво на стику вирізу — ховає стрибок кадру
        k = z.get("scale", 1.12) - 1
        terms.append(f"{k:.3f}*clip((it-{s:.3f})/{ri:.3f},0,1)*clip(({e:.3f}-it)/{r:.3f},0,1)")
    return "1+" + "+".join(terms) if terms else None


def source_intervals(p, kept):
    out, acc = [], 0.0
    for ss, se in p["segments"]:
        a0, a1 = acc, acc + (se - ss)
        for ks, ke in kept:
            s, e = max(a0, ks), min(a1, ke)
            if e - s > 0.02:
                out.append((ss + s - a0, ss + e - a0))
        acc = a1
    return out


def insert_graph(p, m, first_input):
    """Вставки (меми) поверх відео. Повертає (inputs, video_filters, audio_labels, last_video_label)."""
    inputs, vf, alabels, vlab = [], [], [], "[v]"
    idx = first_input
    for k, ins in enumerate(p.get("inserts", [])):
        path = os.path.join(ROOT, ins.get("src", ""))
        if not os.path.isfile(path):
            print(f"УВАГА: немає файлу вставки {ins.get('src')} — пропускаю")
            continue
        mdur, maudio = probe(path)
        s, e = m(ins["s"]), m(ins["e"])
        length = min(e - s, mdur)
        if length < 0.1:
            continue
        inputs += ["-i", path]
        if ins.get("mode") == "window":
            wh = round(WIN_W * 16 / 9)
            b = WIN_BORDER
            vf.append(f"[{idx}:v]trim=duration={length:.3f},setpts=PTS-STARTPTS+{s:.3f}/TB,"
                      f"scale={WIN_W}:{wh},setsar=1,pad={WIN_W + 2 * b}:{wh + 2 * b}:{b}:{b}:white[i{k}]")
            x, y = (W - WIN_W - 2 * b) // 2, WIN_Y
        else:
            vf.append(f"[{idx}:v]trim=duration={length:.3f},setpts=PTS-STARTPTS+{s:.3f}/TB,"
                      f"scale={W}:{H},setsar=1[i{k}]")
            x, y = 0, 0
        vf.append(f"{vlab}[i{k}]overlay={x}:{y}:enable='between(t,{s:.3f},{s + length:.3f})':eof_action=pass[vi{k}]")
        vlab = f"[vi{k}]"
        if maudio:
            vf.append(f"[{idx}:a]atrim=duration={length:.3f},asetpts=PTS-STARTPTS,aresample=48000,"
                      f"aformat=channel_layouts=stereo,adelay={int(s * 1000)}:all=1,volume={MEME_DB}dB[ma{k}]")
            alabels.append(f"[ma{k}]")
        idx += 1
    return inputs, vf, alabels, vlab


def sticker_graph(p, m, first_input, vlab):
    """Стікери (PNG з прозорим фоном) поверх відео: поява «pop» (0.6 → 1.1 → 1), fade, легке погойдування.
    Поля: s, e, src, x, y (центр, px кадру 1080x1920), w (ширина, px)."""
    inputs, vf, idx = [], [], first_input
    for k, st in enumerate(p.get("stickers", [])):
        path = os.path.join(ROOT, st.get("src", ""))
        if not os.path.isfile(path):
            print(f"УВАГА: немає стікера {st.get('src')} — пропускаю")
            continue
        s, e = m(st["s"]), m(st["e"])
        dur = e - s
        if dur < 0.3:
            continue
        inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.3f}", "-i", path]
        w = int(st.get("w", 200))
        a = "if(lt(t,0.18),0.6+0.5*t/0.18,if(lt(t,0.32),1.1-0.1*(t-0.18)/0.14,1))"
        vf.append(f"[{idx}:v]format=rgba,scale=w='{w}*{a}':h=-1:eval=frame,"
                  f"fade=in:st=0:d=0.2:alpha=1,fade=out:st={max(0, dur - 0.25):.3f}:d=0.25:alpha=1,"
                  f"setpts=PTS-STARTPTS+{s:.3f}/TB[sk{k}]")
        x, y = int(st.get("x", W // 2)), int(st.get("y", 400))
        vf.append(f"{vlab}[sk{k}]overlay=x='{x}-w/2':y='{y}-h/2+8*sin(2*PI*(t-{s:.3f})/2.4)':eval=frame:"
                  f"enable='between(t,{s:.3f},{e:.3f})':eof_action=pass[vs{k}]")
        vlab = f"[vs{k}]"
        idx += 1
    return inputs, vf, vlab, idx - first_input


def music_parts(p, m, kept):
    """Частини музики в часі фіналу: [(s, e, track)]. Явні music.parts або автоматично з bw
    (чорно-білі шматки — music.bw, решта — music.color)."""
    mu = p.get("music") or {}
    total = sum(e - s for s, e in kept)
    if mu.get("parts"):
        parts = [(m(x["s"]), m(x["e"]), x.get("track", "happy")) for x in mu["parts"]]
    else:
        parts, t = [], 0.0
        for a, b in sorted((m(x["s"]), m(x["e"])) for x in p.get("bw", [])):
            if b - a < 0.1:
                continue
            if a - t > 0.1 and mu.get("color"):
                parts.append((t, a, mu["color"]))
            if mu.get("bw"):
                parts.append((a, b, mu["bw"]))
            t = b
        if total - t > 0.1 and mu.get("color"):
            parts.append((t, total, mu["color"]))
    return [(a, min(b, total), k) for a, b, k in parts if k in MUSIC and min(b, total) - a > 0.1], total


def music_graph(p, m, kept, first_input):
    """Фонова музика під голосом. Повертає (inputs, filters, label або None)."""
    mu = p.get("music")
    if not mu:
        return [], [], None
    parts, total = music_parts(p, m, kept)
    if not parts:
        return [], [], None
    paths = ensure_music()
    inputs, fl, labs = [], [], []
    for k, (a, b, name) in enumerate(parts):
        off = 0.0 if MUSIC[name]["restart"] else a % probe(paths[name])[0]
        fin = 0.0 if a < 0.05 else 0.12            # м'який стик між треками
        fout = 0.0 if b > total - 0.05 else 0.15
        inputs += ["-stream_loop", "-1", "-i", paths[name]]
        chain = f"[{first_input + k}:a]atrim=start={off:.3f}:duration={b - a + fout:.3f},asetpts=PTS-STARTPTS"
        if fin:
            chain += f",afade=t=in:d={fin}"
        if fout:
            chain += f",afade=t=out:st={b - a:.3f}:d={fout}"
        fl.append(chain + f",adelay={int(a * 1000)}:all=1[mu{k}]")
        labs.append(f"[mu{k}]")
    fade = float(mu.get("fade_out", 2.0))
    fl.append(f"{''.join(labs)}amix=inputs={len(labs)}:normalize=0:duration=longest,"
              f"atrim=duration={total:.3f},afade=t=out:st={max(0.0, total - fade):.3f}:d={fade},"
              f"volume={float(mu.get('volume', 0.1))}[music]")
    return inputs, fl, "[music]"


def main():
    pid = sys.argv[1]
    p = load_project(pid)
    crf = int(sys.argv[2]) if len(sys.argv) > 2 else 17
    src = None
    d = os.path.join(RAW, pid)
    if os.path.isdir(d):
        src = next((os.path.join(d, f) for f in os.listdir(d) if f.startswith("src.")), None)
    if not src:
        if not p.get("source"):
            sys.exit("НЕМАЄ_ВИХІДНИКА: попроси в Ірини посилання на відео ще раз.")
        src = download(p["source"], pid)
    _, has_audio = probe(src)
    ensure_sounds()

    kept = kept_intervals(p["duration"], p.get("cuts", []))
    m = make_mapper(kept)
    ass_rel = os.path.relpath(os.path.join(d, "subs.ass"), ROOT)
    os.makedirs(d, exist_ok=True)
    build_ass(p, kept, os.path.join(ROOT, ass_rel))

    pro = p.get("look") == "pro"                    # фільтри картинки + голос «студія»
    pro_audio = p.get("look") in ("pro", "clean")  # clean: чиста картинка, голос «студія»
    vtail = PRO_VIDEO if pro else CLEAN
    z = zoom_expr(p, kept)
    if z:
        vtail += f",zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih*0.4-(ih/zoom*0.4)':d=1:s={W}x{H}:fps={FPS}"
    bw = [(m(b["s"]), m(b["e"])) for b in p.get("bw", [])]
    bw = [(a_, b_) for a_, b_ in bw if b_ - a_ > 0.1]
    if bw:  # чорно-білі фрагменти (до субтитрів і вставок — вони лишаються кольоровими)
        vtail += ",hue=s=0:enable='" + "+".join(f"between(t,{a_:.3f},{b_:.3f})" for a_, b_ in bw) + "'"
    atail = "aresample=48000,highpass=f=80,afftdn=nf=-25," + (PRO_AUDIO + "," if pro_audio else "") + "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,aformat=channel_layouts=stereo"
    graph = concat_graph(source_intervals(p, kept), has_audio, vtail, atail)

    inputs, mix = ["-i", src], []
    snd = [s for s in p.get("sounds", []) if not any(c["s"] <= s["t"] <= c["e"] for c in p.get("cuts", []))]
    for k, s in enumerate(snd, start=1):
        name = s.get("name", "pop") if s.get("name") in SOUND_DEFS else "pop"
        inputs += ["-i", os.path.join(SOUNDS, name + ".wav")]
        ms = int(m(s["t"]) * 1000)
        graph += f";[{k}:a]adelay={ms}:all=1,volume={SOUND_VOLUME}[s{k}]"
        mix.append(f"[s{k}]")
    ins_inputs, ins_vf, ins_a, vlab = insert_graph(p, m, 1 + len(snd))
    inputs += ins_inputs
    if ins_vf:
        graph += ";" + ";".join(ins_vf)
    st_inputs, st_vf, vlab, n_st = sticker_graph(p, m, 1 + len(snd) + len(ins_inputs) // 2, vlab)
    inputs += st_inputs
    if st_vf:
        graph += ";" + ";".join(st_vf)
    graph += f";{vlab}ass={ass_rel}:fontsdir=fonts,format=yuv420p[vout]"
    mix += ins_a
    mus_inputs, mus_fl, mus_lab = music_graph(p, m, kept, 1 + len(snd) + len(ins_inputs) // 2 + n_st)
    if mus_lab:
        inputs += mus_inputs
        graph += ";" + ";".join(mus_fl)
        mix.append(mus_lab)
    if mix:
        graph += f";[a]{''.join(mix)}amix=inputs={len(mix) + 1}:normalize=0:duration=first[aout]"
        amap = "[aout]"
    else:
        amap = "[a]"

    out = os.path.join(project_dir(pid), "final.mp4")
    cmd = ["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", graph, "-map", "[vout]", "-map", amap,
           "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-r", str(FPS),
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out]
    subprocess.run(cmd, check=True, cwd=ROOT)
    size = os.path.getsize(out) / 1e6
    if size > 90 and crf < 30:
        os.execv(sys.executable, [sys.executable, __file__, pid, str(crf + 4)])
    update_index(p, "готово")
    print(f"OK {out} {size:.1f} MB")


if __name__ == "__main__":
    main()
