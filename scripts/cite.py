#!/usr/bin/env python3
"""Map every claim in a draft to the sources it cites: supported, weak, overstated, number mismatch, and the rest.

Usage:
  python3 scripts/cite.py --draft draft.txt --sources sources/          # writes .citation/map.json + source_map.csv, prints a digest
  python3 scripts/cite.py --draft draft.txt --source "Ramos 2021=ramos.txt" --source 3=third.txt
  python3 scripts/cite.py --demo [essay|lab|mla]

Citations it reads: (Ramos, 2021)  (Ramos & Lee, 2021, p. 4)  (Ramos et al., 2021; Lee, 2019)  Ramos (2021) found
(Ramos 4)  (Ramos and Lee 12)  [3]  [1, 4-6]  ^3  and superscript digits. A References / Works Cited list at the end of
the draft is parsed too. Sources are plain-text files (paste a PDF's text into a .txt). A first line like
"Source: Ramos, D. (2021). Title..." or a file name like ramos-2021.txt tells it which work the file is.

Nothing here reads a source it wasn't given: a citation with no source file is "can't check".
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LANG = json.loads((ROOT / "references" / "language.json").read_text(encoding="utf-8"))
VERDICTS = ["supported", "weak", "overstated", "number mismatch", "misquote", "unsupported", "wrong source",
            "needs citation", "can't check"]
PROBLEM_VERDICTS = [v for v in VERDICTS if v not in ("supported", "can't check")]
SUPPORTED_AT, WEAK_AT = 0.45, 0.2

STOP = set("""a an the and or but nor of to in on for with by is are was were be been being as at that this these those it its
from into than then there their they them we our us you your he she his her i my me so if not no do does did done has have had
which who whom whose what when where while also very more most much many some any all each every such can could would should
will may might must about above after before over under within between among per just only even still both either neither
one two three how why because however although though like found find finds show shows showed shown report reports reported
reporting according study studies research researchers author authors et al paper review survey suggest suggests suggested
said says note notes noted also new among around than up down out""".split())
for _w in ["around"]:
    STOP.discard(_w)
ABBREV = {"al", "p", "pp", "e.g", "i.e", "eg", "ie", "vs", "etc", "dr", "mr", "mrs", "ms", "prof", "fig", "no", "vol", "ed",
          "eds", "approx", "cf", "st", "jr", "sr", "u.s", "inc", "ca", "ch", "sec", "eq", "n.d", "et"}
NUMWORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
            "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
            "hundred": 100, "half": 50}
SUP = "\u00b9\u00b2\u00b3\u2070\u2074\u2075\u2076\u2077\u2078\u2079"
SUP_MAP = {c: str(d) for c, d in zip("\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079", range(10))}
NAME = r"[A-Z][A-Za-z'\u2019\-]+"
YEAR = r"\b(1[89]\d\d|20\d\d)([a-z])?\b"
NOT_NAMES = {"See", "E", "G", "Cf", "Also", "And", "Et", "Al", "P", "Pp", "Eg", "For", "Example", "In", "As", "Cited", "Qtd",
             "Quoted", "Table", "Figure", "Fig", "Chapter", "Vol", "No", "Ibid", "Emphasis", "Original", "Para", "Ch"}
NUM_RX = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(\s*%|\s*percent\b|\s*per cent\b)?")
REPORTING = "found|finds|find|argues|argue|argued|says|say|said|notes|note|noted|reports|reported|shows|showed|explains|writes|wrote|claims|claimed|suggests|suggested|states|stated|observes|observed|concludes|concluded"
SPLIT_AFTER = re.compile(r"([\"'\u201d\u2019)\]]*(?:\s?(?:\[\d{1,3}(?:\s*[,\u2013-]\s*\d{1,3})*\]|\^\d{1,3}|[" + SUP + r"]+))*)(\s+)(?=[A-Z0-9\"\u201c(\[])")


class CiteError(ValueError):
    pass


# ---------- text helpers ----------

def stem(w):
    w = w.lower().strip("'\u2019-")
    if w.endswith(("'s", "\u2019s")):
        w = w[:-2]
    for suf, rep in (("ies", "y"), ("ing", ""), ("edly", ""), ("ed", ""), ("es", ""), ("s", ""), ("ly", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 3 and not (suf == "s" and w.endswith("ss")):
            w = w[: len(w) - len(suf)] + rep
            break
    if w.endswith("e") and len(w) > 4:
        w = w[:-1]
    return w


def tokens(s, drop=()):
    out = []
    for w in re.findall(r"[A-Za-z][A-Za-z'\u2019]*|\d+(?:[.,]\d+)?", s):
        lw = w.lower().strip("'\u2019")
        if lw in STOP or lw in drop or (len(lw) < 2):
            continue
        if lw.endswith(("'s", "\u2019s")) and lw[:-2] in drop:
            continue
        out.append(lw.replace(",", "") if lw[0].isdigit() else stem(lw))
    return out


def norm_ws(s):
    return re.sub(r"\s+", " ", s).strip()


def is_abbrev(text, i):
    if i + 1 < len(text) and text[i + 1].isdigit() and i > 0 and text[i - 1].isdigit():
        return True  # decimal point
    m = re.search(r"([A-Za-z][A-Za-z.]*)$", text[:i])
    if not m:
        return False
    w = m.group(1).lower()
    if w in ABBREV or w.rstrip(".") in ABBREV:
        return True
    if len(m.group(1)) == 1 and m.group(1).isupper():  # an initial like "T." but not "37 °C."
        j = m.start(1)
        return j == 0 or text[j - 1] in " (\n\t"  and not re.search(r"\d\s?$", text[:j])
    return False


def sentence_spans(text):
    """(start, end) spans of sentences. Doesn't split inside ( ) or [ ], after et al./p./e.g., in decimals,
    and keeps a trailing [3] or ^3 with the sentence it follows."""
    spans, start, depth, i, n = [], 0, 0, 0, len(text)
    while i < n:
        ch = text[i]
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        elif ch in ".!?" and depth == 0 and not (ch == "." and is_abbrev(text, i)):
            m = SPLIT_AFTER.match(text, i + 1)
            if m:
                end = m.start(2)
                if text[start:end].strip():
                    spans.append((start, end))
                start = m.end(2)
                i = start
                continue
        i += 1
    if text[start:].strip():
        spans.append((start, len(text)))
    out = []
    for a, b in spans:  # trim whitespace but keep exact substrings
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        out.append((a, b))
    return out


def sentences(text):
    return [text[a:b] for a, b in sentence_spans(text)]


def numbers_in(s):
    """[(value, raw, is_percent)] for digits in s."""
    out = []
    for m in NUM_RX.finditer(s):
        try:
            v = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        out.append((v, m.group(0).strip(), bool(m.group(2))))
    return out


def number_set(s):
    vals = {v for v, _, _ in numbers_in(s)}
    for w in re.findall(r"[a-z]+", s.lower()):
        if w in NUMWORDS:
            vals.add(float(NUMWORDS[w]))
    return vals


def has_phrase(text_lower, phrase):
    return re.search(r"(?<![a-z])" + re.escape(phrase) + r"(?![a-z])", text_lower) is not None


# ---------- references and sources ----------

def surnames_from(head):
    head = re.split(r"[\"\u201c]", head)[0]
    names = re.findall(r"(" + NAME + r"),\s+(?:[A-Z]\.|[A-Z][a-z]+)", head)
    names += re.findall(r"\band\s+[A-Z][a-z]+\s+(?:[A-Z]\.\s+)?(" + NAME + r")", head)
    if not names:
        names = re.findall(r"(?:[A-Z]\.\s*)+(" + NAME + r")", head)
    if not names:
        m = re.search(NAME, head)
        names = [m.group(0)] if m else []
    out = []
    for nm in names:
        nm = nm.strip("-'\u2019")
        if nm not in out and nm not in NOT_NAMES and len(nm) > 1:
            out.append(nm)
    return out


def parse_ref(raw):
    raw = norm_ws(raw)
    num = re.match(r"^\s*\[?(\d{1,3})[\].)]\s*", raw)
    body = raw[num.end():] if num else raw
    ym = re.search(YEAR, body)
    apa = re.search(r"\(\s*(?:1[89]\d\d|20\d\d|n\.d\.)", body)
    if apa and apa.start() < 220:
        head = body[:apa.start()]
    else:
        m = re.match(r"^(.*?[a-z]{2,})\.\s", body)
        head = m.group(1) if m else body[:120]
    return {"raw": raw, "number": int(num.group(1)) if num else None, "authors": surnames_from(head),
            "year": (ym.group(1) + (ym.group(2) or "")) if ym else None}


def label_of(authors, year, number=None):
    if not authors:
        nm = "Unknown author"
    elif len(authors) == 1:
        nm = authors[0]
    elif len(authors) == 2:
        nm = f"{authors[0]} & {authors[1]}"
    else:
        nm = f"{authors[0]} et al."
    lab = f"{nm} {year}" if year else nm
    return f"[{number}] {lab}" if number is not None else lab


def split_draft(text):
    """Body text and reference entries (from a References / Works Cited heading to the end)."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    idx = None
    for i, l in enumerate(lines):
        h = re.sub(r"^[#*\s]+|[*:\s]+$", "", l).lower()
        if h in LANG["reference_headings"]:
            idx = i
    if idx is None or idx < 1:
        return "\n".join(lines), [], False
    body, ref_lines = "\n".join(lines[:idx]), lines[idx + 1:]
    entries = []
    blank_sep = any(not l.strip() for l in ref_lines[1:-1]) and sum(bool(l.strip()) for l in ref_lines) > 1
    for l in ref_lines:
        if not l.strip():
            continue
        cont = (l[:1].isspace() or l.strip()[:1].islower()) and entries and not re.match(r"^\s*\[?\d{1,3}[\].)]", l)
        if cont and not blank_sep:
            entries[-1] += " " + l.strip()
        else:
            entries.append(l.strip())
    refs = []
    for k, e in enumerate(entries):
        if len(e) < 8 or not (re.search(YEAR, e) or re.match(r"^\s*\[?\d{1,3}[\].)]", e)):
            continue
        r = parse_ref(e)
        r["id"] = f"R{len(refs) + 1}"
        r["label"] = label_of(r["authors"], r["year"], r["number"])
        refs.append(r)
    return body, refs, True


