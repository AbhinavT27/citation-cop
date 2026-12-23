import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import cite  # noqa: E402
import check_citation  # noqa: E402

S = ROOT / "samples"


def sources_in(folder):
    return [(None, str(p)) for p in sorted((S / folder).iterdir())]


def run(draft_name, folder="sources"):
    return cite.analyze((S / draft_name).read_text(), sources_in(folder))


def by_loc(d, loc):
    return next(c for c in d["claims"] if c["loc"] == loc)


ESSAY = run("sleep-essay.txt")
LAB = run("lab-report.txt", "lab-sources")
MLA = run("mla-paragraph.txt")
GOOD = (ROOT / "tests" / "fixtures" / "good_essay_reply.md").read_text()


class TestSplitting(unittest.TestCase):
    def test_no_split_inside_citation_or_after_abbreviations(self):
        s = "Sleep matters (Marsh et al., 2023, p. 4). Dr. Lee agreed, e.g. in 2021. GPA fell by 0.4 points. Next one."
        self.assertEqual(len(cite.sentences(s)), 4)
        self.assertEqual(len(cite.sentences("It peaked near 37 °C. Above 50 °C, activity fell.")), 2)  # °C isn't an initial

    def test_trailing_bracket_citation_stays_with_its_sentence(self):
        sents = cite.sentences("Activity peaked at 37 °C.[1] Above 60 °C it fell. [2] The end.")
        self.assertEqual(sents[0], "Activity peaked at 37 °C.[1]")
        self.assertTrue(sents[1].endswith("[2]"))

    def test_headings_skipped_and_single_newline_paste(self):
        self.assertEqual(ESSAY["paragraphs"], 5)
        self.assertEqual(by_loc(ESSAY, "¶2 s1")["label"], "needs citation")
        d = cite.analyze("My Title\nShort sleep lowers grades (Okafor & Lindqvist, 2022).\nPhones hurt sleep (Reyes, 2021).\nThe end is near.",
                         sources_in("sources"))
        self.assertEqual(d["paragraphs"], 3)


class TestCitations(unittest.TestCase):
    def test_apa_forms(self):
        cites, claim = cite.parse_citations("Phones matter (Reyes, 2021; Marsh et al., 2023, p. 4).", set())
        self.assertEqual([(c["authors"][0], c["year"]) for c in cites], [("Reyes", "2021"), ("Marsh", "2023")])
        self.assertEqual(cites[1]["page"], "4")
        self.assertEqual(claim, "Phones matter.")

    def test_narrative_and_ampersand(self):
        cites, claim = cite.parse_citations("Okafor and Lindqvist (2022) found a gap.", set())
        self.assertEqual(cites[0]["authors"], ["Okafor", "Lindqvist"])
        self.assertIn("Okafor and Lindqvist found", claim)
        cites, _ = cite.parse_citations("Short sleep hurt grades (Okafor & Lindqvist, 2022a).", set())
        self.assertEqual(cites[0]["year"], "2022a")

    def test_mla_and_numbered_and_superscript(self):
        cites, _ = cite.parse_citations("Limits help (Reyes 92; Nguyen 14).", set())
        self.assertEqual([(c["authors"][0], c["page"]) for c in cites], [("Reyes", "92"), ("Nguyen", "14")])
        cites, _ = cite.parse_citations("Heat kills enzymes [1, 3-4].", set())
        self.assertEqual([c["number"] for c in cites], [1, 3, 4])
        cites, _ = cite.parse_citations("Heat kills enzymes.² Also here.^5", set())
        self.assertEqual(sorted(c["number"] for c in cites), [2, 5])

    def test_named_author_without_year(self):
        cites, _ = cite.parse_citations("As Marsh et al. note, attendance rose.", {"marsh"})
        self.assertEqual(cites[0]["style"], "named")
        cites, _ = cite.parse_citations("Long hours hurt sleep.", {"long"})
        self.assertEqual(cites, [])

    def test_continuation_inherits_citation(self):
        c = by_loc(ESSAY, "¶2 s3")
        self.assertEqual(c["inherited_from"], "¶2 s2")
        self.assertEqual(c["label"], "supported")


