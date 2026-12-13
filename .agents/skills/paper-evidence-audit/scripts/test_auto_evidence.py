import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from auto_evidence import scan
from evidence_sources import digest


class LocalDiscovery(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.parent = Path(temp.name).resolve()
        self.root = self.parent / "author"
        self.root.mkdir()

    def put(self, path, data):
        p = self.root / path
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf8")
        return p

    def doc(self, **kw):
        return next(iter(scan(self.root, **kw)["manuscripts"].values()))

    def test_cells_and_ledger(self):
        self.put(
            "paper.md",
            "Oak accuracy 67.5%.\n\n|Model|Dev (%)|Test (%)|\n|---|---|---|\n|Oak|67.5|67.5|\n",
        )
        self.put("results/scores.csv", "model,dev,test\nOak,0.675,0.675\n")
        self.put("research/claims.tsv", "claim_id\tclaim\nc1\tOak accuracy 67.5%.\n")
        d = self.doc()
        self.assertEqual(d["claims"]["c1"]["link_indices"], [0])
        a, b, c = d["links"]
        self.assertEqual(a["status"], "ambiguous")
        self.assertEqual([r["links"][0]["pointer"] for r in [b, c]], ["/0/dev", "/0/test"])
        self.assertEqual(c["cell"], 3)

    def test_tex_unit_and_rounding(self):
        self.put(
            "main.tex",
            r"""\caption{Table. Values are percentages. Differences are percentage points.}
Method & Accuracy & Difference \\
Pine & 73.5 & 4.5 \\
""",
        )
        self.put("runs/a/metrics.json", dict(accuracy=0.7345, difference=0.045))
        a, b = self.doc()["links"]
        self.assertEqual((a["unit"], b["unit"]), ("percent", "pp"))
        self.assertEqual(a["links"][0]["scale"], 100)
        self.assertEqual(b["links"][0]["pointer"], "/difference")

    def test_explicit_k_and_companions(self):
        self.put(
            "main.md", "Model | K=3 hits | Error | Rate\n---|---|---|---\nFoo | 2 | 0.34 | 0.67\n"
        )
        self.put(
            "results.json",
            {
                "a": {"budgets": {"3": {"hits": 2}}, "error": 0.344, "rate": 0.67},
                "b": {"budgets": {"3": {"hits": 2}}, "error": 0.3, "rate": 0.67},
            },
        )
        first = self.doc()["links"][0]
        self.assertEqual(first["status"], "candidate")
        self.assertEqual(first["links"][0]["pointer"], "/a/budgets/3/hits")

    def test_scope(self):
        self.put("main.md", "Rate 0.452.")
        self.put("../team/results/scores.tsv", "key\trate\nPine\t0.452\n")
        (self.root / "runs").symlink_to(self.parent / "team")
        self.assertEqual(self.doc()["links"][0]["status"], "unresolved")
        self.assertEqual(
            self.doc(workspace=self.parent)["links"][0]["links"][0]["source"],
            "p2:results/scores.tsv",
        )
        self.put("results/scores.tsv", "key\trate\nPine\t0.452\n")
        self.assertEqual(self.doc(extra=[self.parent / "team"])["links"][0]["status"], "ambiguous")
        with self.assertRaises(ValueError):
            scan(self.root, ["../team/file.md"])
        with self.assertRaises(ValueError):
            scan(self.root, extra=[self.parent])

    def test_ambiguous_paper_and_invalid_ledger(self):
        self.put("main.md", "Value 38.")
        self.put("manuscript.tex", "Value 42.")
        self.put("research/claims.tsv", "broken\n")
        self.assertEqual(scan(self.root)["status"], "select_manuscript")
        self.assertIn("ledger", scan(self.root, ["main.md"])["issues"][0])

    def test_source_hash(self):
        self.put("paper.md", "Hits 42.")
        p = self.put("runs/a/metrics.json", {"hits": 42})
        self.put("runs/b/metrics.json", {"hits": 42})
        self.put(
            "reports/paper_fact_sheet.json",
            dict(
                source_reports={
                    "k": dict(path="runs/a/metrics.json", sha256=digest(p.read_bytes()))
                }
            ),
        )
        row = self.doc()["links"][0]
        self.assertEqual(row["status"], "candidate")
        self.assertTrue(row["links"][0]["paper_index"])
        p.write_text('{"hits":43}')
        report = scan(self.root)
        self.assertNotIn("p1:runs/a/metrics.json", report["sources"])
        self.assertIn("checksum", report["issues"][0])

    def test_failed_or_secondary(self):
        self.put("main.md", "Reported 19.")
        for name, txt in [
            ("runs/a/metrics.json", '{"x":19,"x":21}'),
            ("results/failed.json", dict(status="failed", x=19)),
            ("results/partial.csv", "x,y\n1,19\n2\n"),
            ("reviews/results.json", dict(x=19)),
            ("results/untrusted.json", dict(synthetic=True, x=19)),
            ("results/old.json", dict(status="running", x=19)),
        ]:
            self.put(name, txt)
        self.assertFalse(scan(self.root)["sources"])
        self.assertEqual(len(scan(self.root, allow_synthetic=True)["sources"]), 1)

    def test_skip_failed_rows_preserving_indices(self):
        self.put("paper.md", "Hits 42.")
        self.put("results/a.csv", "status,hits\nfailed,42\nsucceeded,42\n")
        self.put(
            "results/b.json", [{"synthetic": True, "hits": 42}, {"status": "running", "hits": 42}]
        )
        row = self.doc()["links"][0]
        self.assertEqual(row["matches"], 1)
        self.assertEqual(row["links"][0]["pointer"], "/1/hits")

    def test_no_paper_keeps_receipt_sources(self):
        path = self.invoke("""open('metrics.json','w').write('{"hits":42}')""")
        report = json.loads(path.with_name("links.json").read_text())
        self.assertEqual(report["status"], "select_manuscript")
        self.assertEqual(report["run_sources"], ["p1:metrics.json"])

    def test_respectively(self):
        self.put("main.md", "Pine 和 Oak 分别有 14 和 16 个通过。")
        self.put("results.json", {"Pine": {"passed": 14, "other": 16}, "Oak": {"passed": 16}})
        self.assertEqual(self.doc()["links"][-1]["status"], "ambiguous")

    def invoke(self, program, expected=0):
        exe = Path(__file__).with_name("track_run.py")
        p = subprocess.run(
            [
                sys.executable,
                str(exe),
                "--root",
                str(self.root),
                "--",
                sys.executable,
                "-c",
                program,
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(p.returncode, expected, p.stderr)
        return sorted((self.root / ".paper-evidence").glob("*/receipt.json"))[-1]

    def test_cli_receipts(self):
        self.put("main.md", "Accuracy 82%.")
        path = self.invoke("""open('metrics.json','w').write('{"accuracy":0.82}') # do-not-store""")
        self.assertNotIn("do-not-store", path.read_text())
        report = json.loads(path.with_name("links.json").read_text())
        self.assertEqual(report["run_sources"], ["p1:metrics.json"])
        self.assertEqual(report["manuscripts"]["main.md"]["links"][0]["status"], "candidate")
        second = self.invoke("pass")
        self.assertFalse(json.loads(second.read_text())["changed"])
        self.assertFalse(second.with_name("links.json").exists())
        self.put("metrics.json", dict(accuracy=0.33))
        self.assertFalse(scan(self.root)["sources"])
        fail = self.invoke(
            """open('metrics.json','w').write('{"accuracy":0.91}');raise SystemExit(7)""", 7
        )
        self.assertFalse(fail.with_name("links.json").exists())
        self.assertFalse(scan(self.root)["sources"])
        self.invoke("""open('metrics.json','w').write('{"accuracy":0.94}')""")
        self.assertEqual(len(scan(self.root)["sources"]), 1)

    def test_pending_writer(self):
        self.put("main.md", "Accuracy 90%.")
        (self.root / ".paper-evidence" / "pending").mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            scan(self.root)


if __name__ == "__main__":
    unittest.main()