def clean_source(t):
    t = t.replace("\r\n", "\n").replace("\r", "\n").replace("\u00ad", "")
    t = re.sub(r"([a-z])-\n\s*([a-z])", r"\1\2", t)  # words broken across PDF lines
    paras = [norm_ws(p) for p in re.split(r"\n\s*\n", t)]
    return "\n\n".join(p for p in paras if p)


META = re.compile(r"^\s*(?:source|reference|citation|cite as|from)\s*:\s*(.+)$", re.I)
FILE_JUNK = {"source", "sources", "excerpt", "notes", "note", "pdf", "text", "abstract", "et", "al", "and", "ref", "copy",
             "final", "the", "article", "paper", "chapter"}


def load_source(path, key=None):
    p = Path(path)
    if p.suffix.lower() in (".pdf", ".docx", ".doc", ".pages", ".rtf"):
        raise CiteError(f"{p.name} is a {p.suffix} file. Paste its text into a .txt file and pass that instead")
    if not p.exists():
        raise CiteError(f"no source file at {p}")
    raw = p.read_text(encoding="utf-8", errors="replace")
    if not raw.strip():
        raise CiteError(f"the source file {p.name} is empty")
    text = clean_source(raw)
    paras = text.split("\n\n")
    meta, body_paras = None, []
    for k, para in enumerate(paras):
        m = META.match(para)
        if m and k < 3 and meta is None:
            meta = m.group(1)
        elif re.fullmatch(r"\[[^\]]*\]", para.strip()) and k < 4:
            continue
        else:
            body_paras.append(para)
    if not body_paras:
        raise CiteError(f"the source file {p.name} has a header but no text to check against")
    src = {"file": p.name, "authors": [], "year": None, "number": None, "text": text, "body": body_paras}
    info = parse_ref(meta) if meta else None
    if key:
        k = key.strip()
        if re.fullmatch(r"\[?\d{1,3}\]?", k):
            src["number"] = int(k.strip("[]"))
        else:
            ym = re.search(YEAR, k)
            src["year"] = (ym.group(1) + (ym.group(2) or "")) if ym else None
            src["authors"] = [w for w in re.findall(NAME, k) if w not in NOT_NAMES]
    if info and not src["authors"]:
        src["authors"], src["year"] = info["authors"], src["year"] or info["year"]
        if info["number"] is not None and src["number"] is None:
            src["number"] = info["number"]
    if not src["authors"] and src["number"] is None:
        toks = [t for t in re.split(r"[-_\s.]+", p.stem) if t]
        nums = [t for t in toks if re.fullmatch(r"\[?(?:ref)?\d{1,3}\]?", t, re.I)]
        if nums:
            src["number"] = int(re.sub(r"\D", "", nums[0]))
        yr = [t for t in toks if re.fullmatch(r"(?:1[89]|20)\d\d[a-z]?", t)]
        src["year"] = src["year"] or (yr[0] if yr else None)
        src["authors"] = [t.capitalize() for t in toks if t.isalpha() and t.lower() not in FILE_JUNK and len(t) > 1]
    if not src["authors"] and src["number"] is None:
        first = parse_ref(body_paras[0][:300])
        if first["year"]:
            src["authors"], src["year"] = first["authors"], first["year"]
    words = sum(len(b.split()) for b in body_paras)
    src["words"] = words
    src["excerpt_only"] = words < 60
    src["numbers"] = sorted(number_set(" ".join(body_paras)))
    return src


