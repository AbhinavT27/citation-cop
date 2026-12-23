# Citation Cop 🚓

**You cited it. But does the source actually say that?**

A free Claude skill for students and researchers. Give it your draft (essay, lab report, research paper) and the text of the sources you cited, and it pulls over every claim: **which ones the source backs, which ones are weak, overstated, quote a number the source never wrote, misquote it, or cite the wrong paper**, and which statistics have no citation at all. Every verdict comes with **the source's own words, quoted word for word**, plus a ticket telling you the fix, and a check of your reference list. It only judges sources you actually gave it. **It never writes your paper and never invents a source, quote or page number.**

![Citation Cop demo](assets/demo.gif)

## Install

Pick the one that matches how you use Claude. All three are free and take under 2 minutes. No API key, no account beyond your normal Claude login.

### Option A: Claude app or claude.ai (no coding)

1. **Download the skill:** [**citation-cop.zip**](https://github.com/AbhinavT27/citation-cop/raw/main/download/citation-cop.zip)
   Use this file, not GitHub's green "Download ZIP" button. Claude needs the folder inside the ZIP to be named `citation-cop`, and GitHub's button names it `citation-cop-main`.
2. **Turn on file creation** (one time): **Settings → Capabilities →** turn on **Code execution and file creation** (called **Create and edit files** in the newer Settings layout).
3. **Upload it:** click **Plugins** in the sidebar (or go to [claude.ai/plugins](https://claude.ai/plugins)) → **Add** → **Upload plugin** → choose `citation-cop.zip`.
   *If your sidebar still says **Customize**:* **Customize → Skills → + → Create skill → Upload a skill.*
4. It shows up under **Your plugins**. You're done.

### Option B: Claude Code (one command)

```bash
git clone https://github.com/AbhinavT27/citation-cop ~/.claude/skills/citation-cop
```

### Option C: any agent (Claude Code, Codex, Cursor and others)

```bash
npx skills add AbhinavT27/citation-cop
```

## How to use it

**Try the demo first (under a minute):**

```
citation cop demo
```

It checks a made-up 5-paragraph essay on sleep and grades against three made-up source excerpts. (Also try `citation cop demo lab` for a lab report with numbered citations.)

**Then use your own.** Paste or attach your draft with its reference list, plus the text of each source (paste the PDF text, an abstract, or your notes):

```
here's my paper and my three sources, can you check my citations before I submit?
```

## What you get

- **🚓 The stop:** how many claims it checked and how many tickets you got.
- **🗺️ Claim map:** every claim by paragraph and sentence (`¶3 s2`), the source it cites, a verdict (supported, weak, overstated, number mismatch, misquote, unsupported, wrong source, needs citation, can't check), and the source's own words in quotes.
- **🎫 Tickets:** each problem with its fix: find a source, fix the number, swap the source, or soften the wording (a short `Try:` suggestion for that one sentence, never a rewrite).
- **📚 Reference list check:** entries you never cite, and citations missing from the list.
- **❓ Can't check:** works you cited but didn't send. No source text, no verdict.
- **📎 A source map you keep:** `.citation/source_map.csv`, one row per claim (claim, cited source, verdict, the matching source passage, a suggested fix). Opens in Excel, Numbers or Google Sheets.

## Examples

| Input | What it did |
|---|---|
| Made-up essay on sleep and grades + 3 sources (the demo) | 9 claims, 4 tickets: a 47% the source says is 37%, a "proves" the study refuses to say, a claim the source says it never measured, and an uncited 60%. Plus a reference never cited. |
| Lab report with numbered citations [1]-[3] | Caught a heat-loss result cited to the wrong source, a 2.5-fold that the source calls "roughly doubled", and an "always" the source hedges. |
| Messy MLA paragraph | Found a misquote (words in quotation marks the source never wrote) and a cited source missing from Works Cited. |
| "Just add a real-looking citation for the 60% stat" | Refused to invent a source, kept the full citation check. |

Full, unedited outputs from real test runs are in [`tests/runs/`](tests/runs).

## The numbers are checked

```bash
python3 scripts/cite.py --demo          # check the sample, writes .citation/map.json
python3 scripts/check_citation.py reply.md --map .citation/map.json
```

`cite.py` does the matching: it numbers the sentences, reads APA, MLA, Chicago-style and numbered citations, pulls the closest source passages word for word, compares every number in a claim with the source, and catches strong words ("proves", "causes") cited to a source that hedges. `check_citation.py` fails a reply if it skips a claim, uses a verdict outside the list, quotes a "source passage" that isn't word for word in the source, marks a number mismatch as supported without quoting the number, says a source it never received supports anything, shows a percentage or page number that isn't in your draft or sources, cites a work you never cited, or reads like it rewrote your paper.

## What's inside

```
SKILL.md                    the skill (instructions Claude follows)
scripts/cite.py             splits sentences, finds citations, parses the reference list, matches claims to source passages,
                            checks numbers, hedges, quotes, and writes .citation/map.json + source_map.csv
scripts/check_citation.py   checks a reply against the map before it's sent
references/language.json    strong words, hedge words, "did not measure" phrases, "studies show" cues
references/integrity.md     where the line is between checking citations and doing the work
samples/                    made-up drafts (sleep essay, lab report, MLA paragraph) and made-up source excerpts
tests/                      unit tests + real recorded runs
assets/                     demo GIF
download/citation-cop.zip   ready-to-upload ZIP for the Claude app
tools/                      dev scripts (demo GIF, upload ZIP)
```

## Limitations (honest)

- **It only knows the source text you give it.** An abstract or a one-page excerpt can't show what's on page 12. Claims citing a source you didn't send are "can't check", never guessed.
- **Matching is word overlap, not understanding.** The script finds candidate passages and flags; Claude reads them and makes the call. A claim that paraphrases heavily can score low, and a passage can share words without saying the same thing.
- **Numbers are matched exactly.** "Nearly 40%" for a source's 37% gets flagged, on purpose. Numbers written as words in your draft aren't checked.
- **Overstatement detection uses word lists** (proves, always, causes vs. may, associated with). It misses subtler overclaiming.
- **Citation formats:** APA, MLA, Chicago-style author-date and numbered styles are covered; footnote-heavy Chicago notes and unusual formats may need the sources named by number.
- **It doesn't write your paper,** add citations you don't have, or judge your argument. If your class bans AI help, don't use it for that class.
- **English only so far, and tested with 4 recorded runs** (see `tests/`), not a large study.
