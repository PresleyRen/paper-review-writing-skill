import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from auto_evidence import scan
from relations import frames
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
        first, second = self.doc()["links"]
        self.assertEqual((first["subject"], second["subject"]), ("Pine", "Oak"))
        self.assertEqual(second["status"], "candidate")
        self.assertEqual(second["links"][0]["pointer"], "/Oak/passed")
        self.put("main.md", "Pine、Oak 和 Birch 分别有 14 和 16 个通过。")
        self.assertEqual(self.doc()["links"][-1]["status"], "ambiguous")

    def test_scope_and_fraction(self):
        self.put(
            "main.md",
            "| Model | Micro F1 | Macro F1 |\n|--|--|--|\n| Pine | 80% | 80% |\n\nAccuracy was 50% (n=120).",
        )
        self.put(
            "metrics.json",
            dict(
                micro_f1=0.8, macro_f1=0.8, a=dict(n=120, accuracy=0.5), b=dict(n=40, accuracy=0.5)
            ),
        )
        rows = self.doc()["links"]
        self.assertEqual(
            [r["links"][0]["pointer"] for r in rows[:3]], ["/micro_f1", "/macro_f1", "/a/accuracy"]
        )
        self.assertEqual(rows[2]["excluded"]["denominator"], 1)

    def test_rational_cell(self):
        self.put("paper.md", "|Method|Recall|\n|---|---|\n|Oak|1/40 (2.5%)|")
        self.put(
            "metrics.json",
            {
                "a": {"recall": {"denominator": 40, "successes": 1, "estimate": 0.025}},
                "b": {"recall": {"denominator": 80, "successes": 1, "estimate": 0.0125}},
            },
        )
        rows = self.doc()["links"]
        self.assertEqual(
            [x["links"][0]["pointer"] for x in rows],
            ["/a/recall/successes", "/a/recall/denominator", "/a/recall/estimate"],
        )

    def test_different_versions_and_true_copies(self):
        self.put("paper.md", "Accuracy was 80%.")
        obj = dict(run_id="seed-8", version="v2", accuracy=0.8)
        self.put("runs/r2/metrics.json", obj)
        self.put("runs/r2/metrics-copy.json", obj)
        row = self.doc()["links"][0]
        self.assertEqual((row["status"], row["duplicates"]), ("candidate", 1))
        self.assertEqual(len(row["links"][0]["equivalent"]), 1)
        self.put("runs/r3/metrics.json", dict(obj, version="v3"))
        self.assertEqual(self.doc()["links"][0]["status"], "ambiguous")
        self.put("paper.md", "Accuracy was 80% in version v3.")
        self.assertEqual(self.doc()["links"][0]["links"][0]["source"], "p1:runs/r3/metrics.json")
        self.put("paper.md", "Accuracy was 80% in version v4.")
        self.assertEqual(self.doc()["links"][0]["status"], "unresolved")

    def test_unidentified_equal_files_and_identified_rows(self):
        self.put("main.md", "Rate 41%.")
        self.put("results/a.json", {"rate": 0.41})
        self.put("results/b.json", {"rate": 0.41})
        self.assertEqual(self.doc()["links"][0]["status"], "ambiguous")
        self.put("main.md", "Rate 42%.")
        a = dict(measurement_id="m1", rate=0.42)
        self.put("metrics.json", [a, a])
        row = self.doc()["links"][0]
        self.assertEqual((row["duplicates"], row["groups"]), (1, 1))
        self.put("metrics.json", [a, dict(a, measurement_id="m2")])
        self.assertEqual(self.doc()["links"][0]["status"], "ambiguous")

    def test_related_thresholds_not_collapsed(self):
        self.put("paper.md", "Common subset accuracy 40%.")
        self.put(
            "results.json",
            {"rows": [dict(model="Pine", threshold=v, common=0.4) for v in (0.2, 0.4, 0.6)]},
        )
        row = self.doc()["links"][0]
        self.assertEqual((row["status"], row["groups"]), ("ambiguous", 3))
        self.assertEqual(len(row["threshold_families"][0]["locations"]), 3)

    def test_corrected_paper(self):
        self.put(
            "paper.md",
            "正式使用修正后的 [本次结果](runs/a/metrics.json)。保留 [旧运行](runs/b/metrics.json)。\n\nAccuracy was 65%.",
        )
        for run in ("a", "b"):
            self.put(f"runs/{run}/metrics.json", dict(accuracy=0.65))
        item = self.doc()["links"][0]["links"][0]
        self.assertEqual(item["source"], "p1:runs/a/metrics.json")
        self.assertTrue(item["explicit_selection"])

    def test_simple_inclusion_and_ledger(self):
        self.put("manuscript/main.tex", "System & Recall & Precision \\\\\n\\readrows scores.tex\n")
        self.put("manuscript/scores.tex", "One & 0.23 & 0.23 \\\\")
        self.put(
            "review/v1/evidence-ledger.md",
            "[draft](../../manuscript/main.tex)\n[record](results/summary.json)\n[external](../../../other/results/summary.json)",
        )
        self.put("review/v1/results/summary.json", dict(recall=0.23, precision=0.23))
        self.put("../other/results/summary.json", dict(recall=0.23))
        report = scan(self.root, ["manuscript/main.tex"])
        self.assertEqual(len(report["sources"]), 1)
        doc = report["manuscripts"]["manuscript/scores.tex"]
        self.assertEqual(
            [r["links"][0]["pointer"] for r in doc["links"]], ["/recall", "/precision"]
        )

    def test_ordered_frames(self):
        entities = {"Pine": ["Pine"], "Oak": ["Oak"]}
        text = "Pine and Oak were compared. They passed 14 and 16 tests, respectively."
        numbers = list(frames(text, entities))[-1][1]["numbers"]
        self.assertEqual([x[1] for x in numbers], ["Pine", "Oak"])
        numbers = list(frames(text.replace(". ", ".\n\n"), entities))[-1][1]["numbers"]
        self.assertEqual([x[1] for x in numbers], [None, None])

    def test_dotted_version(self):
        self.put("paper.md", "Accuracy was 80% in version v3.2.")
        for v in ("v3", "v3.2"):
            self.put(f"runs/{v}/metrics.json", dict(accuracy=0.8, version=v))
        row = self.doc()["links"][0]
        self.assertEqual(row["links"][0]["source"], "p1:runs/v3.2/metrics.json")
        self.assertEqual(row["excluded"]["version"], 1)

    def test_bound_previous(self):
        self.put(
            "paper.md", "We compared Pine and Oak. The latter scored 82%.\n\nThe former scored 82%."
        )
        self.put("metrics.json", dict(Pine=0.82, Oak=0.82))
        first, second = self.doc()["links"]
        self.assertEqual(first["links"][0]["pointer"], "/Oak")
        self.assertEqual(second["status"], "ambiguous")

    def test_cache_revalidation(self):
        self.put("main.md", "Recall 32%.")
        one = self.put("results/one.json", dict(recall=0.32))
        other = self.put("results/two.json", dict(recall=0.22))
        cache = self.parent / "local"

        def use():
            return scan(self.root, cache_dir=cache)

        self.assertEqual(use()["cache"]["parsed"], 2)
        hot = use()
        self.assertEqual(hot.pop("cache")["reused"], 2)
        self.assertEqual(hot, scan(self.root))
        stamp = one.stat()
        one.write_text(json.dumps(dict(recall=0.42)))
        import os

        os.utime(one, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        changed = use()
        self.assertEqual(changed["cache"]["reused"], 1)
        self.assertEqual(changed["manuscripts"]["main.md"]["links"][0]["status"], "unresolved")
        next(cache.glob("*.fields")).write_bytes(b"broken")
        self.assertEqual(use()["cache"]["invalid"], 1)
        other.unlink()
        self.assertEqual(len(use()["sources"]), 1)
        with self.assertRaises(ValueError):
            scan(self.root, cache_dir=self.root / ".index")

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