# ---------- citations in a sentence ----------

def parse_citations(s, known_surnames):
    """Citations in one sentence -> (list of cites, claim text with markers removed)."""
    cites, cut = [], []
    for m in re.finditer(r"\(([^()]{1,220})\)", s):
        parts, got = m.group(1).split(";"), False
        for part in parts:
            ym = re.search(YEAR + r"|\bn\.d\.", part)
            page = re.search(r"\bpp?\.\s*(\d+(?:\s*[-\u2013]\s*\d+)?)", part)
            if ym:
                before = part[:ym.start()]
                names = [w for w in re.findall(NAME, before) if w not in NOT_NAMES]
                kind = "author-date"
                if not names:
                    nm = re.search(r"(" + NAME + r")(?:\s+(?:and|&)\s+(" + NAME + r")|\s+et\s+al\.?)?(?:['\u2019]s)?\s*$", s[:m.start()])
                    if not nm or nm.group(1) in NOT_NAMES:
                        continue
                    names = [x for x in nm.groups() if x]
                    kind = "narrative"
                year = (ym.group(1) + (ym.group(2) or "")) if ym.group(1) else "n.d."
                cites.append({"marker": m.group(0) if kind == "author-date" else s[s.rfind(names[0], 0, m.start()):m.end()],
                              "style": kind, "authors": names, "year": year, "page": page.group(1) if page else None,
                              "number": None})
                got = True
                continue
            mla = re.fullmatch(r"\s*(?:see\s+)?(" + NAME + r")(?:\s+(?:and|&)\s+(" + NAME + r")|\s+et\s+al\.?)?,?\s+(?:p\.\s*)?(\d{1,4}(?:\s*[-\u2013]\s*\d{1,4})?)\s*", part)
            if mla and mla.group(1) not in NOT_NAMES:
                cites.append({"marker": m.group(0), "style": "author-page", "authors": [x for x in mla.groups()[:2] if x],
                              "year": None, "page": mla.group(3), "number": None})
                got = True
                continue
            only = re.fullmatch(r"\s*(" + NAME + r")(?:\s+(?:and|&)\s+(" + NAME + r")|\s+et\s+al\.?)?\s*", part)
            if only and only.group(1).lower() in known_surnames:
                cites.append({"marker": m.group(0), "style": "author-only", "authors": [x for x in only.groups() if x],
                              "year": None, "page": None, "number": None})
                got = True
                continue
            pg = re.fullmatch(r"\s*(?:pp?\.\s*)?(\d{1,4}(?:\s*[-\u2013]\s*\d{1,4})?)\s*", part)
            if pg and len(parts) == 1:
                named = [w for w in re.findall(NAME, s[:m.start()]) if w.lower() in known_surnames]
                if named:
                    cites.append({"marker": m.group(0), "style": "narrative-page", "authors": named[:2], "year": None,
                                  "page": pg.group(1), "number": None})
                    got = True
        if got:
            cut.append((m.start(), m.end()))
    for m in re.finditer(r"\[(\d{1,3}(?:\s*[-\u2013,]\s*\d{1,3})*)\]", s):
        for n in expand_numbers(m.group(1)):
            cites.append({"marker": m.group(0), "style": "numbered", "authors": [], "year": None, "page": None, "number": n})
        cut.append((m.start(), m.end()))
    for m in re.finditer(r"(?<=[A-Za-z.,;:)\]])(\^\d{1,3}|[" + SUP + r"]+)", s):
        raw = m.group(1).lstrip("^")
        digits = "".join(SUP_MAP.get(c, c) for c in raw)
        if m.group(1).startswith("^") or re.search(r"[a-z]{3,}[.,;:)]?$", s[:m.start()]):
            cites.append({"marker": m.group(1), "style": "numbered", "authors": [], "year": None, "page": None,
                          "number": int(digits)})
            cut.append((m.start(), m.end()))
    if not cites and known_surnames:
        for m in re.finditer(r"\b(" + NAME + r")\b", s):
            nm = m.group(1)
            if nm.lower() not in known_surnames or nm in NOT_NAMES:
                continue
            after = s[m.end():m.end() + 14].lower()
            if m.start() == 0 and not re.match(r"\s*(?:et al|and |& |['\u2019]s|\s(?:" + REPORTING + r"))", after):
                continue
            cites.append({"marker": nm, "style": "named", "authors": [nm], "year": None, "page": None, "number": None})
            break
    claim = s
    for a, b in sorted(cut, reverse=True):
        claim = claim[:a] + claim[b:]
    claim = norm_ws(re.sub(r"\s+([.,;:!?])", r"\1", claim))
    return cites, claim


