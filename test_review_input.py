"""Regression cases for intake, correction and exporting unnumbered comments."""
import unittest
from revision import parse, prepare, audit
from review_input import revise, protected
from response_letter import plan
from test_revision import file


class ReviewInput(unittest.TestCase):
    def test_boundaries(self):
        rows = parse("Editor:\nPlease clarify.\n**Reviewer #1:**\nThis study is useful.\n"
                     "Major comments:\n1. Methods\n1.1. Specify tests.\n1.2. Report N.\n"
                     "In summary, revise.\n审稿人2：\n请补充图注。")
        self.assertEqual([(r["source"], r["role"], r["num"]) for r in rows], [
            ("E1", "candidate", ""), ("R1", "overview", ""),
            ("R1", "heading", "1"), ("R1", "comment", "1.1"),
            ("R1", "comment", "1.2"), ("R1", "closing", ""),
            ("R2", "candidate", "")])
        self.assertEqual(rows[3]["start"], 7)
        self.assertEqual(rows[3]["severity"], "Major")
        self.assertEqual(rows[-1]["severity"], "未指定")

    def test_manual(self):
        s, _ = prepare([file("v1", "Paper")])
        raw = dict(source="R1", text="Please explain.", num="", role="comment",
                   severity="未指定", approved=True, reply="Imported")
        revise(s, [dict(raw, source="E1"), dict(raw, num="3"), raw, raw])
        self.assertEqual([x["code"] for x in plan(s)], ["E.U1", "R1.3", "R1.U1", "R1.U2"])
        self.assertEqual(len({r["id"] for r in s["rows"]}), 4)
        self.assertFalse(any(r["reply"] or r["approved"] for r in s["rows"]))

    def test_keep_work(self):
        s, _ = prepare([file("v1", "Paper"), file("decision", "E1:\n1. Explain.\n2. Check.")])
        a, b = s["rows"]
        a.update(reply="Done", approved=True)
        tid = a["requirements"][0]["task"]
        s["tasks"][tid].update(ok=True, links=["0"])
        self.assertEqual(protected(s), {a["id"]})
        for records in [[b], [dict(a, role="overview"), b], [a, a]]:
            with self.assertRaises(ValueError):
                revise(s, records)
        revise(s, [b, dict(a, source="R1", num="1.1", text="Explain again.")])
        row = s["rows"][1]
        self.assertEqual(row["reply"], "Done")
        self.assertEqual(row["id"], a["id"])
        self.assertFalse(row["approved"])
        self.assertTrue(row["requirementsReview"])
        self.assertEqual(s["tasks"][tid]["links"], ["0"])
        self.assertIn("原证据", dict(audit(s))[row["id"]])

    def test_realign_letter(self):
        s, _ = prepare([file("v1", "Paper"), file("decision", "E1:\n1. Check."),
                        file("letter", "Reviewer #2:\n1. Check.\nResponse: Done.")])
        self.assertEqual(s["letter"][0]["choices"], [])
        revise(s, [dict(s["rows"][0], source="R2")])
        self.assertEqual(s["letter"][0]["choices"], [s["rows"][0]["id"]])
        self.assertFalse(s["letter"][0]["assigned"])
