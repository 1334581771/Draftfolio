import unittest, threading, tempfile, sqlite3, copy, os
from unittest.mock import patch
from contextlib import closing
import app_server as app
import gateway as g
from revision import *
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def file(role, text):
    return dict(
        role=role, name=role + ".txt", data=base64.b64encode(text.encode()).decode()
    )


class Revision(unittest.TestCase):
    def test_sources(self):
        lines = [
            "1. unknown",
            "Editor:",
            "1. first",
            "E2:",
            "1. second",
            "Reviewer #1:",
            "4. ask",
            "Reviewer 2:",
            "Minor comments",
            "1. spelling",
            "Reviewer #3:",
            "1. repeat",
            "1. twice",
            "R10:",
            "5. more",
        ]
        rows = parse("\n".join(lines))
        self.assertEqual(
            [r["source"] for r in rows],
            ["?", "E1", "E2", "R1", "R2", "R3", "R3", "R10"],
        )
        self.assertEqual(rows[4]["severity"], "Minor")
        self.assertEqual(len(set(r["id"] for r in rows)), 8)

    def test_export(self):
        s, _ = prepare(
            [file("v0", "One\nTwo"), file("decision", "R10:\n1. help\nEditor:\n2. fix")]
        )
        s["blocks"][0] = "New 1"
        with zipfile.ZipFile(io.BytesIO(export(s, 2))) as z:
            self.assertEqual(len(z.namelist()), 5)

            def read(name):
                return Document(io.BytesIO(z.read("DRAFT-" + name + ".docx")))

            self.assertEqual([p.text for p in read("clean").paragraphs], s["blocks"])
            xml = read("track")._element.xml
            self.assertIn("<w:ins ", xml)
            self.assertIn("<w:del ", xml)
            text = "\n".join(p.text for p in read("responses").paragraphs)
            self.assertLess(
                text.index("Editor / Associate Editor"), text.index("Reviewer #10")
            )
            self.assertIn("Missing response", text)

    def test_version(self):
        with tempfile.TemporaryDirectory() as path, patch.object(
            app, "DB", Path(path) / "db"
        ):
            app.init()
            with closing(sqlite3.connect(app.DB)) as db:
                files = [file("v1", "A"), file("decision", "Editor:\n1. fix")]
                p = dict(
                    files=files,
                    docs=prepare(files)[0]["docs"],
                    name="a",
                    requestId="1",
                    sources=["E1"],
                )
                pid = app.handle(db, "/api/projects", p)["pid"]
                self.assertTrue(app.handle(db, "/api/projects", p)["duplicate"])

                def call(op, **kwargs):
                    return app.handle(
                        db, "/p/" + pid + "/api/v2/" + op, dict(roundId=1, **kwargs)
                    )

                s = call("workspace")["state"]
                s["blocks"][0] = "B"
                for _ in range(2):
                    self.assertEqual(
                        call(
                            "save", requestId="2", baseVersion=1, state=s, event="test"
                        )["version"],
                        2,
                    )
                with self.assertRaises(FileExistsError):
                    call("save", requestId="3", baseVersion=1, state=s, event="test")
                call("restore", requestId="4", baseVersion=2, target=1)
                self.assertEqual(call("workspace")["state"]["blocks"], ["A"])
                self.assertEqual(app.load(db, pid, 2)[1]["blocks"], ["B"])
                incoming = file("v1", "C")
                result = call(
                    "compare", file=incoming, requestId="5", baseVersion=3, target=2
                )
                self.assertEqual(result["changes"][0]["kind"], "双方修改")
                call(
                    "external",
                    file=incoming,
                    hash=result["hash"],
                    requestId="6",
                    baseVersion=3,
                    target=2,
                    choices={"0": "new"},
                )
                self.assertEqual(call("workspace")["state"]["blocks"], ["C"])
                self.assertEqual(call("original", role="v1"), b"A")

    def test_gates(self):
        s, _ = prepare([file("v0", "data"), file("decision", "Editor:\n1. 上传清稿")])
        r = s["rows"][0]
        t = next(iter(s["tasks"].values()))
        t.update(ok=True, reason="prepared")
        r.update(reply="Done", approved=True)
        self.assertIn("缺附件", str(audit(s)))
        s["docs"]["attachment0"] = dict(name="clean.docx")
        t["links"] = ["attachment0"]
        self.assertFalse(audit(s))
        r["conflict"] = "delete or expand"
        self.assertTrue(audit(s))
        r["resolution"] = "explain"
        r["reply"] = "TODO"
        self.assertTrue(audit(s))

    def test_reply_only(self):
        s, _ = prepare(
            [
                file("v1", "text"),
                file(
                    "letter",
                    "Dear editor\nReviewer #10:\nComment 2: size?\nAuthor reply: 80 nm",
                ),
            ]
        )
        self.assertFalse(s["coverage"])
        self.assertEqual(s["letter"][1]["reply"], "Author reply: 80 nm")
        self.assertEqual(s["rows"][1]["source"], "R10")
        self.assertFalse(s["rows"][1]["reply"])

    def test_errors_do_not_retry(self):
        from urllib.error import HTTPError

        for error in [
            TimeoutError(),
            HTTPError("", 401, "", {}, None),
            HTTPError("", 429, "", {}, None),
        ]:
            with patch.object(g, "request", side_effect=error) as send:
                with self.assertRaises(type(error)):
                    g.generate("direct", "", "", "id", dict(message="x"))
                self.assertEqual(send.call_count, 1)

    def test_legacy(self):
        with tempfile.TemporaryDirectory() as path, patch.object(
            app, "DB", Path(path) / "revisedesk.sqlite3"
        ):
            folder = Path(path) / "projects" / "old"
            folder.mkdir(parents=True)
            data = dict(
                sections=[dict(blocks=[dict(id="p", plainEn="A")])],
                reviews={"R2-1": dict(en="Why?")},
            )
            state = dict(
                settings=dict(apiKey="secret"),
                done={"R2-1": True},
                responses={"R2-1": "Answer"},
            )
            for key, val in [("data", data), ("state", state)]:
                (folder / ("workbench_" + key + ".json")).write_text(json.dumps(val))
            s, _ = app.migrate("old")
            self.assertNotIn("secret", str(s))
            self.assertEqual(s["rows"][0]["source"], "?")
            self.assertEqual(s["rows"][0]["reply"], "Answer")
            self.assertTrue(audit(s))

    def test_gateway(self):
        calls = []

        class Mock(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                calls.append((self.path, self.headers.get("Authorization")))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(
                    json.dumps(
                        {
                            "name": "magpie",
                            "data": [{"id": "group/one", "context_window": 4096}],
                        }
                    ).encode()
                )

            def do_POST(self):
                calls.append(
                    (
                        self.path,
                        self.headers.get("Authorization"),
                        json.loads(
                            self.rfile.read(int(self.headers["Content-Length"]))
                        ),
                    )
                )
                self.send_response(200)
                self.end_headers()
                self.wfile.write(
                    b'{"choices":[{"finish_reason":"stop","message":{"content":"RD-OK"}}]}'
                )

        with ThreadingHTTPServer(("127.0.0.1", 0), Mock) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            seq = [
                dict(role="user", content="history"),
                dict(role="assistant", content="ok"),
                dict(role="user", content="保留 E1-C1 的 PDI，只改措辞"),
            ]
            with patch.dict(
                os.environ,
                REVISEDESK_BASE_URL="http://127.0.0.1:%d/v1/v1/" % server.server_port,
                REVISEDESK_API_KEY="fake",
            ):
                for kind in ["magpie", "direct"]:
                    url, key, _ = g.connect(kind, server.server_port)
                    if kind == "magpie":
                        self.assertEqual(calls[0], ("/api/hello", None))
                    payload = (
                        dict(messages=seq)
                        if kind == "magpie"
                        else dict(
                            message=seq[-1]["content"],
                            history=seq[:-1],
                            settings={"apiKey": "ignored"},
                        )
                    )
                    self.assertEqual(
                        g.generate(kind, url, key, "group/one", payload), "RD-OK"
                    )
                    path, auth, body = calls[-1]
                    self.assertEqual(path, "/v1/chat/completions")
                    self.assertEqual(
                        auth,
                        "Bearer "
                        + ("fake" if kind == "direct" else "magpie-revisedesk"),
                    )
                    self.assertEqual(body["messages"][1:], seq)
                    self.assertEqual(set(body), {"model", "messages"})
            server.shutdown()

    def test_failure(self):
        for kind in ("off", "bad"):
            with self.assertRaises(ValueError):
                g.connect(kind)
        with self.assertRaises(ValueError):
            g.messages(dict(message="x", messages=[]))
        with patch.object(g, "request", return_value={"name": "other"}):
            with self.assertRaises(ValueError):
                g.connect("magpie", 3425)
        with patch.object(g, "request", return_value={"data": []}):
            with self.assertRaises(ValueError):
                g.models("", "")
        with patch.object(
            g,
            "request",
            return_value={
                "choices": [
                    {"message": {"content": "partial"}, "finish_reason": "length"}
                ]
            },
        ):
            with self.assertRaises(ValueError):
                g.generate("direct", "", "", "test", dict(message="x"))

    def test_table(self):
        doc = Document()
        table = doc.add_table(rows=3, cols=3)
        for row, values in zip(
            table.rows,
            [
                ["Source", "Comment", "Response"],
                ["Reviewer #3", "PDI?", "0.15"],
                ["", "Size?", "80 nm"],
            ],
        ):
            for cell, value in zip(row.cells, values):
                cell.text = value
        table.cell(1, 0).merge(table.cell(2, 0))
        out = io.BytesIO()
        doc.save(out)
        _, _, text = unpack(
            dict(
                role="letter", name="table.docx", data=base64.b64encode(out.getvalue())
            )
        )
        rows = [r for r in parse(text, True) if r["reply"]]
        self.assertEqual([r["source"] for r in rows], ["R3", "R3"])
        self.assertEqual(rows[1]["reply"], "Response: 80 nm")


class ResponseLetters(unittest.TestCase):
    def test_dynamic_letter(self):
        import response_letter as rl

        s, _ = prepare(
            [
                file("v1", "A Study\nAuthors: A and B\nParticle size was measured."),
                file("decision", "R10:\n3. How?\n3. Where?\nEditor:\n1. Clarify."),
            ]
        )
        s["blocks"][2] = "Particle size was measured by light scattering."
        for task in s["tasks"].values():
            task.update(links=["2"], reason="internal only")
        s["rows"][0]["reply"] = "Author text preserved."
        self.assertEqual(rl.metadata(s)["authors"], "A and B")
        self.assertEqual([x["code"] for x in rl.plan(s)], ["E.1", "R10.3", "R10.3-2"])
        for template in [rl.TEMPLATE, Path("missing-template.docx")]:
            with patch.object(rl, "TEMPLATE", template):
                d = rl.letter(s, audit(s))
                text = "\n".join(p.text for p in d.paragraphs)
                self.assertIn("Author text preserved.", text)
                self.assertIn("by light scattering", text)
                self.assertIn("paragraph 3", text)
                self.assertNotIn("internal only", text)
                self.assertEqual(
                    [t.cell(1, 0).text for t in d.tables],
                    ["1. Clarify.", "3. How?", "3. Where?"],
                )
                self.assertNotIn("[Paste", d._element.xml)
        self.assertFalse(s["rows"][2]["reply"])