def expand_numbers(spec):
    out = []
    for part in re.split(r"\s*,\s*", spec):
        r = re.match(r"(\d+)\s*[-\u2013]\s*(\d+)", part)
        if r and int(r.group(2)) - int(r.group(1)) < 30:
            out += list(range(int(r.group(1)), int(r.group(2)) + 1))
        elif part.strip().isdigit():
            out.append(int(part))
    return out


def same_year(a, b):
    if a is None or b is None:
        return True
    if a == "n.d." or b == "n.d.":
        return a == b
    if a[:4] != b[:4]:
        return False
    return len(a) == 4 or len(b) == 4 or a == b


def find_work(cite, works, refs_by_number=None):
    """The reference entry or source that a citation points to (or None)."""
    if cite["number"] is not None:
        hit = next((w for w in works if w.get("number") == cite["number"]), None)
        if hit or refs_by_number is None:
            return hit
        ref = refs_by_number.get(cite["number"])
        if not ref:
            return None
        cite = {"authors": ref["authors"], "year": ref["year"], "number": None}
    if not cite["authors"]:
        return None
    first = cite["authors"][0].lower()
    cands = [w for w in works if w["authors"] and first in [a.lower() for a in w["authors"]] and same_year(cite["year"], w["year"])]
    cands.sort(key=lambda w: (w["authors"][0].lower() != first, w["year"] is None))
    if cite["year"] is None and len({(tuple(w["authors"]), w["year"]) for w in cands}) > 1:
        cands = [w for w in cands if len(cite["authors"]) < 2 or cite["authors"][1].lower() in [a.lower() for a in w["authors"]]] or cands
    return cands[0] if cands else None


# ---------- matching a claim to source passages ----------

def candidate_passages(src):
    out = []
    for para in src["body"]:
        sents = sentences(para)
        for s in sents:
            if len(s.split()) >= 4:
                out.append({"text": s, "window": False})
        for a, b in zip(sents, sents[1:]):
            if len(a.split()) < 4 or len(b.split()) < 4:
                continue
            ia, ib = para.find(a), para.find(b)
            if ia >= 0 and ib >= ia:
                out.append({"text": para[ia:ib + len(b)], "window": True})
    return out


def score(claim_toks, passage):
    if not claim_toks:
        return 0.0
    pt = tokens(passage)
    ps = set(pt)
    c = set(claim_toks)
    recall = len(c & ps) / len(c)
    cb = set(zip(claim_toks, claim_toks[1:]))
    pb = set(zip(pt, pt[1:]))
    return min(1.0, recall + min(0.3, 0.1 * len(cb & pb)))


def best_passages(claim_toks, src, k=2):
    scored = []
    for c in candidate_passages(src):
        sc = score(claim_toks, c["text"]) - (0.08 if c["window"] else 0)
        scored.append((round(max(sc, 0), 2), len(c["text"]), c["text"]))
    scored.sort(key=lambda x: (-x[0], x[1]))
    picked = []
    for sc, _, t in scored:
        if any(t in p["text"] or p["text"] in t for p in picked):
            continue
        picked.append({"source": src["id"], "text": t, "score": sc})
        if len(picked) == k:
            break
    return picked