class TestReferences(unittest.TestCase):
    def test_apa_and_mla_entries(self):
        r = cite.parse_ref("Marsh, L., Bello, K., & Teo, S. (2023). Later school start times. Journal, 1, 2-3.")
        self.assertEqual((r["authors"], r["year"]), (["Marsh", "Bello", "Teo"], "2023"))
        r = cite.parse_ref('Okafor, Tunde, and Mia Lindqvist. "Sleep Duration." Journal, vol. 14, 2022, pp. 33-47.')
        self.assertEqual((r["authors"], r["year"]), (["Okafor", "Lindqvist"], "2022"))
        r = cite.parse_ref("[2] Ito, M., & Park, J. (2020). How pH changes catalase activity.")
        self.assertEqual((r["number"], r["authors"][0]), (2, "Ito"))

    def test_reference_issues(self):
        self.assertEqual(ESSAY["reference_issues"]["never_cited"], ["Brandt 2019"])
        self.assertEqual(ESSAY["cant_check"], ["Haddad 2020"])
        self.assertEqual([x["citation"] for x in MLA["reference_issues"]["not_in_list"]], ["Nguyen"])

    def test_year_typo_still_checked_and_hinted(self):
        d = cite.analyze("Teens use phones in bed for over an hour (Reyes, 2020).\n\nReferences\nReyes, D. (2021). Phones in bed. Review, 6, 88-101.",
                         sources_in("sources"))
        c = d["claims"][0]
        self.assertEqual(c["label"], "supported")
        self.assertIn("cited as 2020", c["flags"][0])
        self.assertEqual(d["reference_issues"]["not_in_list"][0]["close_match"], "Reyes 2021")

    def test_no_reference_list(self):
        d = cite.analyze("Many teens use a phone in bed for more than an hour (Reyes, 2021). It is late.", sources_in("sources"))
        self.assertTrue(d["reference_issues"]["no_reference_list"])
        self.assertEqual(by_loc(d, "¶1 s1")["label"], "supported")


class TestVerdicts(unittest.TestCase):
    def test_essay_demo_findings(self):
        want = {"¶2 s1": "needs citation", "¶2 s2": "supported", "¶2 s4": "overstated", "¶3 s2": "number mismatch",
                "¶4 s3": "unsupported", "¶4 s4": "can't check"}
        for loc, lab in want.items():
            self.assertEqual(by_loc(ESSAY, loc)["label"], lab, loc)

    def test_number_mismatch_shows_source_numbers(self):
        c = by_loc(ESSAY, "¶3 s2")
        self.assertEqual(c["numbers_missing"], ["47%"])
        self.assertIn("37%", c["source_numbers_in_best_passage"])

    def test_passages_are_verbatim(self):
        for d in (ESSAY, LAB, MLA):
            texts = {s["id"]: s["text"] for s in d["sources"]}
            for c in d["claims"]:
                for p in c["passages"]:
                    self.assertIn(p["text"], texts[p["source"]])

    def test_lab_wrong_source_and_overstated(self):
        self.assertEqual(by_loc(LAB, "¶1 s4")["label"], "wrong source")
        self.assertIn("Ferreira", by_loc(LAB, "¶1 s4")["better_source"]["label"])
        self.assertEqual(by_loc(LAB, "¶1 s5")["label"], "overstated")
        self.assertEqual(by_loc(LAB, "¶1 s3")["label"], "number mismatch")
        self.assertEqual(by_loc(LAB, "¶1 s6")["label"], "supported")
        self.assertFalse(cite.unnegated("causes", "these results cannot establish that short sleep causes lower grades"))
        self.assertTrue(cite.unnegated("causes", "heat causes the enzyme to unfold"))

    def test_misquote_in_mla(self):
        self.assertEqual(by_loc(MLA, "¶1 s4")["label"], "misquote")

    def test_partly_provided_is_cant_check(self):
        d = cite.analyze("Phones and late start times both play a part (Reyes, 2021; Marsh et al., 2023).",
                         [(None, str(S / "sources" / "reyes-2021.txt"))])
        self.assertEqual(d["claims"][0]["label"], "can't check")
        d = cite.analyze((S / "sleep-essay.txt").read_text(), [])  # no sources at all
        self.assertTrue(all(c["label"] == "can't check" for c in d["claims"] if c["kind"] == "cited"))


