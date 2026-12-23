#!/usr/bin/env python3
"""Build assets/demo.gif from the real demo run (samples/sleep-essay.txt -> tests/runs/demo.md). Needs Pillow.
Run it only after tests/runs/demo.md exists."""
import re
import textwrap
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
W, H, PAD = 900, 560, 26
BG, INK, HEAD, RED, GREEN, MUTED = (245, 247, 252), (28, 32, 40), (24, 52, 110), (176, 40, 40), (22, 110, 70), (110, 116, 128)
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
f, fb, fh, fs, fm = (ImageFont.truetype(SANS, 17), ImageFont.truetype(BOLD, 17), ImageFont.truetype(BOLD, 24),
                     ImageFont.truetype(SANS, 14), ImageFont.truetype(MONO, 15))
PILL = "Citation Cop  |  draft + sources in, claim map + tickets out"
FOOT = "Made-up sample data. Real run of the skill."
VERDICT_COLOR = {"supported": GREEN, "can't check": MUTED}


def clean(s):
    s = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]", "", s)
    return s.replace("**", "").replace("*", "").replace("`", "").strip()


def base(title):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([PAD - 8, 8, W - PAD + 8, 42], radius=17, fill=HEAD)
    d.text((PAD + 8, 15), PILL, font=fb, fill=(255, 255, 255))
    if title:
        d.text((PAD, 58), title, font=fh, fill=HEAD)
    return im, d


def text_frame(title, lines, mono=False):
    im, d = base(title)
    y = 100
    for color, bold, text in lines:
        for i, part in enumerate(textwrap.wrap(clean(text), 86 if mono else 80) or [""]):
            if y > H - 50:
                break
            d.text((PAD, y), part, font=fm if mono else (fb if bold and i == 0 else f), fill=color)
            y += 22
        y += 4
    d.text((PAD, H - 28), FOOT, font=fs, fill=MUTED)
    return im


def section(run, emoji):
    m = re.search(re.escape(emoji) + r"\ufe0f?[^\n]*\n(.*?)(?=\n#+\s|\Z)", run, re.S)
    return m.group(1).strip() if m else ""


def main():
    run = (ROOT / "tests" / "runs" / "demo.md").read_text(encoding="utf-8")
    essay = (ROOT / "samples" / "sleep-essay.txt").read_text(encoding="utf-8").split("\n\n")
    first = [(INK, True, essay[0])] + [(INK, False, p) for p in essay[2:4]]
    frames = [text_frame("The draft (+ 3 source excerpts)", first + [(MUTED, False, '"can you check my citations?"')])]
    dur = [5000]
    rows = []
    for l in section(run, "🗺").splitlines():
        cells = [c.strip() for c in l.strip().strip("|").split("|")]
        if len(cells) >= 4 and cells[0].startswith("¶"):
            v = clean(cells[3]).lower()
            rows.append((VERDICT_COLOR.get(v, RED), False, f"{cells[0]}  {clean(cells[3]).upper():<16} {clean(cells[1])[:52]}"))
    frames.append(text_frame("Claim map", rows, mono=True)); dur.append(7000)
    tix = [l for l in section(run, "🎫").splitlines() if re.match(r"^\d+\.", l)]
    frames.append(text_frame("Tickets", [(RED if i == 0 else INK, False, t) for i, t in enumerate(tix[:4])])); dur.append(9000)
    refs = [l for l in (section(run, "📚") + "\n" + section(run, "❓")).splitlines() if l.strip()]
    frames.append(text_frame("Reference list + can't check", [(INK, False, l) for l in refs[:8]])); dur.append(6000)
    out = ROOT / "assets" / "demo.gif"
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=dur, loop=0, optimize=True)
    frames[2].save(ROOT / "assets" / "demo-tickets-frame.png")
    print(out, out.stat().st_size)


if __name__ == "__main__":
    main()
