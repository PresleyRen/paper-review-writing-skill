import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from auto_evidence import scan
from manuscript_checks import cross_section, front_matter, paired_scores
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

    def test_distinguish_counts_and_populations(self):
        lines = ["# Abstract", "With 45% coverage, 82 patients", "# Design",
                 "81 patients from 9 families", "# Conclusion", "81 patients"]
        q, = cross_section(lines)
        self.assertEqual((q["line"], q["other_line"], q["status"]), (2, 4, "check_scope"))
        lines[1] = "81 patients and 12 report families"
        self.assertEqual(cross_section(lines), [])
        lines[5] = "80 patients"
        self.assertEqual(cross_section(lines)[0]["line"], 6)

    def test_anchor_needed_for_ratio_comparison(self):
        lines = [r"\begin{abstract}", "3/7 and 3/9", r"\end{abstract}", r"\section{Tests}",
                 "3/9 and 3/7 % 5/8"]
        self.assertEqual(cross_section(lines), [])
        lines[4] = "3/8 and 3/9"
        q, = cross_section(lines)
        self.assertEqual((q["value"], q["other_value"]), (("3", "7"), ("3", "8")))
        lines[4] = "3/8"
        self.assertEqual(cross_section(lines), [])

    def test_venue_checks_are_offline(self):
        lines = [r"\begin{abstract}", "term " * 150, r"\end{abstract}", r"\keywords{A \and B \and C \and D}"]
        self.assertEqual(front_matter(lines, "Other"), {})
        for venue in ("Computing", "Applied Intelligence"):
            profile = front_matter(lines, venue)
            self.assertFalse(profile["policy_verified"])
            for key in ("abstract_words", "keywords"):
                self.assertEqual(profile[key]["status"], "within_range")
                self.assertEqual(front_matter([], venue)[key]["status"], "unparsed")
                short = front_matter([r"\begin{abstract}Hi\end{abstract}", r"\keywords{A}"], venue)
                self.assertEqual(short[key]["status"], "check_range")

    def test_paired_membership_and_integrity(self):
        panels = {}
        def put(name, rows):
            path = self.put(name, dict(per_task=rows))
            panels["p1:" + name] = dict(sha256=digest(path.read_bytes()))
        a = dict(task_id="x", success=1, RecoverySuccess=0)
        b = dict(task_id="y", success=0, RecoverySuccess=1)
        put("a_scores.json", [a, b])
        put("b_scores.json", [dict(b, success=1, RecoverySuccess=0), dict(a, success=0, RecoverySuccess=1)])
        p = paired_scores(self.root, panels)
        self.assertEqual((p["both"], p["first_only"], p["second_only"]), (0, 1, 1))
        self.assertFalse(p["second_recovery"]["same_members_as_gain"])
        for rows, reason in (([a], "unmatched_tasks"), ([a, a], "ambiguous_rows"),
                             ([a, dict(b, TaskSuccess=1)], "ambiguous_rows"),
                             ([a, dict(b, status="failed")], "incomplete_panel")):
            put("b_scores.json", rows)
            self.assertEqual(paired_scores(self.root, panels)["status"], reason)
        self.put("b_scores.json", {})
        with self.assertRaises(ValueError):
            paired_scores(self.root, panels)

    def test_split_exports_with_qualified_columns(self):
        self.put("main.md", "|Model|Size|Cost|最小距离 D|选定 D|\n|---|---|---|---|---|\n|Elm|32|71|0.327|0.327|\n")
        self.put("elm_test.json", dict(size=32, cost=71, minimum_distance=0.327, D=0.327))
        self.assertEqual(self.doc()["links"][-1]["status"], "unresolved")
        self.put("elm_dev.json", dict(cost=44))
        items = self.doc()["links"][-2:]
        self.assertEqual([x["links"][0]["pointer"] for x in items], ["/minimum_distance", "/D"])
        self.assertTrue(all(x["status"] == "candidate" for x in items))
        self.put("elm_dev.json", dict(size=32, cost=71, minimum_distance=0.327, D=0.327))
        self.assertEqual(self.doc()["links"][-1]["status"], "ambiguous")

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

    def test_split_and_missing_sibling(self):
        result = self.assess(
            "校准集使用21 POS + 21 NEG，开发集使用21 POS + 21 NEG。",
            dict(calibration_pos_n=21, development_neg_n=21, development_pos_n=21),
        )
        values = result["documents"]["main.md"]["values"]
        self.assertEqual(
            [r["links"][0]["pointer"] if r["links"] else None for r in values],
            ["/calibration_pos_n", None, "/development_pos_n", "/development_neg_n"],
        )

    def test_partition_across_project_and_csv(self):
        self.put("main.md", "The calibration score was 0.734.")
        self.put("metrics.json", dict(split="development", score=0.734))
        other = self.parent / "other"
        other.mkdir()
        (other / "metrics.csv").write_text(
            "method,split,aggregation,score\nFir,calibration,macro,0.734\n"
        )
        r, = self.doc(extra=[other])["links"]
        link, = r["links"]
        self.assertEqual(link["source"], "p2:metrics.csv")
        self.assertEqual(link["experiment"]["axes"]["aggregation"], "macro")
        self.assertEqual(link["experiment"]["axes"]["method"], "Fir")

    def test_recover_without_import(self):
        trap = self.root / "trap"
        self.put("measure.py", f"open({str(trap)!r},'w')\n"
                 "r=dict(ok=a, missed=b, score=a/(a+b) if a+b else 0)\n")
        self.put("main.md", "The score was 0.75.")
        self.put("metrics.json", dict(ok=3, missed=1, score=.75))
        def check():
            return scan(self.root)["arithmetic"]["p1:metrics.json"]["/score"]
        row = check()
        self.assertFalse(trap.exists())
        self.assertEqual(row["scripts"][0]["line"], 2)
        self.assertEqual(row["status"], "agrees")
        self.put("metrics.json", dict(ok=3, missed=1, score=.5))
        self.assertEqual(check()["status"], "disagrees")
        self.put("metrics.json", dict(ok=0, missed=0, score=0))
        self.assertEqual(check()["status"], "unavailable")
        self.put("metrics.json", dict(ok=3, missed=1, score=.75))
        self.put("alternate.py", "r={'ok':x,'missed':y,'score':x/y}")
        self.assertEqual(check()["op"], "ambiguous_script")
        self.assertEqual(check()["status"], "unavailable")

    def test_scope_script_to_neighbor_and_declaration(self):
        self.put("main.md", "The score was 0.75.")
        self.put("one/stats.py", "r=dict(ok=x, all=y, score=x/y)")
        data = dict(ok=3, all=4, score=.75)
        self.put("one/metrics.json", dict(data, aggregations=[
            dict(target="/score", inputs=["/ok", "/all"], op="difference")]))
        self.put("two/metrics.json", data)
        checks = scan(self.root)["arithmetic"]
        self.assertNotIn("p1:two/metrics.json", checks)
        self.assertEqual(checks["p1:one/metrics.json"]["/score"]["basis"], "declared")
        self.assertEqual(checks["p1:one/metrics.json"]["/score"]["status"], "disagrees")

    def test_script_challenges_assumed_ratio(self):
        self.put("main.md", "The rate was 0.625.")
        self.put("metrics.json", dict(successes=5, total=8, rate=.625))
        self.put("stats.py", "r=dict(successes=x, total=y, rate=(x+1)/(y+2))")
        check = scan(self.root)["arithmetic"]["p1:metrics.json"]["/rate"]
        self.assertEqual(check["status"], "unavailable")
        self.assertEqual(check["basis"], "conflicting_hypotheses")

    def test_same_units_and_different_time_scales(self):
        self.put("main.md", "The duration was 27 ms.")
        self.put("metrics.json", dict(duration_seconds=27, duration_ms=27))
        r, = self.doc()["links"]
        self.assertEqual([v["pointer"] for v in r["links"]], ["/duration_ms"])

    def test_chain_cites_control_and_boundary(self):
        d = self.assess(
            "# Abstract\nCedar improves recall across all populations.\n"
            "# Methods\nCedar uses Birch as its baseline.\n"
            "# Discussion\nCedar was evaluated only at one site.\n", {}
        )["documents"]["main.md"]["argument_audit"]
        chain = d["chains"][0]
        self.assertEqual(chain["links"]["control"][0]["line"], 4)
        self.assertEqual(chain["links"]["boundary"][0]["line"], 6)
        self.assertIn("measurement", [r["role"] for r in chain["questions"]])

    def test_seal_and_score(self):
        from blind_review import compare, seal
        path = self.root / "receipt"
        draft, prediction = "We selected cases.", "Selection bias"
        pin = seal(draft, prediction, 1, path)
        with self.assertRaises(FileExistsError):
            seal(draft, prediction, 1, path)
        sheet = [dict(rank=1, match="partial", revision="changed", reason="Different risk",
                      report="Clarify sampling.", before=draft, after="Cases were consecutive.")]
        def score(text):
            return compare(path.read_text(), pin, draft, text, "Clarify sampling.",
                           "Cases were consecutive.", json.dumps(sheet))
        self.assertEqual(score(prediction)["matches"], {"partial": 1})
        with self.assertRaises(ValueError):
            score("Changed prediction")
        sheet[0]["match"] = "direct"
        sheet[0]["report"] = "Unknown quote"
        with self.assertRaises(ValueError):
            score(prediction)

    def test_table_scope_and_named_mean(self):
        self.put("main.md", "# Results (Macro-F1乘100)\n\n"
                 "| Method | Mean | Time (ms) |\n|---|---|---|\n| Oak | 71.00 | 12 |\n"
                 "\n# Cost\n| Method | Mean |\n|---|---|\n| Oak | 12 |\n")
        self.put("train.py", "out=dict(folds=r,macro_f1=float(np.mean([x['f'] for x in r])))")
        self.put("metrics.json", dict(Oak=dict(folds=[dict(f=.7),dict(f=.72)],macro_f1=.71,accuracy=.71),time_ms=12))
        r,t,u=self.doc()["links"]
        self.assertEqual((r["unit"],r["links"][0]["pointer"]),("scaled100","/Oak/macro_f1"))
        self.assertEqual([t["unit"],u["unit"]],["number","number"])
        self.assertEqual(r["resolution"],"named_aggregate")

    def test_scale_skips_disjoint_metric(self):
        self.put("main.md","# Results (Recall ×100)\n|Policy|Mean|Precision|Bytes|\n|---|---|---|---|\n|Pine|91|0.8|61|")
        self.put("metrics.json",dict(recall=.91,precision=.8,bytes=61))
        self.assertEqual([r["unit"] for r in self.doc()["links"]],["scaled100","number","number"])

    def test_complete_panel_with_failed_or_filtered_rows(self):
        self.put("main.md","The cost was 0.4.")
        self.put("run.py","a=dict(rows=points, cost=np.mean([t['v'] for t in points]))")
        self.put("metrics.json",dict(rows=[dict(v=.4),dict(v=.5,status="failed")],cost=.4))
        def checks():
            return scan(self.root)["arithmetic"].get("p1:metrics.json",{})
        self.assertEqual(checks()["/cost"]["status"],"unavailable")
        self.put("metrics.json",dict(rows=[dict(v=.4),dict(v=.5)],cost=.4))
        self.assertEqual(checks()["/cost"]["status"],"disagrees")
        self.put("run.py","a=dict(rows=points, cost=np.mean([t['v'] for t in points if t['ok']]))")
        self.assertNotIn("/cost",checks())

    def test_mean_count_and_exploratory(self):
        self.put("main.md","| Policy | Correct/20 |\n|---|---|\n| Fir | 17 |")
        self.put("metrics.json",dict(Fir=dict(correct=17,n=20,accuracy=.85,exploratory_correct=17)))
        self.put("agg.py","x=dict(n=len(r),correct=sum(a['y'] for a in r),accuracy=np.mean([a['y'] for a in r]))")
        r,=self.doc()["links"]
        self.assertEqual(r["resolution"],"count_and_accuracy")
        self.assertEqual(r["links"][0]["pointer"],"/Fir/correct")
        self.put("main.md","| Policy | Correct/21 |\n|---|---|\n| Fir | 17 |")
        r,=self.doc()["links"]
        self.assertNotEqual(r["status"],"candidate")

    def test_boolean_sum_is_not_an_indexed_value(self):
        self.put("main.md","There were 2 successes.")
        self.put("count.py","q=dict(groups=g, passed=sum(i['ok'] for i in g))")
        self.put("metrics.json",dict(groups=[dict(ok=True),dict(ok=True),dict(ok=False)],passed=2))
        doc=scan(self.root)
        self.assertEqual(doc["arithmetic"]["p1:metrics.json"]["/passed"]["status"],"agrees")
        self.assertEqual(doc["fields"],1)

    def test_selection_requires_alias_and_complete_equality(self):
        self.put("main.md","| Task | Oak recall |\n|---|---|\n| W | 72% |")
        values={"Oak-selected-cal":dict(recall=.72,n=25),"Oak-k4":dict(recall=.72,n=25)}
        self.put("metrics.json",dict(methods=values))
        def choices():
            return scan(self.root)["sources"]["p1:metrics.json"].get("selection",{})
        self.assertFalse(choices())
        self.put("measure.py","scores['Oak-selected-cal']=scores[f'Oak-k{best}']")
        self.assertEqual(choices()["/methods/Oak-selected-cal"]["pointer"],"/methods/Oak-k4")
        values["Oak-k4"]["n"]=15
        self.put("metrics.json",dict(methods=values))
        self.assertFalse(choices())

    def test_masked_predictions_and_pin(self):
        from blind_review import masked,seal
        arms=[]
        for i in range(2):
            path=self.root / str(i)
            prediction=f"A1 Issue {i} for validation"
            pin=seal("One draft",prediction,1,path)
            arms.append((path.read_text(),pin,prediction))
        packet,key=masked("One draft",arms)
        self.assertEqual(len(packet),2)
        for i,v in packet.items():
            self.assertEqual(v,f"Issue {key[i]['arm']} for validation")
        with self.assertRaises(ValueError):
            masked("Other draft",arms)

    def test_grouped_replay_and_group_ambiguity(self):
        from replay_groups import replay
        self.put("raw.csv","group,x\nfir,2\nash,1\nfir,4\n")
        self.put("summary.json",dict(fir=dict(avg=3),ash=dict(avg=1)))
        self.put("study.py","z=df.groupby('group').agg(avg=('x','mean'))")
        result=replay(self.root,"raw.csv","summary.json","study.py")
        self.assertEqual([r["status"] for r in result["checks"]],["agrees","agrees"])
        self.put("study.py","z=df.dropna().groupby('group').agg(avg=('x','mean'))")
        with self.assertRaises(ValueError):
            replay(self.root,"raw.csv","summary.json","study.py")
        self.put("summary.json",dict(fir=dict(x=6),ash=dict(x=2)))
        self.put("raw.jsonl",'\n'.join(json.dumps(dict(group=k,x=v)) for k,v in
                                       [("fir",2),("ash",1),("fir",4)]))
        result=replay(self.root,"raw.jsonl","summary.json",op="sum")
        self.assertEqual([r["status"] for r in result["checks"]],["agrees","disagrees"])
        self.put("raw.csv","group,copy,x\nfir,fir,6\nash,ash,2\n")
        with self.assertRaises(ValueError):
            replay(self.root,"raw.csv","summary.json",op="sum")
        self.put("raw.csv","group,x\nfir,6\nash,\n")
        with self.assertRaises(ValueError):
            replay(self.root,"raw.csv","summary.json",op="sum")

    def assess(self, text, obj, venue=None):
        from review_paper import assess

        self.put("main.md", text)
        self.put("metrics.json", obj)
        return assess(self.root, scan(self.root), venue)

    pair_table = "| Model | Accuracy |\n|---|---|\n| Pine | 90% |\n| Oak | 80% |\n\n"
    measured = {"Pine": {"accuracy": 0.9}, "Oak": {"accuracy": 0.8}}

    def test_metadata_is_not_a_measurement(self):
        p = "## Results\n[Source](https://example.org/45) Trial 4 ended at 14:59 and yielded 69 matches."
        d = self.assess(p, dict(x=45, b=4, m=14, y=59, matches=69))["documents"][
            "main.md"
        ]
        self.assertEqual([x["raw"] for x in d["values"]], ["69"])
        self.assertEqual(d["values"][0]["column"], p.splitlines()[1].index("69") + 1)

    def test_weak_or_indexed_leads_need_confirmation(self):
        d = self.assess(
            "## Results\nA total of 81 labels. Trial 3 produced 74 hits.",
            dict(other=81, hits=[74, 75, 76, 77]),
        )["documents"]["main.md"]
        for item in d["statements"]:
            self.assertFalse(item["trace"]["measurements"])
            self.assertTrue(item["trace"]["weak_leads"])

    def test_percentage_point_suffix_before_cjk(self):
        self.put("main.md", "目标+7pp尚未实现。")
        self.put("metrics.json", dict(batch_count=7))
        row, = self.doc()["links"]
        self.assertEqual((row["unit"], row["status"]), ("pp", "unresolved"))
        self.put("metrics.json", dict(batch_count=7, gain=0.07))
        row, = self.doc()["links"]
        self.assertEqual(row["links"][0]["pointer"], "/gain")
        self.put("main.md", "Observed 7ppm.")
        self.assertEqual(self.doc()["links"][0]["unit"], "number")

    def test_equal_fraction_requires_two_fields(self):
        for sep in ("/", "／"):
            self.put("main.md", f"## Results\nThe rate was 11{sep}11.")
            self.put("metrics.json", dict(hits=11, total=11))
            a, b = self.doc()["links"]
            self.assertEqual(
                [x["links"][0]["pointer"] for x in (a, b)], ["/hits", "/total"]
            )
            self.put("metrics.json", dict(hits=11))
            self.assertFalse(any(x["links"] for x in self.doc()["links"]))
            self.put("metrics.json", dict(passed_cases=11, cases=11, other=11))
            self.assertEqual(self.doc()["links"][1]["links"][0]["pointer"], "/cases")
            self.put("metrics.json", dict(hits=11, total=11, n=11))
            self.assertFalse(any(x["links"] for x in self.doc()["links"]))

    def test_sibling_coincidence_is_not_a_claim_binding(self):
        d = self.assess("## Results\nWe sampled 47 examples across 26 locations.",
                        dict(unrelated=dict(calls=47, latency=26)))["documents"]["main.md"]
        trace = d["statements"][0]["trace"]
        self.assertEqual(trace["measurements"], [])
        self.assertEqual(len(trace["weak_leads"]), 2)

    def test_unqualified_binary_is_not_a_source(self):
        d = self.assess(
            "## Results\nWe chose 0 as the lower bound.", dict(unrelated=0)
        )["documents"]["main.md"]
        self.assertEqual(d["values"][0]["status"], "unresolved")
        self.assertFalse(d["statements"][0]["trace"]["measurements"])

    def test_explicit_table_note_and_scale(self):
        self.put(
            "main.md",
            "各列均为平均百分比。\n\n|策略|覆盖率|次数|\n|---|---|---|\n|Ash|18.7|22|\n\n|方法|值|\n|---|---|\n|Oak|18.7|\n",
        )
        self.put("metrics.json", dict(coverage=0.187, count=22))
        a, b, c = self.doc()["links"]
        self.assertEqual(
            (a["links"][0]["scale"], b["unit"], c["unit"]), (100, "number", "number")
        )

    def test_complete_ordered_panel(self):
        self.put("metrics.json", dict(Oak=dict(x3=13, x7=13, x9=11)))
        paper = "|Method|x=3→7→9|\n|---|---|\n|Oak|13→13→11|\n"
        self.put("main.md", paper)
        a, b, c = self.doc()["links"]
        self.assertEqual(
            [r["links"][0]["pointer"] for r in (a, b, c)],
            ["/Oak/x3", "/Oak/x7", "/Oak/x9"],
        )
        self.assertEqual(len(a["alternatives"]), 2)
        for noisy in [
            paper.replace("→9", "→7"),
            paper.replace("→11", "→82"),
            paper.replace("→11", ""),
        ]:
            self.put("main.md", noisy)
            self.assertEqual(self.doc()["links"][0]["status"], "ambiguous")

    def test_method_prefix_needs_corroboration(self):
        self.put("metrics.json", dict(J_cost=27, K_cost=27, J_time=4.22, J_loss=2.14))
        paper = "|Method|Cost|Time|Loss|\n|---|---|---|---|\n|J trial|27|4.22|2.14|\n"
        self.put("main.md", paper)
        r = self.doc()["links"][0]
        self.assertEqual(
            (r["links"][0]["pointer"], r["resolution"]),
            ("/J_cost", "corroborated_row_key"),
        )
        self.put("main.md", paper.replace("2.14", "8.35"))
        self.assertEqual(self.doc()["links"][0]["status"], "ambiguous")

    def test_cross_section_strength_and_negation(self):
        pairs = [
            (
                "Mortality was equivalent.",
                "Mortality was not significant.",
                "Equivalence",
            ),
            (
                "Biomass increased nutrient uptake.",
                "Biomass reduced nutrient uptake.",
                "Direction",
            ),
            (
                "Exposure caused higher mortality.",
                "Exposure correlated with mortality.",
                "Association",
            ),
            ("We tested soil retention.", "We plan to test soil retention.", "Planned"),
            (
                "Elapsed time was not reported.",
                "Elapsed time was not extracted.",
                "Missing",
            ),
            (
                "模型在所有条件下提升了召回率。",
                "模型仅在部分条件下提升了召回率。",
                "Scope",
            ),
        ]
        for a, b, kind in pairs:
            p = f"# Abstract\n{a}\n\n## Results\n{b}"
            d = self.assess(p, {})["documents"]["main.md"]
            (x,) = d["semantic_checks"]
            self.assertEqual((x["kind"], x["line"], x["other_line"]), (kind, 2, 5))
        for sentence in [
            "Exposure did not cause higher mortality.",
            "Exposure may cause higher mortality.",
            "Latency was equivalent.",
        ]:
            p = f"# Abstract\n{sentence}\n## Results\nExposure correlated with mortality."
            self.assertFalse(
                self.assess(p, {})["documents"]["main.md"]["semantic_checks"]
            )

    def test_traces_block_plans_and_external_results(self):
        p = "# Abstract\nPrior work reported 38 trials. We plan to measure 38 trials. We recorded 38 trials. [TBD_RANGE]\n## References (selected)\nWe recorded 38 trials."
        report = self.assess(p, dict(trials=38))
        d = report["documents"]["main.md"]
        self.assertEqual(d["status"], "hold")
        a, b, c, e = [x["trace"] for x in d["statements"]]
        self.assertEqual(
            [v["status"] for v in (a, b, c, e)],
            ["external_or_excluded", "planned", "located", "placeholder"],
        )
        self.assertFalse(a["measurements"] or b["measurements"])
        self.assertEqual(c["measurements"][0]["pointer"], "/trials")
        self.assertEqual(
            c["measurements"][0]["source_sha256"],
            report["sources"]["p1:metrics.json"]["sha256"],
        )

    def test_context_requires_unique_table_row(self):
        assertion = "## Discussion\nPine accuracy improved."
        x = self.assess(self.pair_table + assertion, self.measured)["documents"][
            "main.md"
        ]["statements"][-1]
        self.assertEqual(x["trace"]["table_context"][0]["pointer"], "/Pine/accuracy")
        x = self.assess(self.pair_table * 2 + assertion, self.measured)["documents"][
            "main.md"
        ]["statements"][-1]
        self.assertEqual(x["trace"]["table_context"], [])

    def test_journal_notes_are_filtered(self):
        from journal_examples import compare_examples, LIBRARY

        example = json.loads(LIBRARY.read_text(encoding="utf8"))[0]
        lines = [example["topics"][0], "## References", example["cues"][0]]
        journal = example["journal"]
        self.assertIn(
            example["doi"],
            [
                v["doi"]
                for v in compare_examples(lines, journal, "empirical")["examples"]
            ],
        )
        for note in (
            {"doi": example["doi"]},
            dict(example, retracted=True),
            dict(example, doi_checked=False),
            dict(example, full_text_checked=False),
            dict(example, status="preprint"),
            dict(example, locator=""),
        ):
            library = self.put("sample.json", [note])
            self.assertFalse(
                compare_examples(lines, journal, "empirical", library)["examples"]
            )
        lib = self.put("sample.json", [example, example])
        x = compare_examples(lines, journal, "empirical", lib)
        self.assertEqual(len(x["examples"]), 1)
        self.assertFalse(x["examples"][0]["manuscript_lines"])
        self.assertFalse(compare_examples(lines, journal, "survey", lib)["examples"])
        self.assertFalse(
            compare_examples(lines, "Another journal", "empirical", lib)["examples"]
        )

    def test_independent_column_and_primary_rule(self):
        self.put(
            "main.md",
            "| 主配置 | A接受 | U未知 |\n|---|---|---|\n| PineBase | 13 | 13 |\n| PinePlus | 13 | 13 |",
        )
        rows = {"pine3": dict(A=13, U=13), "pine3_plus": dict(A=13, U=13)}
        self.put(
            "runs/v2/metrics.json",
            dict(primary_pair=list(rows), scores=dict(raw=rows, adjusted=rows)),
        )
        self.put("protocol.json", dict(primary_rule="adjusted"))
        got = self.doc()["links"]
        self.assertEqual(
            [r["definition"]["pointer"] for r in got],
            ["/scores/adjusted/" + m + "/" + f for m in rows for f in ("A", "U")],
        )
        self.assertTrue(all("primary_rule" in r["definition"]["primary"] for r in got))
        self.put(
            "runs/v2/metrics.json",
            dict(primary_rule="raw", primary_pair=list(rows), scores=dict(raw=rows, adjusted=rows)),
        )
        self.assertTrue(all(not r["links"] for r in self.doc()["links"]))

    def test_config_id_and_scaled_column_only(self):
        self.put(
            "main.md",
            "分数乘100显示。\n\n| 配置 | 全局分 | 全局USD/任务 |\n|---|---|---|\n| v0/a/0.1 | 52.5 | 0.23 |",
        )
        self.put(
            "metrics.json",
            {
                "configs": [
                    {"id": v, "global": {"score": 0.525, "cost_usd": 0.23}}
                    for v in ("v0/a/0", "v0/a/0.1")
                ]
            },
        )
        rows = [r for r in self.doc()["links"] if r.get("cell", 0) > 1]
        self.assertEqual([r["links"][0]["scale"] for r in rows], [100, 1])
        self.assertTrue(all("/configs/1/" in r["definition"]["pointer"] for r in rows))

    def test_declared_alias_and_group(self):
        self.put("main.md", "|Method|Acc|\n|---|---|\n|Blue / Red|87%|")
        obj = dict(
            method_aliases={"Blue": "p1", "Red": "p2"},
            column_map={"Acc": "success"},
            scores={"p1": {"success": 0.87}, "p2": {"success": 0.87}},
        )
        self.put("metrics.json", obj)
        row = self.doc()["links"][0]
        self.assertEqual(row["status"], "ambiguous")
        self.assertEqual(
            [i["pointer"] for i in row["method_group"]],
            ["/scores/p1/success", "/scores/p2/success"],
        )
        obj["scores"]["p2"]["success"] = 0.5
        self.put("metrics.json", obj)
        self.assertEqual(self.doc()["links"][0]["status"], "unresolved")

    def test_mixed_number_and_order(self):
        from auto_evidence import occurrences

        text = "甲组的Alpha42.0455%、Beta32.5%，型号B12不算。"
        rows = [r for r, *_ in occurrences(text, "main.md")]
        self.assertEqual([r["raw"] for r in rows], ["42.0455%", "32.5%"])
        self.assertEqual(text.index("42") + 1, rows[0]["column"])
        for t in (
            "Pine、Oak、Birch 分别有 14、15、16 个。",
            "Pine, Oak, and Birch scored 14, 15, and 16, respectively.",
        ):
            self.assertEqual(
                [r["subject"] for r, *_ in occurrences(t, "paper.md")], ["Pine", "Oak", "Birch"]
            )
        t = "We compared Pine and Oak. 按照原规则、消除例外后，分别有 14 和 16 个。"
        self.assertEqual([r["subject"] for r, *_ in occurrences(t, "paper.md")], ["Pine", "Oak"])

    def test_nested_failed_and_synthetic(self):
        for field in (dict(status="failed"), dict(synthetic=True)):
            r = self.assess(
                self.pair_table, dict(Pine=dict(accuracy=0.9, **field), Oak=dict(accuracy=0.8))
            )
            self.assertEqual(r["status"], "review_required")
            self.assertFalse(r["documents"]["main.md"]["values"][0]["links"])

    def test_percent_units(self):
        r = self.assess(
            self.pair_table.replace("90%", "0.9%"),
            dict(self.measured, units=dict(accuracy="fraction")),
        )
        self.assertEqual(r["status"], "hold")
        self.assertEqual(r["documents"]["main.md"]["counts"]["value_conflict"], 1)
        r = self.assess(self.pair_table.replace("90%", "0.9%"), self.measured)
        self.assertEqual(r["status"], "review_required")

    def test_verified_narrow_claim(self):
        for claim in [
            "Oak achieved higher accuracy than Pine.",
            "Oak的准确率高于Pine。",
            "Oak outperformed Pine on accuracy.",
        ]:
            r = self.assess(self.pair_table + claim, self.measured, "TMLR")
            self.assertEqual(r["status"], "hold")
            self.assertEqual(
                r["documents"]["main.md"]["claims"][0]["verdict"], "contradicted_direction"
            )
        r = self.assess(
            self.pair_table + "Pine had higher accuracy than Oak.", self.measured, "JMLR"
        )
        self.assertEqual(r["status"], "local_checks_clear")
        self.assertFalse(r["editor"]["policy_verified"])
        self.assertEqual(r["documents"]["main.md"]["counts"]["supported_direction"], 1)
        for claim in (
            "Oak outperformed Pine.",
            "Pine did not have higher accuracy than Oak.",
            "Pine always wins.",
        ):
            self.assertEqual(
                self.assess(self.pair_table + claim, self.measured)["status"], "review_required"
            )

    def test_false_value_and_hold(self):
        for claim in (
            "Oak achieved 90% accuracy.",
            "Oak的准确率为90%。",
            "[RESULT NEEDED]",
            "TODO: author approval",
        ):
            self.assertEqual(self.assess(self.pair_table + claim, self.measured)["status"], "hold")
        self.assertEqual(
            self.assess(self.pair_table, dict(self.measured, paper_go=False))["status"], "hold"
        )
        self.assertEqual(
            self.assess(self.pair_table, dict(self.measured, decision=dict(advance=False)))[
                "status"
            ],
            "review_required",
        )

    def test_named_rule_overrides_default_and_primary_metric(self):
        self.put("main.md", "Table 1. Rule: new\n\n|Model|Primary metric|\n|--|--|\n|Oak|30%|")
        self.put(
            "metrics.json",
            dict(
                primary_metric="recall",
                primary_rule="old",
                old={"Oak": {"recall": 0.3}},
                new={"Oak": {"recall": 0.3}},
            ),
        )
        row = next(r for r in self.doc()["links"] if r["raw"] == "30%")
        self.assertEqual(row["definition"]["pointer"], "/new/Oak/recall")

    def test_cli_review_read_only(self):
        self.put("main.md", self.pair_table + "Oak had higher accuracy than Pine.")
        self.put("metrics.json", self.measured)
        cmd = [
            sys.executable,
            str(Path(__file__).with_name("review_paper.py")),
            "--root",
            str(self.root),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
        self.assertIn("方向相反", proc.stdout)
        self.assertEqual(sorted(f.name for f in self.root.iterdir()), ["main.md", "metrics.json"])
        self.assertEqual(
            subprocess.run(cmd + ["--paper", "../outside.md"], capture_output=True).returncode, 2
        )

    def test_lineage_and_ambiguous_copies(self):
        self.put("main.md", "Accuracy 80%.")
        source = self.put("runs/a/metrics.json", dict(correct=8, total=10))
        sha = digest(source.read_bytes())
        self.put("summary.json", dict(accuracy=0.8, source_sha256=sha, source_role="aggregate"))

        def status():
            report = scan(self.root)
            parent = report["sources"]["p1:summary.json"]["lineage"]["parents"][0]
            return parent["status"]

        self.assertEqual(status(), "unique")
        self.put("result-audit.json", dict(inputs={"metrics": sha}, status="PASS"))
        receipt = scan(self.root)["sources"]["p1:result-audit.json"]
        self.assertEqual(receipt["fields"], 0)
        self.assertEqual(receipt["lineage"]["parents"][0]["status"], "unique")
        self.put("runs/b/metrics.json", dict(correct=8, total=10))
        self.assertEqual(status(), "multiple")
        self.put("summary.json", dict(accuracy=0.8, source_sha256="0" * 64))
        self.assertEqual(status(), "unresolved")
        self.put("summary.json", dict(accuracy=0.8, source_sha256="short"))
        self.assertEqual(status(), "invalid")

    def test_bounded_calculations(self):
        self.put("main.md", "Accuracy 80%.")
        self.put(
            "metrics.json",
            dict(
                accuracy=0.8,
                correct=8,
                total=10,
                rate=0.3,
                successes=5,
                a=dict(mean=0.5, seed_scores=[1, None, 0]),
                b=dict(mean=0.4, values=[0.5, 0.3]),
                c=dict(mean=0, values=[1, 2], weights=[1, 2]),
                d=dict(mean=0.5, values=[0, 1], weights=[0, 0]),
                aggregations=[
                    dict(
                        target="/" + k + "/mean",
                        inputs=["/" + k + "/values/0", "/" + k + "/values/1"],
                        op="weighted_mean",
                        weights=["/" + k + "/weights/0", "/" + k + "/weights/1"],
                    )
                    for k in "cd"
                ],
            ),
        )
        result = scan(self.root)["arithmetic"]["p1:metrics.json"]
        self.assertEqual(
            {k: v["status"] for k, v in result.items()},
            {
                "/accuracy": "agrees",
                "/rate": "disagrees",
                "/a/mean": "unavailable",
                "/b/mean": "agrees",
                "/c/mean": "disagrees",
                "/d/mean": "unavailable",
            },
        )
        self.assertEqual(result["/c/mean"]["basis"], "declared")

    def test_declared_failure_blocks_claim_only_on_active_source(self):
        obj = dict(Pine=dict(accuracy=0.9, correct=8, total=10), Oak=dict(accuracy=0.8))
        paper = self.pair_table + "Pine had higher accuracy than Oak."
        self.assertEqual(self.assess(paper, obj)["status"], "review_required")
        obj["aggregations"] = [
            dict(target="/Pine/accuracy", inputs=["/Pine/correct", "/Pine/total"], op="ratio")
        ]
        report = self.assess(paper, obj)
        self.assertEqual(report["status"], "hold")
        self.assertEqual(
            report["documents"]["main.md"]["claims"][0]["verdict"], "needs_interpretation"
        )
        obj["Pine"]["correct"] = 9
        obj["unrelated"] = dict(accuracy=0.7, correct=0, total=8)
        self.assertEqual(self.assess(paper, obj)["status"], "local_checks_clear")
        obj["gates"] = {"robustness": False}
        self.assertEqual(self.assess(paper, obj)["status"], "review_required")

    def test_multiple_operations(self):
        from decimal import Decimal
        from lineage import arithmetic

        pair = list(map(Decimal, ["0.6", "0.5"]))
        self.assertEqual(arithmetic("points", pair), 10)
        self.assertEqual(arithmetic("relative_change", pair), Decimal("0.2"))
        self.assertEqual(arithmetic("relative_reduction", pair), Decimal("-0.2"))
        with self.assertRaises(ValueError):
            arithmetic("ratio", [Decimal(1), Decimal(0)])
        with self.assertRaises(ValueError):
            arithmetic("custom", pair)

    def test_claim_inventory(self):
        paper = "---\nabstract: |\n  We do not claim this effect\n  generalizes to all datasets. Pine reached 90%.\n---\n## Conclusion\n这是首次证明因果机制。我们未能排除偏差。\n"
        doc = self.assess(paper, self.measured)["documents"]["main.md"]
        a, b, c, d = doc["statements"]
        self.assertEqual((a["section"], a["line"], a["end_line"]), ("abstract", 3, 4))
        self.assertIn("negative", a["tags"])
        self.assertIn("generalization", a["tags"])
        self.assertFalse(a["value_indices"])
        self.assertEqual(doc["values"][b["value_indices"][0]]["raw"], "90%")
        self.assertTrue({"theory", "mechanism", "novelty"} <= set(c["tags"]))
        self.assertIn("negative", d["tags"])
        self.assertNotEqual(b["verdict"], "supported_direction")

    def test_latex_and_exclusions(self):
        from scientific_claims import inventory

        lines = [
            "% We always win.",
            r"\begin{abstract}We propose a model.",
            r"\end{abstract}",
            r"\section{Results}We did not win.",
            "## References",
            "We always win.",
        ]
        items, counts = inventory(lines, [], [])
        self.assertEqual([x["section"] for x in items], ["abstract", "results"])
        self.assertEqual(items[1]["tags"], ["negative", "comparison"])
        self.assertIn("conclusion", counts["unseen_sections"])

    def test_fold_scope(self):
        self.put("main.md", "| Fold | Pine accuracy |\n|---|---|\n| dev | 80% |\n")
        self.put(
            "metrics.json",
            dict(
                folds={
                    s: dict(arms={k: dict(accuracy=0.8) for k in ["Pine", "Oak"]})
                    for s in ["dev", "final"]
                }
            ),
        )
        self.assertEqual(
            self.doc()["links"][0]["links"][0]["pointer"], "/folds/dev/arms/Pine/accuracy"
        )

    def test_scale_only_the_labeled_column(self):
        self.put(
            "main.md", "| Method | Recall@5×100 | Bytes |\n|---|---|---|\n| Pine | 76.50 | 128 |"
        )
        self.put("metrics.json", dict(Pine=dict(recall=0.765, bytes=128)))
        rows = self.doc()["links"]
        self.assertEqual(
            [(r["unit"], r["links"][0]["scale"]) for r in rows], [("scaled100", 100), ("number", 1)]
        )

    def test_panel_means_and_counts(self):
        self.put("main.md", "Accuracy 60%.")
        self.put(
            "metrics.json",
            dict(
                macro=dict(Pine=dict(score=0.6)),
                by_source={"a/b": dict(Pine=dict(score=0.5)), "c": dict(Pine=dict(score=0.7))},
                counts=dict(
                    n=10,
                    accuracy=0.6,
                    macro_f1=0.6,
                    confusion_matrix=[[3, 1], [3, 3]],
                    supported_recall=0.5,
                    class_order=[0, 1],
                ),
                unknown=dict(confusion_matrix=[[0, 0], [1, 2]], macro_f1=0.4, supported_recall=0.5),
                macro_test_score=dict(Pine=0.6),
                datasets={"alpha": dict(test=dict(methods=dict(Pine=dict(score=0.5)))), "beta": {}},
            ),
        )
        checks = scan(self.root)["arithmetic"]["p1:metrics.json"]
        self.assertNotIn("/unknown/supported_recall", checks)
        self.assertEqual(checks["/macro_test_score/Pine"]["status"], "unavailable")
        for pointer in (
            "/macro/Pine/score",
            "/counts/n",
            "/counts/accuracy",
            "/counts/macro_f1",
            "/counts/supported_recall",
        ):
            self.assertEqual(checks[pointer]["status"], "agrees")

    def test_sibling_digest_only(self):
        self.put("reviews/draft.md", "Score 77.")
        raw = self.put("metrics.json", {"count": 45})
        self.put(
            "reviews/result-audit-v1.json", dict(inputs={"a": digest(raw.read_bytes())}, score=77)
        )
        d = scan(self.root, ["reviews/draft.md"])
        self.assertEqual(
            d["sources"]["p1:reviews/result-audit-v1.json"]["lineage"]["parents"][0]["status"],
            "unique",
        )
        self.assertEqual(d["fields"], 1)
        self.assertEqual(d["manuscripts"]["reviews/draft.md"]["links"][0]["status"], "unresolved")


if __name__ == "__main__":
    unittest.main()