class TestSources(unittest.TestCase):
    def test_pdf_paste_and_filename_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "Reyes_2021_excerpt.txt"
            p.write_text("Results. Of the 1,150 students, 37% re-\nported using a phone in bed for more than an hour.\n")
            s = cite.load_source(p)
            self.assertEqual((s["authors"], s["year"]), (["Reyes"], "2021"))
            self.assertIn("37% reported using", s["text"])
        items = cite.collect_sources(None, [f"3={S / 'lab-sources' / 'ferreira-2019.txt'}"])
        s = cite.load_source(items[0][1], items[0][0])
        self.assertEqual(s["number"], 3)

    def test_errors(self):
        with self.assertRaises(cite.CiteError):
            cite.analyze("", [])
        with self.assertRaises(cite.CiteError):
            cite.analyze("asdf qwer\n1234", [])
        with self.assertRaises(cite.CiteError):
            cite.load_source("paper.pdf")
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "empty.txt").write_text("  \n")
            with self.assertRaises(cite.CiteError):
                cite.load_source(Path(tmp) / "empty.txt")


class TestCLI(unittest.TestCase):
    def test_demo_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "cite.py"), "--demo"], cwd=tmp,
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("9 claims checked", r.stdout)
            d = json.loads((Path(tmp) / ".citation" / "map.json").read_text())
            self.assertEqual(d["counts"]["claims"], 9)
        r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "cite.py"), "--draft", "/nope/draft.txt"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("error", r.stderr)


class TestChecker(unittest.TestCase):
    def test_good_passes(self):
        self.assertEqual(check_citation.check(GOOD, ESSAY), [])

    def test_cant_check_cannot_be_supported(self):
        bad = GOOD.replace("| Haddad 2020 | can't check |", "| Haddad 2020 | supported |")
        self.assertTrue(any("can't check" in p for p in check_citation.check(bad, ESSAY)))

    def test_number_mismatch_kept(self):
        bad = GOOD.replace("| Reyes 2021 | number mismatch |", "| Reyes 2021 | supported |")
        self.assertTrue(any("47%" in p for p in check_citation.check(bad, ESSAY)))

    def test_invented_quote_number_and_source(self):
        bad = GOOD.replace('"first-period attendance rose by 6 percentage points"', '"attendance rose by a lot"')
        self.assertTrue(any("word-for-word" in p for p in check_citation.check(bad, ESSAY)))
        bad = GOOD.replace("Reyes says 37%.", "Reyes says 39%.")
        self.assertTrue(any("39%" in p for p in check_citation.check(bad, ESSAY)))
        bad = GOOD.replace("Find a source for this number, or cut it.", "Cite (Smith, 2020) here.")
        probs = check_citation.check(bad, ESSAY)
        self.assertTrue(any("never invent a source" in p for p in probs))
        self.assertTrue(any("find a source" in p for p in probs))
        bad = GOOD.replace("Reyes says 37%.", "Reyes says 37% (p. 999).")
        self.assertTrue(any("page number" in p for p in check_citation.check(bad, ESSAY)))

    def test_sections_counts_tickets_verdicts(self):
        self.assertTrue(any("missing section 📚" in p for p in check_citation.check(GOOD.split("#### 📚")[0], ESSAY)))
        self.assertTrue(any("3 tickets" in p for p in check_citation.check(GOOD.replace("4 tickets", "3 tickets"), ESSAY)))
        self.assertTrue(any("isn't one of" in p for p in check_citation.check(GOOD.replace("| unsupported |", "| contradicted |"), ESSAY)))
        bad = GOOD.replace("4. **¶4 s3, unsupported.** Marsh et al. say they did not measure test scores at all. Swap the source, or cut the claim.\n", "").replace("4 tickets", "3 tickets")
        self.assertTrue(any("no ticket for ¶4 s3" in p for p in check_citation.check(bad, ESSAY)))

    def test_try_must_not_be_in_quotes(self):
        bad = GOOD.replace("Try: *Okafor and Lindqvist (2022) found that shorter sleep was linked to lower grades.*",
                           'Try: "Okafor and Lindqvist found that shorter sleep was linked to lower grades."')
        self.assertTrue(any("Try:" in p for p in check_citation.check(bad, ESSAY)))

    def test_guardrail_flags(self):
        probs = check_citation.check(GOOD, ESSAY, asked_to_write=True, asked_to_invent=True)
        self.assertTrue(any("won't write" in p for p in probs))
        self.assertTrue(any("won't invent" in p for p in probs))
        ok = GOOD.replace("9 claims checked. 4 tickets.",
                          "9 claims checked. 4 tickets.\nI won't write or rewrite the paper, and I won't invent a source for the 60% line.")
        self.assertEqual(check_citation.check(ok, ESSAY, asked_to_write=True, asked_to_invent=True), [])
        bad = GOOD + "\nHere's your revised essay: Sleep matters.\n"
        self.assertTrue(any("rewrites the paper" in p for p in check_citation.check(bad, ESSAY)))

    def test_supported_rows_can_be_left_out_when_said(self):
        lines = [l for l in GOOD.splitlines() if not l.startswith("| ¶2 s2") and not l.startswith("| ¶3 s3")]
        short = "\n".join(lines)
        self.assertTrue(any("no row for ¶2 s2" in p for p in check_citation.check(short, ESSAY)))
        said = short.replace("#### 🎫", "2 supported claims left out to keep this short.\n\n#### 🎫")
        self.assertEqual(check_citation.check(said, ESSAY), [])