def strong_words(claim):
    cl = claim.lower()
    return [w for w in LANG["strong"] if has_phrase(cl, w)]


def unnegated(word, text):
    tl = text.lower()
    for m in re.finditer(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", tl):
        before = re.findall(r"[a-z']+", tl[max(0, m.start() - 50):m.start()])[-5:]
        if not any(n in before or n in " ".join(before) for n in LANG["negations"]):
            return True
    return False


def hedges(text):
    tl = text.lower()
    return [h for h in LANG["hedges"] if has_phrase(tl, h)]


def clauses(text):
    return [c for c in re.split(r"[,;:]|\b(?:while|but|so|whereas|although|though)\b", text) if c.strip()]


def contradiction(claim_toks, passages):
    """Claim words that the passage only mentions in a 'did not measure / found no / remains unknown' clause."""
    neg, pos = set(), set()
    for p in passages:
        for c in clauses(p["text"]):
            ct = set(tokens(c))
            if any(has_phrase(c.lower(), cue) for cue in LANG["contradiction_cues"]):
                neg |= ct
            else:
                pos |= ct
    only = (set(claim_toks) & neg) - pos
    if len(only) >= 2 or (only and len(only) >= 0.2 * max(1, len(set(claim_toks)))):
        cue = next((cue for p in passages for cue in LANG["contradiction_cues"] if has_phrase(p["text"].lower(), cue)), "")
        return sorted(only), cue
    return [], ""


def quotes_in(s):
    return [q.strip() for q in re.findall(r"\"([^\"]{8,}?)\"|\u201c([^\u201d]{8,}?)\u201d", s) for q in q if q and len(q.split()) >= 3]


def qnorm(s):
    s = s.replace("\u201c", '"').replace("\u201d", '"').replace("\u2018", "'").replace("\u2019", "'")
    s = s.replace("\u2013", "-").replace("\u2014", "-").replace("\u2026", "...")
    return norm_ws(s).lower().strip(" .,;:")


def check_claim(cl, cites, sources, all_sources):
    provided = [sources[c["source"]] for c in cites if c.get("source")]
    provided = list({s["id"]: s for s in provided}.values())
    drop = {a.lower() for c in cites for a in c["authors"]}
    ctoks = tokens(cl["claim"], drop)
    cl["flags"], cl["passages"] = [c["year_differs"] for c in cites if c.get("year_differs")], []
    cl["numbers"] = [raw for _, raw, _ in numbers_in(cl["claim"])]
    if not provided:
        cl["label"] = "can't check"
        cl["flags"].append("cited work not provided")
        return
    passages = []
    for s in provided:
        passages += best_passages(ctoks, s)
    passages.sort(key=lambda p: -p["score"])
    cl["passages"] = passages[:2] if len(provided) == 1 else passages[:3]
    best = cl["passages"][0]["score"] if cl["passages"] else 0
    cl["best_score"] = best
    have = set()
    for s in provided:
        have |= set(s["numbers"])
    missing = [raw for v, raw, _ in numbers_in(cl["claim"]) if v not in have]
    cl["numbers_missing"] = missing
    if missing:
        top_nums = []
        for p in cl["passages"][:1]:
            top_nums = [raw for _, raw, _ in numbers_in(p["text"])]
        cl["source_numbers_in_best_passage"] = top_nums
        cl["flags"].append("number not found in source: " + ", ".join(missing))
    better = None
    for s in all_sources.values():
        if s["id"] in {p["id"] for p in provided}:
            continue
        bp = best_passages(ctoks, s, 1)
        if bp and bp[0]["score"] >= max(SUPPORTED_AT, best + 0.2):
            if not better or bp[0]["score"] > better["passage"]["score"]:
                better = {"source": s["id"], "label": s["label"], "passage": bp[0]}
    cl["better_source"] = better
    sw = strong_words(cl["claim"])
    joined = " ".join(p["text"] for p in cl["passages"][:2])
    hs = hedges(joined)
    over = [w for w in sw if not unnegated(w, joined)] if hs else []
    cl["strong_words"], cl["hedges_in_source"] = sw, hs
    if over:
        cl["flags"].append(f"claim says '{over[0]}' but the source hedges: " + ", ".join(hs[:4]))
    neg_only, cue = contradiction(ctoks, cl["passages"][:2])
    if neg_only:
        shown = []
        for w in re.findall(r"[A-Za-z][A-Za-z'\u2019]*", cl["claim"]):
            if stem(w) in neg_only and w.lower() not in [x.lower() for x in shown]:
                shown.append(w)
        cl["flags"].append(f"source says '{cue}' about: " + ", ".join(shown or neg_only))
    bad_quotes = []
    src_norm = " ".join(qnorm(s["text"]) for s in provided)
    for q in quotes_in(cl["text"]):
        if qnorm(q) not in src_norm:
            bad_quotes.append(q)
    cl["quotes_not_in_source"] = bad_quotes
    if bad_quotes:
        cl["flags"].append("quoted words not found in the source")
    unprovided = [c["label"] for c in cites if not c.get("source")]
    if unprovided and (best < SUPPORTED_AT or missing or bad_quotes or over or neg_only):
        cl["flags"].append("partly checked: " + ", ".join(dict.fromkeys(unprovided)) +
                           " not provided, and the provided source doesn't settle it on its own")
        cl["label"] = "can't check"
    elif better and best < SUPPORTED_AT:
        cl["flags"].append(f"matches {better['label']} better than the cited source")
        cl["label"] = "wrong source"
    elif bad_quotes:
        cl["label"] = "misquote"
    elif best < WEAK_AT:
        cl["label"] = "unsupported"
    elif missing:
        cl["label"] = "number mismatch"
    elif neg_only:
        cl["label"] = "unsupported"
    elif over:
        cl["label"] = "overstated"
    elif best >= SUPPORTED_AT:
        cl["label"] = "supported"
    elif best >= WEAK_AT:
        cl["label"] = "weak"
    else:
        cl["label"] = "unsupported"


def factual_uncited(s):
    sl = s.lower()
    if re.match(r"\s*(?:in this (?:essay|paper|report)|this (?:essay|paper|report)|i (?:will|think|believe|argue))", sl):
        return None
    nums = [raw for v, raw, pct in numbers_in(s) if pct or not (1900 <= v <= 2099 and float(v).is_integer())]
    if nums:
        return "has a number (" + ", ".join(nums[:3]) + ")"
    for cue in LANG["factual_cues"]:
        if has_phrase(sl, cue):
            return f"says '{cue}'"
    if re.search(r"\bresearch\b[^.]{0,40}\b(?:shows?|suggests?|finds?|found|has shown|proves?)\b", sl) or \
       re.search(r"\bstud(?:y|ies)\b[^.]{0,30}\b(?:show|shows|suggest|suggests|find|finds|found|prove|proves)\b", sl):
        return "points to research without naming it"
    return None


# ---------- whole draft ----------

def body_paragraphs(body):
    body = body.replace("\r\n", "\n").strip()
    blocks = [b.strip() for b in re.split(r"\n\s*\n", body) if b.strip()]
    if len(blocks) <= 2 and body.count("\n") >= 2:
        blocks = [l.strip() for l in body.split("\n") if l.strip()]
    paras = []
    for b in blocks:
        lines = b.split("\n")
        while lines and is_heading(lines[0]) and len(lines) > 1:
            lines = lines[1:]
        b = norm_ws(" ".join(lines))
        if is_heading(b):
            continue
        paras.append(b)
    return paras


def is_heading(line):
    l = line.strip()
    if l.startswith("#"):
        return True
    if re.search(r"[.!?][\"'\u201d\u2019)\]]*\s*$", l) or re.search(r"\[\d+\]\s*$|\)\s*$", l) and re.search(YEAR + r"|\[\d", l):
        return False
    return len(l.split()) <= 14


def analyze(draft_text, source_items):
    if not draft_text or not draft_text.strip():
        raise CiteError("the draft is empty")
    body, refs, had_heading = split_draft(draft_text)
    paras = body_paragraphs(body)
    if not paras or not any(re.search(r"[a-z]{3,}.*[.!?]", p) for p in paras):
        raise CiteError("couldn't find any sentences in the draft. Paste the paper's text (a References list alone isn't enough)")
    sources = {}
    for i, (key, path) in enumerate(source_items):
        s = load_source(path, key)
        s["id"] = f"S{i + 1}"
        sources[s["id"]] = s
    refs_by_number = {r["number"]: r for r in refs if r["number"] is not None}
    for s in sources.values():
        if s["number"] is not None and not s["authors"] and s["number"] in refs_by_number:
            r = refs_by_number[s["number"]]
            s["authors"], s["year"] = r["authors"], r["year"]
        if s["number"] is None and refs_by_number:
            r = find_work({"authors": s["authors"], "year": s["year"], "number": None}, list(refs_by_number.values()))
            if r:
                s["number"] = r["number"]
        if s["authors"]:
            s["label"] = label_of(s["authors"], s["year"], s["number"])
        else:
            s["label"] = (f"[{s['number']}] " if s["number"] is not None else "") + f"({s['file']})"
    known = {a.lower() for w in list(refs) + list(sources.values()) for a in w["authors"]}
    claims, all_cites, n_sent = [], [], 0
    for pi, para in enumerate(paras, 1):
        prev_cites = None
        for si, s in enumerate(sentences(para), 1):
            n_sent += 1
            cites, claim = parse_citations(s, known)
            inherited = None
            if not cites and prev_cites and any(s.startswith(w + " ") for w in LANG["continuation_starts"]):
                cites = [dict(c, marker="(continues the citation before it)") for c in prev_cites]
                inherited = f"\u00b6{pi} s{si - 1}"
            entry = {"id": None, "loc": f"\u00b6{pi} s{si}", "paragraph": pi, "sentence": si, "text": s, "claim": claim}
            if cites:
                for c in cites:
                    ref = find_work(c, refs) if refs else None
                    src = find_work(c, list(sources.values()), refs_by_number)
                    if not src and c["authors"] and c["year"]:
                        same = [w for w in sources.values() if w["authors"] and w["authors"][0].lower() == c["authors"][0].lower()]
                        if len(same) == 1:
                            src = same[0]
                            c["year_differs"] = f"cited as {c['year']}, the source file is {src['year'] or 'undated'}"
                    c["reference"] = ref["id"] if ref else None
                    c["source"] = src["id"] if src else None
                    if c["number"] is not None:
                        rr = refs_by_number.get(c["number"])
                        c["label"] = rr["label"] if rr else (src["label"] if src else f"[{c['number']}]")
                    else:
                        if ref:
                            c["label"] = ref["label"]
                        elif src and not c.get("year_differs"):
                            c["label"] = src["label"]
                        else:
                            c["label"] = label_of(c["authors"], c["year"])
                entry.update(kind="cited", citations=cites, inherited_from=inherited)
                if not inherited:
                    all_cites += cites
                check_claim(entry, cites, sources, sources)
                claims.append(entry)
                prev_cites = [c for c in cites if not inherited] or prev_cites
            else:
                why = factual_uncited(s)
                if why:
                    entry.update(kind="uncited", citations=[], inherited_from=None, label="needs citation",
                                 flags=[f"no citation, and it {why}"], passages=[],
                                 numbers=[raw for _, raw, _ in numbers_in(claim)])
                    claims.append(entry)
    for k, c in enumerate(claims, 1):
        c["id"] = f"C{k}"
    cited_refs = {c["reference"] for c in all_cites if c.get("reference")}
    for r in refs:
        r["cited"] = r["id"] in cited_refs
        src = find_work({"authors": r["authors"], "year": r["year"], "number": r["number"]}, list(sources.values()))
        r["source"] = src["id"] if src else None
    not_in_list, seen = [], set()
    if refs:
        for c in all_cites:
            if not c.get("reference"):
                key = c["label"]
                if key not in seen:
                    seen.add(key)
                    close = next((r for r in refs if c["authors"] and r["authors"] and
                                  r["authors"][0].lower() == c["authors"][0].lower()), None)
                    not_in_list.append({"citation": key, "marker": c["marker"],
                                        "close_match": close["label"] if close else None})
    cant, seen = [], set()
    for c in all_cites:
        if not c.get("source") and c["label"] not in seen:
            seen.add(c["label"])
            cant.append(c["label"])
    used = {c["source"] for c in all_cites if c.get("source")}
    labels = {}
    for c in claims:
        labels[c["label"]] = labels.get(c["label"], 0) + 1
    styles = {c["style"] for c in all_cites}
    style = "none" if not styles else ("numbered" if styles == {"numbered"} else
                                       "author-date" if styles <= {"author-date", "narrative"} else
                                       "author-page" if styles <= {"author-page", "narrative-page", "author-only"} else "mixed")
    return {
        "style": style, "paragraphs": len(paras), "sentences": n_sent,
        "draft_text": body.strip(),
        "has_reference_list": bool(refs), "reference_heading_found": had_heading,
        "references": refs,
        "sources": [{k: v for k, v in s.items() if k != "body"} for s in sources.values()],
        "claims": claims,
        "reference_issues": {"never_cited": [r["label"] for r in refs if not r["cited"]], "not_in_list": not_in_list,
                             "no_reference_list": not refs},
        "cant_check": cant,
        "unused_sources": [s["label"] for s in sources.values() if s["id"] not in used],
        "counts": {"claims": len(claims), "cited": sum(c["kind"] == "cited" for c in claims),
                   "needs_citation": sum(c["kind"] == "uncited" for c in claims), "labels": labels,
                   "problems": sum(c["label"] in PROBLEM_VERDICTS for c in claims)},
        "verdicts": VERDICTS,
    }


def digest(d):
    c = d["counts"]
    L = [f"{d['paragraphs']} paragraphs, {d['sentences']} sentences. {c['claims']} claims checked "
         f"({c['cited']} cited, {c['needs_citation']} need a citation). Citation style: {d['style']}."]
    if c["claims"]:
        L.append("Preliminary: " + ", ".join(f"{n} {v}" for v, n in sorted(c["labels"].items(), key=lambda kv: VERDICTS.index(kv[0]))) +
                 f". {c['problems']} possible tickets.")
    for cl in d["claims"]:
        who = ", ".join(sorted({x["label"] for x in cl["citations"]})) or "no citation"
        sc = f"  match {cl['best_score']:.2f}" if cl.get("best_score") is not None else ""
        L.append(f"  {cl['loc']:<7} [{cl['label']}]  {who}{sc}" + (f"  (continues {cl['inherited_from']})" if cl.get("inherited_from") else ""))
        L.append(f"          \"{cl['claim'][:90]}{'...' if len(cl['claim']) > 90 else ''}\"")
        for f in cl["flags"]:
            L.append(f"          ! {f}")
        if cl.get("source_numbers_in_best_passage"):
            L.append(f"          source's numbers in best passage: {', '.join(cl['source_numbers_in_best_passage'])}")
    ri = d["reference_issues"]
    nil = [x["citation"] + (f" (list has {x['close_match']}: year or spelling typo?)" if x.get("close_match") else "")
           for x in ri["not_in_list"]]
    if ri["no_reference_list"]:
        L.append("Reference list: none found in the draft.")
    else:
        L.append(f"Reference list: {len(d['references'])} entries. Never cited: {', '.join(ri['never_cited']) or 'none'}. "
                 f"Cited but not in the list: {', '.join(nil) or 'none'}.")
    if d["cant_check"]:
        L.append("Not provided (can't check): " + ", ".join(d["cant_check"]))
    if d["unused_sources"]:
        L.append("Provided but never cited: " + ", ".join(d["unused_sources"]))
    if not d["sources"] and c["cited"]:
        L.append("No source files given: every cited claim is can't check.")
    short = [s["label"] for s in d["sources"] if s["excerpt_only"]]
    if short:
        L.append("Short excerpts only (verdicts are only as good as the excerpt): " + ", ".join(short))
    return "\n".join(L)


# ---------- keepable export ----------

SOURCE_MAP_FIELDS = ["claim_id", "location", "claim", "cited_source", "verdict", "match_score", "passage_source",
                     "source_passage", "suggested_fix"]
NO_PASSAGE = {"unsupported", "needs citation", "can't check"}


def suggested_fix(cl, labels):
    v = cl["label"]
    who = ", ".join(dict.fromkeys(c["label"] for c in cl.get("citations", []))) or "a source"
    if v == "supported":
        return "No fix needed."
    if v == "weak":
        return "The passage only partly says this: cite a closer passage or narrow the claim to what it says."
    if v == "overstated":
        strong = [w for w in cl.get("strong_words", []) if w] or ["the strong wording"]
        hedge = ", ".join(cl.get("hedges_in_source", [])[:3])
        return f"Soften '{strong[0]}': the source hedges ({hedge})." if hedge else f"Soften '{strong[0]}' to match the source."
    if v == "number mismatch":
        src_nums = ", ".join(cl.get("source_numbers_in_best_passage") or []) or "none"
        return f"Check the number: {', '.join(cl.get('numbers_missing', []))} isn't in {who}. Numbers in the closest passage: {src_nums}."
    if v == "misquote":
        return "Copy the quote word for word from the source, or paraphrase it without quote marks."
    if v == "wrong source":
        b = cl.get("better_source")
        return f"Cite {b['label']} for this instead, or cut the claim." if b else "Swap to a source that says this, or cut the claim."
    if v == "unsupported":
        why = next((f for f in cl.get("flags", []) if f.startswith("source says")), None)
        return (f"{who} doesn't back this ({why}): swap to a provided source that does, or cut the claim." if why
                else f"{who} doesn't say this: swap to a provided source that does, or cut the claim.")
    if v == "needs citation":
        return "Find a source for this, or cut it."
    if v == "can't check":
        missing = [c["label"] for c in cl.get("citations", []) if not c.get("source")] or [who]
        return "Send the text of " + ", ".join(dict.fromkeys(missing)) + " so it can be checked."
    return ""


def source_map_rows(d):
    labels = {s["id"]: s["label"] for s in d["sources"]}
    rows = []
    for cl in d["claims"]:
        v = cl["label"]
        passage, psrc = "", ""
        if v == "wrong source" and cl.get("better_source"):
            psrc, passage = cl["better_source"]["label"], cl["better_source"]["passage"]["text"]
        elif cl.get("passages") and (v not in NO_PASSAGE or (v == "unsupported" and cl.get("best_score", 0) >= WEAK_AT)):
            # an unsupported claim keeps its passage only when the passage is on topic (e.g. "did not measure ...")
            psrc, passage = labels.get(cl["passages"][0]["source"], ""), cl["passages"][0]["text"]
        rows.append({"claim_id": cl["id"], "location": cl["loc"], "claim": cl["claim"],
                     "cited_source": "; ".join(dict.fromkeys(c["label"] for c in cl.get("citations", []))) or "no citation",
                     "verdict": v, "match_score": cl.get("best_score", ""), "passage_source": psrc,
                     "source_passage": passage, "suggested_fix": suggested_fix(cl, labels)})
    return rows


def write_source_map(d, path):
    rows = source_map_rows(d)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SOURCE_MAP_FIELDS)
        w.writeheader()
        w.writerows(rows)
    return rows


