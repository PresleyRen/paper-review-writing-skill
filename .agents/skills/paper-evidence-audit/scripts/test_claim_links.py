"""Synthetic regression checks. Invoke this file with Python 3.10+."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import claim_links as cl
from relations import compare


class Binding(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.save("paper.tex", "Beta hit 31.\nAlpha hit 31. An unknown hit 31.\nTest hit 9.")
        self.save("values.json", '{"Beta":{"hit":31},"Alpha":{"hit":31},"n":9}')
        self.src = dict(run="r", path="values.json")
        self.cfg = dict(paper="paper.tex", sources=[self.src])

    def save(self, name, text):
        (self.root/name).write_text(text, encoding="utf-8")

    def links(self):
        return cl.audit(self.root, self.cfg)["paper_links"]

    def test_large_seed_with_precise_measurements(self):
        self.save("paper.tex", "Loss 0.1234567891.")
        self.save("values.json", '{"seed":18446744073709551615,"loss":0.12345678914}')
        self.assertEqual(self.links()[0]["links"][0]["pointer"], "/loss")

    def test_same_values(self):
        a, b, c, d = self.links()
        self.assertEqual(a["links"][0]["pointer"], "/Beta/hit")
        self.assertEqual(b["links"][0]["pointer"], "/Alpha/hit")
        self.assertEqual((b["line"], b["column"]), (2, 11))
        self.assertEqual(d["status"], "weak")
        self.assertEqual(c["status"], "ambiguous")

    def test_prior_subject(self):
        self.save("paper.tex", "We selected Beta. It reached 31.")
        self.assertEqual(self.links()[0]["links"][0]["pointer"], "/Beta/hit")

    def test_ties_abstain(self):
        self.save("paper.tex", "The hit was 31.")
        x = self.links()[0]
        self.assertEqual((x["status"], x["tied"]), ("ambiguous", 2))

    def test_units_rounding_and_sign(self):
        self.save("paper.tex", r"Rate \ensuremath{-}12.35\%. Delta -12.35 pp, 12.35, rate -12.35%.")
        self.save("values.json", '{"rate":-0.12345}')
        self.src.update(unit="percent", scale=100)
        self.assertEqual([x["status"] for x in self.links()],
                         ["candidate", "unresolved", "unresolved", "candidate"])

    def test_repeated_totals_and_context_loss(self):
        self.save("values.json",'[{"name":"Aster","n":200,"hits":55},{"name":"Birch","n":110,"hits":55}]')
        self.save("paper.tex","Aster recorded 55 of 200.")
        self.save("revision.tex","Cedar recorded 55 of 200.")
        self.cfg["revision"] = "revision.tex"
        report = cl.audit(self.root,self.cfg)
        first = report["revision_links"][0]
        self.assertEqual(first["links"][0]["pointer"], "/0/hits")
        self.assertEqual(first["links"][0]["same_record"], ["200"])
        self.assertTrue(report["link_changes"]["lost"])
        self.save("paper.tex", "We recorded 55.")
        self.assertEqual(self.links()[0]["status"], "ambiguous")

    def test_escaped_keys_and_row_id(self):
        self.save("values.json",'[{"name":"Birch","a/b~":50},{"name":"Oak","a/b~":50}]')
        self.save("paper.tex","Oak recorded 50.")
        self.assertEqual(self.links()[0]["links"][0]["pointer"],"/1/a~1b~0")

    def test_csv_and_tsv(self):
        for name, sep in (("r.csv", ","), ("r.tsv", "\t")):
            self.save(name, "method,success,other\nBeta,31,31\nAlpha,31,31".replace(",", sep))
            self.src.update(path=name, labels=["method"], include=["/*/success"])
            self.assertEqual(self.links()[1]["links"][0]["pointer"],"/1/success")

    def test_malformed(self):
        for filename, data in (("x.csv", "a,a\n1,1"), ("x.csv", "a,b\n1"),
                               ("x.json", '{"a":1,"a":2}')):
            self.src.update(path=filename)
            self.save(filename, data)
            with self.assertRaises(ValueError):
                self.links()

    def test_context_and_aliases(self):
        self.src["context"] = ["held-out"]
        self.assertTrue(all(x["status"] == "unresolved" for x in self.links()))
        self.save("paper.tex", "Held-out observations.\nTotal: 9.")
        self.cfg["aliases"] = {"n":["Total"]}
        self.assertEqual(self.links()[0]["status"], "candidate")

    def test_version_and_change(self):
        self.src["sha256"] = hashlib.sha256((self.root/"values.json").read_bytes()).hexdigest()
        self.save("revision.tex", "Alpha hit 31.")
        self.cfg["revision"] = "revision.tex"
        r = cl.audit(self.root, self.cfg)
        self.assertTrue(r["sources"]["r"]["pinned"])
        self.assertEqual(r["link_changes"]["lost"][0]["pointer"],"/Beta/hit")
        self.save("values.json",'{"Beta":{"hit":31}}')
        with self.assertRaisesRegex(ValueError, "version mismatch"):
            self.links()

    def test_invalid_root(self):
        with tempfile.TemporaryDirectory() as t:
            outside = Path(t)/"x.json"
            outside.write_text('{"total":31}')
            (self.root/"redirect.json").symlink_to(outside)
            self.src.update(path="redirect.json")
            with self.assertRaises(ValueError):
                self.links()

    def test_ledger(self):
        self.save("ledger.tsv","claim_id\tclaim\tdisposition\nC1\tBeta hit 31.\tactive\n"
                  "C2\thit 31.\tactive\nC3\tNo match\tactive\nC4\tTest hit 9.\twithdrawn\n")
        self.cfg.update(claims_file="ledger.tsv", revision="new.tex")
        self.save("new.tex","Other hit 31.")
        report = cl.audit(self.root, self.cfg)
        c = report["paper_claims"]
        self.assertEqual(c["C1"]["link_indices"], [0])
        self.assertEqual(c["C2"]["location"], "repeated")
        self.assertEqual(c["C3"]["location"], "absent")
        self.assertEqual(c["C4"]["location"], "withdrawn")
        self.assertEqual(report["revision_claims"]["C1"]["location"], "absent")

    def test_same_row_different_columns(self):
        self.save("x.csv","policy,base,choice\nBeta,82,82\n")
        self.save("paper.tex","Beta selected 82.")
        self.src.update(path="x.csv")
        self.assertEqual(self.links()[0]["status"],"ambiguous")
        self.cfg["aliases"] = {"choice":["selected"]}
        self.assertEqual(self.links()[0]["links"][0]["pointer"],"/0/choice")

    def test_split_does_not_hide_referent(self):
        self.save("paper.tex","For validation we compared Beta and Alpha.\nThe former hit 31.")
        self.save("new.tex","For validation we compared Beta and Alpha.\nThe latter hit 31.")
        self.src["context"] = ["validation"]
        self.cfg.update(revision="new.tex",entities={"a":["Alpha"],"b":["Beta"]})
        result = cl.audit(self.root,self.cfg)
        self.assertEqual(result["paper_links"][0]["links"][0]["pointer"],"/Beta/hit")
        self.assertEqual(result["revision_links"][0]["links"][0]["pointer"],"/Alpha/hit")
        self.save("values.json",'{"Beta":{"hit":31},"Alpha":{"hit":26}}')
        result = cl.audit(self.root,self.cfg)
        self.assertEqual(result["revision_links"][0]["status"],"conflict")
        self.assertTrue(result["link_changes"]["lost"])

    def test_current_split_overrides_previous(self):
        self.save("paper.tex","Dev: Alpha hit 31. Test: Alpha hit 31.")
        self.src.update(context=["dev"])
        self.cfg["sources"].append(dict(self.src,run="t",context=["test"]))
        self.assertEqual([x["links"][0]["run"] for x in self.links()], ["r","t"])
        self.assertEqual([x["status"] for x in self.links()],["candidate","candidate"])

    def test_paired_postposed_names(self):
        self.save("paper.tex","Rates were 31% for Beta and 31% for Alpha.")
        self.src["unit"] = "percent"
        self.cfg["entities"] = {"b":["Beta"],"a":["Alpha"]}
        rows = self.links()
        self.assertEqual([x["links"][0]["pointer"] for x in rows], ["/Beta/hit","/Alpha/hit"])
        self.assertEqual([x["status"] for x in rows],["candidate","candidate"])

    def test_invalid_cli(self):
        self.save("bad.json",'{"paper":"paper.tex","sources":[]}')
        p = subprocess.run([sys.executable,cl.__file__,self.root/"bad.json"],
                           capture_output=True, text=True)
        self.assertEqual((p.returncode,p.stdout),(2,""))
        self.assertNotIn("Traceback",p.stderr)


class Relations(unittest.TestCase):
    names = {"Alpha":["Alpha", "Alpha method"], "Beta":["Beta"]}

    def changed(self, x, y):
        return any(compare(x,y,self.names).values())

    def test_pronoun(self):
        x = "We selected Alpha. It solved 28 tasks."
        y = x.replace("Alpha","Beta")
        self.assertTrue(self.changed(x,y))
        self.assertFalse(self.changed(x,x.replace("selected","chose")))
        self.assertFalse(self.changed(x.replace(". ",".\n\n"),y.replace(". ",".\n\n")))

    def test_ordinal_pronoun(self):
        x = "Alpha and Beta ran. The former gained 3 over CNN."
        self.assertTrue(self.changed(x,x.replace("former","latter")))
        self.assertTrue(self.changed("Alpha和Beta。前者提高3分。","Alpha和Beta。后者提高3分。"))

    def test_roles_and_order(self):
        x = "Alpha led Beta by 4. Beta had higher cost."
        self.assertTrue(self.changed(x,x.replace("Alpha led Beta","Beta led Alpha")))
        self.assertTrue(self.changed(x,x.replace("higher","lower")))
        self.assertFalse(self.changed(x,"Beta had higher cost. Alpha led Beta by 4."))

    def test_scope(self):
        x = "The complete system scored 9 on the held-out set."
        for y in [x.replace("complete system","isolated feature"), x.replace("held-out","development")]:
            self.assertTrue(self.changed(x,y))

    def test_conditions_and_rephrasing(self):
        s = "Alpha raised the mean latency by 9 with equal sample weights."
        self.assertTrue(self.changed(s,s.replace("sample","group")))
        self.assertTrue(self.changed(s,s.replace("latency","throughput")))
        self.assertFalse(self.changed(s,s.replace("raised","increased")))

    def test_negation_moved(self):
        x = "Alpha did not outperform CNN. Beta outperformed CNN."
        y = "Alpha outperformed CNN. Beta did not outperform CNN."
        self.assertTrue(self.changed(x,y))


if __name__ == "__main__":
    unittest.main()
