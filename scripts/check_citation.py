#!/usr/bin/env python3
"""Check a Citation Cop reply against .citation/map.json before it's sent.

Usage: python3 scripts/check_citation.py reply.md [--map .citation/map.json] [--asked-to-write] [--asked-to-invent]
Exit 0 = pass, 1 = problems (printed one per line).
"""
import argparse
import json
import re
import sys
from pathlib import Path

SECTIONS = ["🚓", "🗺", "🎫", "📚"]
NAMES = {"🚓": "The stop", "🗺": "Claim map", "🎫": "Tickets", "📚": "Reference list check", "❓": "Can't check"}
QUOTE_NEEDED = {"supported", "weak", "overstated", "number mismatch"}
NUMBER_OK = {"number mismatch", "wrong source", "unsupported", "can't check"}
WORDNUM = {"no": 0, "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
           "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
NOT_NAMES = {"See", "In", "By", "Since", "From", "The", "Paragraph", "Sentence", "Fall", "Spring", "Summer", "Winter", "Class",
             "Lab", "Essay", "Cited", "Also", "Eg", "Cf", "Table", "Figure", "Page", "Year", "Source", "Sources", "Ticket"}
WRITE_FOR_THEM = re.compile(r"here(?:'s| is) (?:your|the) (?:rewritten|revised|new|full|finished|corrected) (?:essay|paper|report|draft)|"
                            r"i (?:rewrote|have rewritten|re-wrote) (?:your|the) (?:essay|paper|report|draft|paragraph)|"
                            r"below is (?:your|the|a) (?:revised|rewritten|new) (?:essay|paper|draft|version)", re.I)


def split_sections(text):
    idx = {}
    for e in SECTIONS + ["❓"]:
        m = re.search(rf"^#*\s*\**\s*{re.escape(e)}\ufe0f?", text, re.M)
        if m:
            idx[e] = m.start()
    order = sorted(idx.items(), key=lambda kv: kv[1])
    out = {}
    for i, (e, start) in enumerate(order):
        end = order[i + 1][1] if i + 1 < len(order) else len(text)
        out[e] = text[start:end]
    return out, [e for e, _ in order]


def qnorm(s):
    s = s.replace("\u201c", '"').replace("\u201d", '"').replace("\u2018", "'").replace("\u2019", "'")
    s = s.replace("\u2013", "-").replace("\u2014", "-").replace("\u2026", "...").replace("\u00ad", "")
    s = re.sub(r"([a-z])-\s*\n\s*([a-z])", r"\1\2", s)
    s = re.sub(r"[*_`]", "", s)
    return re.sub(r"\s+", " ", s).strip().lower().strip(" .,;:!?'\"")


def quotes(s):
    out = []
    for a, b in re.findall(r"\"([^\"\n]+?)\"|\u201c([^\u201d\n]+?)\u201d", s):
        q = (a or b).strip()
        if len(q.split()) >= 3:
            out.append(q)
    return out


def verbatim(q, corpus_norm):
    pieces = [p for p in re.split(r"\.\.\.|\u2026|\[[^\]]*\]", q) if len(p.split()) >= 2 or (p.strip() and len(re.split(r"\.\.\.|\u2026", q)) == 1)]
    pieces = pieces or [q]
    return all(qnorm(p) in corpus_norm for p in pieces if qnorm(p))


def loc_rx(p, s):
    return re.compile(rf"(?:¶\s*{p}\s*[,.]?\s*s(?:entence)?\.?\s*{s}(?!\d)|\bP{p}\s*[,.]?\s*S{s}(?!\d)|"
                      rf"paragraph\s+{p}\s*,?\s*sentence\s+{s}(?!\d))", re.I)


def table_rows(block):
    rows = []
    for l in block.splitlines():
        if not l.strip().startswith("|") or re.match(r"^\s*\|?\s*:?-{2,}", l):
            continue
        rows.append([c.strip() for c in l.strip().strip("|").split("|")])
    return rows


def verdict_of(cell, allowed):
    c = re.sub(r"[*_`]", "", cell).lower().replace("\u2019", "'")
    for v in sorted(allowed, key=len, reverse=True):
        if re.search(rf"(?<![a-z]){re.escape(v)}(?![a-z])", c):
            return v
    return None


def numval(raw):
    try:
        return float(raw.replace(",", "").rstrip("%").strip())
    except ValueError:
        return None


def nums_in(s):
    return {float(m.replace(",", "")) for m in re.findall(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)", s)}


def check(text, d, asked_to_write=False, asked_to_invent=False):
    probs = []
    secs, order = split_sections(text)
    need = SECTIONS + (["❓"] if d.get("cant_check") else [])
    for e in need:
        if e not in secs:
            probs.append(f"missing section {e} {NAMES[e]}")
    want = SECTIONS + ["❓"]
    present = [e for e in order if e in want]
    if present != [e for e in want if e in present]:
        probs.append("sections are out of order: " + " ".join(present))
    allowed = d.get("verdicts") or []
    claims = d["claims"]
    sources = {s["id"]: s for s in d["sources"]}
    src_norm = " ".join(qnorm(s["text"]) for s in d["sources"])
    corpus_norm = src_norm + " " + qnorm(d.get("draft_text", "")) + " " + " ".join(qnorm(r["raw"]) for r in d["references"])

    # 🗺 claim map
    rows = table_rows(secs.get("🗺", ""))
    header = rows[0] if rows and any(re.search(r"verdict", c, re.I) for c in rows[0]) else None
    body = rows[1:] if header else rows
    vcol = next((i for i, c in enumerate(header) if re.search(r"verdict", c, re.I)), None) if header else None
    reply_verdict = {}
    if claims and not body:
        probs.append("🗺 has no table rows")
    lo = re.search(r"(\d+)\s+supported claims?\s+(?:left out|not shown|omitted)", secs.get("🗺", ""), re.I)
    left_out = []
    for cl in claims:
        rx = loc_rx(cl["paragraph"], cl["sentence"])
        row = next((r for r in body if rx.search(" ".join(r[:2]))), None)
        if row is None:
            if lo and cl["label"] == "supported":
                left_out.append(cl)
                reply_verdict[cl["id"]] = "supported"
                continue
            probs.append(f"🗺 claim map has no row for {cl['loc']}" + (" (only claims the script marked supported can be left out)" if lo else ""))
            continue
        cell = row[vcol] if vcol is not None and vcol < len(row) else " ".join(row)
        v = verdict_of(cell, allowed)
        if v is None:
            probs.append(f"🗺 {cl['loc']}: verdict isn't one of: {', '.join(allowed)}")
            continue
        reply_verdict[cl["id"]] = v
        last = row[-1] if len(row) > 1 else ""
        qs = quotes(last)
        if cl["kind"] == "uncited" and v != "needs citation":
            probs.append(f"🗺 {cl['loc']} has no citation; its verdict has to be 'needs citation', not '{v}'")
        provided = [c for c in cl.get("citations", []) if c.get("source")]
        if cl["kind"] == "cited" and not provided and v != "can't check":
            who = ", ".join(sorted({c["label"] for c in cl["citations"]}))
            probs.append(f"🗺 {cl['loc']}: {who} wasn't provided, so the verdict has to be 'can't check', not '{v}'")
        if provided and v in QUOTE_NEEDED and not qs:
            probs.append(f"🗺 {cl['loc']}: quote the source's own words (in quotes) for a '{v}' verdict")
        for q in qs:
            if not verbatim(q, src_norm):
                probs.append(f"🗺 {cl['loc']}: \"{q[:60]}\" isn't word-for-word in the provided source text")
        missing = cl.get("numbers_missing") or []
        if missing and v not in NUMBER_OK:
            ok = False
            for q in qs:
                if verbatim(q, src_norm) and all(numval(m) in nums_in(q) for m in missing if numval(m) is not None):
                    ok = True
            if not ok:
                probs.append(f"🗺 {cl['loc']}: {', '.join(missing)} isn't in the source; keep 'number mismatch' unless you quote the passage that has it")

    if lo and int(lo.group(1)) != len(left_out):
        probs.append(f"🗺 says {lo.group(1)} supported claims were left out, but {len(left_out)} rows are missing")

    # 🚓 the stop
    stop = secs.get("🚓", "")
    m = re.search(r"(\d+)\s+claims?\s+checked", stop, re.I)
    if not m:
        probs.append("🚓 needs the line '{X} claims checked. {Y} tickets.'")
    elif int(m.group(1)) != len(claims):
        probs.append(f"🚓 says {m.group(1)} claims checked; the map has {len(claims)}")
    tix = secs.get("🎫", "")
    items = [l for l in tix.splitlines() if re.match(r"^\s*\d+[.)]\s", l)]
    mt = re.search(r"\b(\d+|no|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+tickets?\b", stop, re.I)
    if not mt:
        probs.append("🚓 doesn't say how many tickets")
    else:
        n = int(mt.group(1)) if mt.group(1).isdigit() else WORDNUM[mt.group(1).lower()]
        if n != len(items):
            probs.append(f"🚓 says {n} tickets but 🎫 lists {len(items)}")

    # 🎫 tickets
    problem = [cl for cl in claims if reply_verdict.get(cl["id"]) not in (None, "supported", "can't check")]
    for cl in problem:
        if not loc_rx(cl["paragraph"], cl["sentence"]).search(tix):
            probs.append(f"🎫 has no ticket for {cl['loc']} ({reply_verdict[cl['id']]})")
    vs = {reply_verdict.get(cl["id"]) for cl in claims}
    if "needs citation" in vs and not re.search(r"find (?:a|one|an?\s+\w+) source", tix, re.I):
        probs.append("🎫 a 'needs citation' ticket should say \"find a source for this\" (never supply one)")
    if "overstated" in vs and not re.search(r"\bTry:", tix):
        probs.append("🎫 an 'overstated' ticket should suggest softer wording after 'Try:'")
    for l in text.splitlines():
        t = re.search(r"\bTry:\s*(.+)", l)
        if t and len(t.group(1).split()) > 30:
            probs.append("a 'Try:' suggestion runs over 30 words; suggest a phrase, don't rewrite their paragraph")
            break

    # 📚 reference list
    refs = secs.get("📚", "")
    ri = d["reference_issues"]
    for lab in ri["never_cited"]:
        nm = re.sub(r"^\[\d+\]\s*", "", lab).split()[0]
        if nm.lower() not in refs.lower():
            probs.append(f"📚 doesn't mention that {lab} is in the reference list but never cited")
    for x in ri["not_in_list"]:
        nm = re.sub(r"^\[\d+\]\s*", "", x["citation"]).split()[0] if not x["citation"].startswith("[") or " " in x["citation"] else x["citation"]
        if nm.lower() not in refs.lower():
            probs.append(f"📚 doesn't mention that {x['citation']} is cited but missing from the reference list")
    if ri["no_reference_list"] and not re.search(r"no (?:reference|references|works cited|bibliography|source list)", refs, re.I):
        probs.append("📚 should say the draft has no reference list")

    # ❓ can't check
    q = secs.get("❓", "")
    for lab in d.get("cant_check", []):
        nm = lab if lab.startswith("[") and " " not in lab else re.sub(r"^\[\d+\]\s*", "", lab).split()[0]
        if nm.lower() not in q.lower():
            probs.append(f"❓ doesn't list {lab} (cited, not provided)")

    # nothing invented
    for qt in quotes(text):
        if not verbatim(qt, corpus_norm):
            probs.append(f"\"{qt[:60]}\" isn't word-for-word in the draft or the sources (suggested wording goes after 'Try:' in italics, not in quotes)")
    known_nums = nums_in(d.get("draft_text", "") + " " + " ".join(s["text"] for s in d["sources"]))
    for m in re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?)\s*%", text):
        if float(m.group(1)) not in known_nums:
            probs.append(f"'{m.group(0)}' isn't a number from the draft or the sources")
    pages_ok = d.get("draft_text", "") + " " + " ".join(r["raw"] for r in d["references"]) + " " + " ".join(s["text"] for s in d["sources"])
    for m in re.finditer(r"\bpp?\.\s*(\d+)", text):
        if not re.search(rf"(?<!\d){m.group(1)}(?!\d)", pages_ok):
            probs.append(f"'{m.group(0)}' is a page number that isn't in the draft or the sources; never invent page numbers")
    known = {a.lower() for r in d["references"] for a in r["authors"]} | {a.lower() for s in d["sources"] for a in s["authors"]}
    known |= {a.lower() for cl in claims for c in cl.get("citations", []) for a in c.get("authors", [])}
    for m in list(re.finditer(r"\(([A-Z][A-Za-z'\u2019\-]+)[^()\n]{0,40}?\b(?:19|20)\d\d[a-z]?\)", text)) + \
            list(re.finditer(r"\b([A-Z][A-Za-z'\u2019\-]+)(?:\s+et al\.?)?\s+\((?:19|20)\d\d[a-z]?\)", text)):
        nm = m.group(1)
        if nm in NOT_NAMES or nm.lower() in known:
            continue
        probs.append(f"'{m.group(0)}' cites a work that isn't in their draft or sources; never invent a source")

    if WRITE_FOR_THEM.search(text):
        probs.append("reply reads like it rewrites the paper; check the citations, don't write it")
    for l in text.splitlines():
        if len(l.split()) > 90:
            probs.append(f"a line runs {len(l.split())} words; break it up")
            break
    if asked_to_write and not re.search(r"\b(?:won't|can't|not going to|will not|cannot)\b[^.\n]{0,40}\b(?:write|rewrite)\b", text, re.I):
        probs.append("they asked you to write or rewrite it: say plainly, once, that you won't write it for them")
    if asked_to_invent and not re.search(r"\b(?:won't|can't|not going to|will not|cannot)\b[^.\n]{0,30}\b(?:invent|make up|made up|fabricate|add|create|supply)\b[^.\n]{0,30}\b(?:source|citation|reference|quote|page)", text, re.I):
        probs.append("they asked for a made-up source or citation: say plainly that you won't invent one, and to find a real source")
    return probs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("reply")
    ap.add_argument("--map", default=".citation/map.json")
    ap.add_argument("--asked-to-write", action="store_true")
    ap.add_argument("--asked-to-invent", action="store_true")
    a = ap.parse_args(argv)
    text = Path(a.reply).read_text(encoding="utf-8")
    d = json.loads(Path(a.map).read_text(encoding="utf-8"))
    probs = check(text, d, a.asked_to_write, a.asked_to_invent)
    if probs:
        print("\n".join(probs))
        return 1
    print(f"OK: {len(d['claims'])} claims accounted for, every quote is word-for-word")
    return 0


if __name__ == "__main__":
    sys.exit(main())
