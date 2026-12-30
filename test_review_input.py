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


    def test_frontiers_boilerplate_and_multiline_merge(self):
        text = (
            "Manuscript ID: 987654\n"
            "Dear Dr. Zhang,\n"
            "Reviewer #1:\n"
            "1. Please clarify the statistical test used in Table 2.\n"
            "Specifically, report the exact p-values and confidence intervals.\n"
            "Also check whether normality was tested.\n"
            "2. Improve the resolution of Figure 3.\n"
            "Best regards,\n"
            "The Frontiers Editorial Team\n"
            "Frontiers in Immunology\n"
        )
        rows = parse(text)
        comments = [r for r in rows if r["kind"] == "comment"]
        notes = [r for r in rows if r["kind"] == "note"]
        self.assertEqual(len(comments), 2)
        self.assertEqual(comments[0]["num"], "1")
        self.assertIn("exact p-values", comments[0]["text"])
        self.assertIn("normality was tested", comments[0]["text"])
        self.assertEqual((comments[0]["start"], comments[0]["end"]), (4, 6))
        self.assertEqual(comments[1]["num"], "2")
        self.assertTrue(any("Frontiers Editorial Team" in n["text"] and n["role"] == "other" for n in notes))
        self.assertTrue(any("Manuscript ID" in n["text"] and n["role"] == "other" for n in notes))
        self.assertFalse(any("Frontiers Editorial Team" in c["text"] for c in comments))

    def test_ai_parse_reviews(self):
        import json
        from review_input import ai_parse_reviews

        raw_decision = (
            "Dear Authors,\n"
            "Reviewer 1:\n"
            "1. Please explain the control group.\n"
            "The sample size is unclear.\n"
            "Frontiers Editorial Team\n"
        )
        fake_llm_output = (
            "<think>Analyzing decision letter...</think>\n"
            "```json\n"
            + json.dumps(
                [
                    {"source": "O1", "num": "", "severity": "未指定", "role": "other", "text": "Dear Authors,"},
                    {
                        "source": "r1",
                        "num": "1",
                        "severity": "major",
                        "role": "comment",
                        "text": "1. Please explain the control group.\nThe sample size is unclear.",
                    },
                    {"source": "O1", "num": "", "severity": "未指定", "role": "other", "text": "Frontiers Editorial Team"},
                ],
                ensure_ascii=False,
            )
            + "\n```"
        )
        rows = ai_parse_reviews(raw_decision, lambda prompt, sys_prompt: fake_llm_output)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["kind"], "note")
        self.assertEqual(rows[1]["source"], "R1")
        self.assertEqual(rows[1]["severity"], "Major")
        self.assertEqual(rows[1]["kind"], "comment")
        self.assertEqual((rows[1]["start"], rows[1]["end"]), (3, 4))
        self.assertEqual(rows[2]["role"], "other")
        self.assertEqual(rows[2]["kind"], "note")

    def test_auto_exit_lifecycle(self):
        import json, tempfile, threading, time, urllib.request
        from pathlib import Path
        from unittest.mock import patch
        import app_server as app

        with tempfile.TemporaryDirectory() as tmp, patch.object(app, "DB", Path(tmp) / "t.sqlite"), patch.object(app, "AUTO_EXIT_GRACE", 0.2):
            app.init()
            with app.CLIENT_LOCK:
                app.ACTIVE_CLIENTS.clear()
                app.SEEN_CLIENT = False
            app.cancel_shutdown_timer()
            server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
            th = threading.Thread(target=server.serve_forever, daemon=True)
            th.start()
            base = f"http://127.0.0.1:{server.server_port}"

            def post(path, body, send_hdr=True):
                headers = {"Content-Type": "application/json", "Origin": base}
                if send_hdr:
                    headers["X-RD"] = app.TOKEN
                req = urllib.request.Request(base + path, json.dumps(body).encode(), headers)
                with urllib.request.urlopen(req, timeout=3) as res:
                    return json.loads(res.read())

            try:
                self.assertTrue(post("/api/auto-exit", {})["enabled"])
                post("/api/client-open", {"clientId": "tab1"})
                # Simulate reload: close tab1, immediately open tab2 before grace period expires
                post("/api/client-close", {"clientId": "tab1", "token": app.TOKEN}, send_hdr=False)
                post("/api/client-open", {"clientId": "tab2"})
                time.sleep(0.35)
                self.assertTrue(th.is_alive())
                # Now close last tab -> should auto-shutdown cleanly
                post("/api/client-close", {"clientId": "tab2", "token": app.TOKEN}, send_hdr=False)
                th.join(timeout=2.0)
                self.assertFalse(th.is_alive())
            finally:
                app.cancel_shutdown_timer()
                server.shutdown()
                server.server_close()


    def test_inplace_docx_export_preserves_tables_and_styles(self):
        import base64, io, zipfile
        from docx import Document
        from revision import prepare, export

        doc = Document()
        doc.add_heading("Introduction", level=1)
        doc.add_paragraph("Original nanoparticle size was 80 nm.")
        tbl = doc.add_table(rows=2, cols=2)
        tbl.cell(0, 0).text = "Metric"
        tbl.cell(0, 1).text = "Value"
        tbl.cell(1, 0).text = "Size"
        tbl.cell(1, 1).text = "80 nm"
        buf = io.BytesIO()
        doc.save(buf)
        raw_docx = buf.getvalue()

        files = [
            dict(role="v1", name="manuscript.docx", data=base64.b64encode(raw_docx).decode()),
            file("decision", "Reviewer #1:\n1. Please report PDI."),
        ]
        s, _ = prepare(files)
        s["blocks"][1] = "Original nanoparticle size was 80 nm with PDI 0.15."
        out_zip = export(s, 1, base_docx=raw_docx)
        with zipfile.ZipFile(io.BytesIO(out_zip)) as z:
            checklist = z.read("internal/checklist.txt").decode("utf-8")
            self.assertIn("已基于原稿 DOCX 就地修补", checklist)
            clean_doc = Document(io.BytesIO(z.read("DRAFT-clean.docx")))
            self.assertEqual(len(clean_doc.tables), 1)
            self.assertEqual(clean_doc.tables[0].cell(1, 1).text, "80 nm")
            self.assertIn("PDI 0.15", clean_doc.paragraphs[1].text)
            with zipfile.ZipFile(io.BytesIO(z.read("DRAFT-track.docx"))) as tz:
                xml = tz.read("word/document.xml").decode("utf-8")
                self.assertIn("<w:ins", xml)
                self.assertIn("with PDI 0", xml)

    def test_pdf_decision_unpack(self):
        import base64
        from revision import unpack

        # Minimal valid 1-page PDF containing selectable text "Reviewer 1: Please clarify."
        stream = b"BT /F1 12 Tf 72 720 Td (Reviewer 1: Please clarify.) Tj ET"
        objs = [
            b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
            b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
            f"4 0 obj << /Length {len(stream)} >> stream\n".encode() + stream + b"\nendstream endobj\n",
            b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        ]
        pdf = bytearray(b"%PDF-1.4\n")
        offsets = [0]
        for o in objs:
            offsets.append(len(pdf))
            pdf.extend(o)
        xref_pos = len(pdf)
        pdf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
        for off in offsets[1:]:
            pdf.extend(f"{off:010d} 00000 n \n".encode())
        pdf.extend(f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode())

        _, _, content = unpack(dict(role="decision", name="decision.pdf", data=base64.b64encode(bytes(pdf)).decode()))
        self.assertIn("Reviewer 1", content)
        self.assertIn("Please clarify", content)

    def test_ai_split_and_locate(self):
        import json
        from review_input import ai_split_requirements, ai_locate_blocks

        reqs = ai_split_requirements(
            "Please add sample size and clarify statistical tests.",
            lambda p, s: "<think>ok</think>```json\n" + json.dumps(["Add sample size", "Clarify statistical tests"]) + "\n```",
        )
        self.assertEqual(reqs, ["Add sample size", "Clarify statistical tests"])

        matches = ai_locate_blocks(
            "Clarify statistical tests.",
            ["Title of paper", "Methods: we used t-tests.", "Conclusion."],
            lambda p, s: json.dumps([{"block": 2, "reason": "Mentions statistical tests"}]),
        )
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["block"], 1)
        self.assertEqual(matches[0]["label"], "P2")

    def test_archive_delete_and_word_mcp(self):
        import json, sqlite3, tempfile, threading
        from contextlib import closing
        from http.server import ThreadingHTTPServer
        from pathlib import Path
        from unittest.mock import patch
        from docx import Document
        import app_server as app, connections, word_mcp_server

        with tempfile.TemporaryDirectory() as tmp, patch.object(app, "DB", Path(tmp) / "t.sqlite"):
            app.init()
            with closing(sqlite3.connect(app.DB)) as db, db:
                prev = app.handle(db, "/api/preview", {"files": [file("v1", "Para 1"), file("decision", "E1:\n1. Check.")]})
                created = app.handle(
                    db,
                    "/api/projects",
                    {
                        "files": [file("v1", "Para 1"), file("decision", "E1:\n1. Check.")],
                        "docs": prev["docs"],
                        "sources": ["E1"],
                        "name": "Demo Paper",
                        "requestId": "req-1",
                        "location": tmp,
                    },
                )
                pid = created["pid"]
                app.handle(db, "/api/archive", {"pid": pid, "archived": True})
                listed = app.handle(db, "/api/list", {})
                self.assertTrue(listed["projects"][0]["archived"])
                app.handle(db, "/api/delete-project", {"pid": pid})
                self.assertEqual(app.handle(db, "/api/list", {})["projects"], [])

            # End-to-end test: Draftfolio connections.mcp() talking to word_mcp_server.py
            docx_path = Path(tmp) / "paper.docx"
            d = Document()
            d.add_paragraph("First paragraph.")
            d.add_paragraph("Second paragraph.")
            d.save(docx_path)

            srv = ThreadingHTTPServer(("127.0.0.1", 0), word_mcp_server.MCPHandler)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                server_cfg = {"url": f"http://127.0.0.1:{srv.server_port}/mcp", "headers": {}}
                listed_tools = connections.mcp(server_cfg)
                names = {t["name"] for t in listed_tools["tools"]}
                self.assertIn("word_list_paragraphs", names)
                self.assertIn("word_replace_paragraph", names)
                connections.mcp(
                    server_cfg,
                    {
                        "confirmed": True,
                        "tool": "word_replace_paragraph",
                        "arguments": {"file_path": str(docx_path), "index": 2, "new_text": "Updated second paragraph."},
                    },
                )
                d2 = Document(docx_path)
                self.assertEqual(d2.paragraphs[1].text, "Updated second paragraph.")
            finally:
                srv.shutdown()
                srv.server_close()
