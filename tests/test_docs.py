"""Checks that the published documents say what the code does."""
import re
import unittest
from pathlib import Path

import quantumcheck
from quantumcheck.costs import GIB, MIB, table
from quantumcheck.engine import LEVELS, review
from quantumcheck.examples import cases

ROOT = Path(__file__).resolve().parent.parent
DOCUMENTS = sorted(p for p in ROOT.rglob("*.md") if ".git/" not in p.as_posix())


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def results():
    out = {}
    for name, b in cases().items():
        out[name] = [review(level, b["scope"], b["plan"], b["objects"], b["logs"], b["receipts"])
                     for level in LEVELS]
    return out


class Documents(unittest.TestCase):
    def test_method_case_table(self):
        rows = re.findall(r"^\| ([CM]\d\d) \| .*? \| ([SH]) ([SH]) ([SH]) \|$",
                          read("docs/METHOD.md"), re.M)
        listed = {row[0]: "".join(row[1:]) for row in rows}
        actual = {name: "".join(r["decision"][0] for r in found)
                  for name, found in results().items()}
        self.assertEqual(listed, actual)

    def test_readme_results_table(self):
        rows = re.findall(r"^\| ([CM]\d\d) \| [^|]+ \| (\d+)/(\d+) \| (\d+)/(\d+) \|"
                          r"\s*([\d/]*)\s*\| (\w+) \| (\w+) \| (\w+) \|$",
                          read("README.md"), re.M)
        self.assertEqual(len(rows), 11)
        found = results()
        for name, hybrid, recorded, linked, due, parts, one, two, three in rows:
            a, b, c = found[name]
            with self.subTest(case=name):
                self.assertEqual((int(hybrid), int(recorded)), (b["hybrid"], b["observed"]))
                self.assertEqual((int(linked), int(due)), (b["linked"], b["planned"]))
                self.assertEqual([one, two, three], [a["decision"], b["decision"], c["decision"]])
                matched = sum(j["parts_matched"] for j in b["jobs"])
                held = sum(j["parts_in_object"] for j in b["jobs"])
                self.assertEqual(parts, f"{matched}/{held}" if held else "")
        self.assertIn(f"all {len(found)} cases", read("README.md"))
        self.assertIn(f"The {len(found)} cases", read("README.md"))

    def test_readme_story_matches_the_cases(self):
        found = results()
        self.assertEqual((found["C01"][0]["hybrid"], found["C01"][0]["observed"]), (8, 10))
        self.assertEqual((found["C03"][0]["decision"], found["C03"][1]["decision"]),
                         ("SUPPORTED", "HOLD"))
        m02 = found["M02"][1]
        self.assertEqual((m02["observed"], m02["hybrid"], m02["jobs"][0]["parts_in_object"]),
                         (33, 33, 32))
        self.assertEqual(found["M16"][1]["notes"], ["classical read observed"])

    def test_cost_table(self):
        names = {100 * MIB: "100 MiB", GIB: "1 GiB", 10 * GIB: "10 GiB", 100 * GIB: "100 GiB",
                 1024 * GIB: "1 TiB"}
        text = read("docs/COSTS.md")
        for size, e in table():
            row = (f"| {names[size]} | {e['parts']:,} | {e['requests_per_run']:,} | "
                   f"{e['events_per_month']:,} | ${e['usd_per_month']:.5f} |")
            self.assertIn(row, text)
        self.assertIn("$1.92", text)
        self.assertIn("$19.23", text)

    def test_one_version_everywhere(self):
        version = quantumcheck.__version__
        self.assertIn(f'version = "{version}"', read("pyproject.toml"))
        self.assertIn(f"version: {version}", read("CITATION.cff"))
        self.assertIn(f"## {version}", read("CHANGELOG.md"))
        self.assertIn(f"Version {version}.", read("README.md"))

    def test_local_links_resolve(self):
        checked = 0
        for path in DOCUMENTS:
            text = path.read_text(encoding="utf-8")
            for target in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", text):
                if target.startswith(("http://", "https://", "mailto:")):
                    continue
                checked += 1
                with self.subTest(document=path.name, link=target):
                    self.assertTrue((path.parent / target).exists())
        self.assertGreater(checked, 20)

    def test_status_is_stated_honestly(self):
        readme = read("README.md")
        record = read("docs/VALIDATION_RECORD.md")
        guide = read("docs/AWS_VALIDATION.md")
        for text in (readme, guide):
            self.assertIn("VALIDATION_RECORD.md", text)
            self.assertIn("python3 -m examples.pilot_replay", text)
        self.assertIn("Developed with AI assistance", readme)
        self.assertIn("fictional data", readme)
        self.assertIn("private wrapper", guide)
        self.assertIn("QuantumCheck 0.4.1", record)
        self.assertIn("6/6 log files and 4/4 digest files", record)
        self.assertIn("Controlled changes to copies", record)
        for level, status in ((1, "SUPPORTED"), (2, "HOLD"), (3, "Untested")):
            self.assertIn(f"| Level {level} · {LEVELS[level]} | {status} |", record)
        for path in ("README.md", "docs/VALIDATION_RECORD.md", "docs/METHOD.md",
                     "samples/QuantumCheck_Sample.html"):
            self.assertNotRegex(read(path), r"(?i)no (live AWS validation|run against a live AWS|"
                                r"validation against a live AWS)|none of these has been confirmed")
        for name in ("scheduled_uploads", "executive_report_supported", "executive_report_hold"):
            for suffix in ("md", "html"):
                self.assertIn("SAMPLE. Generated from fictional data",
                              read(f"samples/{name}.{suffix}"))

    def test_pilot_comparison_matches_replay(self):
        from examples.pilot_replay import scenarios
        from quantumcheck.cli import run

        guide = read("docs/RESEARCH.md")
        readme = read("README.md")
        demo = read("samples/QuantumCheck_Sample.html")
        pilot = read("samples/AWS_Pilot.html")
        self.assertIn("pilot.html", demo)
        self.assertIn("VALIDATION_RECORD.md", pilot)
        labels = {"Baseline": "Original pattern", "Missing event": "Remove one part event",
                  "Classical part": "Change one part to classical"}
        for name, replay in scenarios().items():
            one, two = run(replay, 1), run(replay, 2)
            hybrid = "{hybrid}/{observed}".format(**one)
            parts = "{parts_matched}/{parts_in_object}".format(**two["jobs"][1])
            jobs = "{linked}/{planned}".format(**two)
            with self.subTest(name=name):
                row = [labels[name], hybrid, parts, jobs, one["decision"], two["decision"]]
                self.assertIn("| " + " | ".join(row) + " |", guide)
                if name != "Classical part":
                    self.assertIn(f"| {hybrid} | 100% | {parts} |", readme)
                    for page in (demo, pilot):
                        for count in (hybrid, parts):
                            self.assertIn(count.replace("/", " of "), page)

    def test_sample_pdfs_are_present(self):
        # The PDFs are printed from the HTML samples, so only their presence is checked here.
        for name in ("scheduled_uploads.pdf", "executive_report_supported.pdf",
                     "executive_report_hold.pdf", "QuantumCheck_Sample.pdf", "AWS_Pilot.pdf"):
            self.assertEqual((ROOT / "samples" / name).read_bytes()[:5], b"%PDF-")

    def test_every_level_and_reason_is_documented(self):
        method = read("docs/METHOD.md")
        for name in LEVELS.values():
            self.assertIn(name, method)
            self.assertIn(name, read("README.md"))
        self.assertIn("level 3 requires client receipts", method)


if __name__ == "__main__":
    unittest.main()