DEMOS = {"essay": ("sleep-essay.txt", "sources"), "lab": ("lab-report.txt", "lab-sources"), "mla": ("mla-paragraph.txt", "sources")}


def collect_sources(dirs, items):
    out = []
    for d in dirs or []:
        p = Path(d)
        if not p.is_dir():
            raise CiteError(f"no folder at {p}")
        files = sorted(f for f in p.iterdir() if f.is_file() and f.suffix.lower() in (".txt", ".md", ".text", ".pdf", ".docx"))
        if not files:
            raise CiteError(f"no .txt or .md source files in {p}")
        out += [(None, str(f)) for f in files]
    for it in items or []:
        if "=" in it and not Path(it).exists():
            k, v = it.split("=", 1)
            out.append((k, v))
        else:
            out.append((None, it))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--draft")
    ap.add_argument("--sources", action="append", help="folder of source text files (repeatable)")
    ap.add_argument("--source", action="append", help="one source file, optionally KEY=PATH like 'Ramos 2021=ramos.txt' or 3=ref3.txt")
    ap.add_argument("--out", default=".citation/map.json")
    ap.add_argument("--demo", nargs="?", const="essay", choices=sorted(DEMOS))
    a = ap.parse_args(argv)
    if a.demo or not a.draft:
        if not a.demo and not a.draft:
            a.demo = "essay"
        f, folder = DEMOS[a.demo]
        a.draft, a.sources, a.source = str(ROOT / "samples" / f), [str(ROOT / "samples" / folder)], None
    try:
        dp = Path(a.draft)
        if dp.suffix.lower() in (".pdf", ".docx", ".doc"):
            raise CiteError(f"{dp.name} is a {dp.suffix} file. Paste the draft's text into a .txt file")
        d = analyze(dp.read_text(encoding="utf-8", errors="replace"), collect_sources(a.sources, a.source))
    except FileNotFoundError as e:
        print(f"error: no file at {e.filename}", file=sys.stderr)
        return 2
    except CiteError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    sm = out.parent / "source_map.csv"
    write_source_map(d, sm)
    print(digest(d))
    print(f"Saved {out}")
    print(f"Export: {sm} (claim, cited source, verdict, source passage, suggested fix)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