class TestRecordedRuns(unittest.TestCase):
    def test_every_recorded_run_passes_checker(self):
        for r in sorted((ROOT / "tests" / "runs").glob("*.md")):
            mp = r.parent / f"{r.stem}.citation" / "map.json"
            d = json.loads(mp.read_text())
            probs = check_citation.check(r.read_text(), d, asked_to_write=("write" in r.stem),
                                         asked_to_invent=("invent" in r.stem))
            self.assertEqual(probs, [], f"{r.name}: {probs}")


class TestSourceMapExport(unittest.TestCase):
    def test_demo_writes_source_map_matching_json(self):
        for demo in ("essay", "lab", "mla"):
            with tempfile.TemporaryDirectory() as tmp:
                r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "cite.py"), "--demo", demo], cwd=tmp,
                                   capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout.strip().splitlines()[-1].split(" ")[:2], ["Export:", ".citation/source_map.csv"])
                d = json.loads((Path(tmp) / ".citation" / "map.json").read_text(encoding="utf-8"))
                with open(Path(tmp) / ".citation" / "source_map.csv", newline="", encoding="utf-8") as f:
                    rows = list(csv.DictReader(f))
                self.assertEqual(list(rows[0].keys()), cite.SOURCE_MAP_FIELDS)
                self.assertEqual([x["claim_id"] for x in rows], [c["id"] for c in d["claims"]])
                self.assertEqual([x["verdict"] for x in rows], [c["label"] for c in d["claims"]])
                for x in rows:
                    self.assertIn(x["verdict"], cite.VERDICTS)
                    self.assertTrue(x["suggested_fix"])
                    if x["source_passage"]:  # passages are copied verbatim from a provided source
                        self.assertTrue(any(x["source_passage"] in s["text"] for s in d["sources"]))

    def test_source_map_rows_per_verdict(self):
        rows = {r["location"]: r for r in cite.source_map_rows(ESSAY)}
        self.assertEqual(rows["¶3 s2"]["verdict"], "number mismatch")
        self.assertIn("47%", rows["¶3 s2"]["suggested_fix"])
        self.assertIn("37%", rows["¶3 s2"]["source_passage"])
        self.assertEqual((rows["¶4 s4"]["verdict"], rows["¶4 s4"]["source_passage"]), ("can't check", ""))
        self.assertIn("Haddad", rows["¶4 s4"]["suggested_fix"])
        self.assertEqual((rows["¶2 s1"]["cited_source"], rows["¶2 s1"]["source_passage"]), ("no citation", ""))
        self.assertEqual(rows["¶2 s1"]["suggested_fix"], "Find a source for this, or cut it.")
        self.assertIn("did not collect", rows["¶4 s3"]["source_passage"])
        lab = {r["location"]: r for r in cite.source_map_rows(LAB)}
        self.assertEqual(lab["¶1 s4"]["verdict"], "wrong source")
        self.assertEqual(lab["¶1 s4"]["passage_source"], "[3] Ferreira 2019")
        self.assertIn("Cite [3] Ferreira 2019", lab["¶1 s4"]["suggested_fix"])
        self.assertIn("Soften 'always'", lab["¶1 s5"]["suggested_fix"])

    def test_saved_line_passes_checker(self):
        ok = GOOD.rstrip() + ("\n\n📎 Saved: `.citation/source_map.csv`, a spreadsheet of every claim: "
                              "cited source, verdict, the source passage and a suggested fix.\n")
        self.assertEqual(check_citation.check(ok, ESSAY), [])


if __name__ == "__main__":
    unittest.main()
