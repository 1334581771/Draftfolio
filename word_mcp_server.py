"""Local HTTP MCP server bridging Draftfolio with Microsoft Word, WPS Writer, and local DOCX files."""

import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from docx import Document

PROTOCOL_VERSION = "2025-03-26"

TOOLS = [
    {
        "name": "word_get_active_document",
        "description": "获取当前在 Microsoft Word 或 WPS 文字中打开的活动文档信息（文件名、路径、段落数）。",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "word_list_paragraphs",
        "description": "读取活动 Word/WPS 文档或指定 .docx 文件中的非空段落（支持关键词筛选与分页）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string", "description": "可选：本地 .docx 文件绝对路径；留空则读取当前打开的 Word/WPS 文档"},
                "query": {"type": "string", "description": "可选：按关键词筛选段落"},
                "start": {"type": "integer", "description": "起始段落号（从 1 开始，默认 1）"},
                "limit": {"type": "integer", "description": "最多返回段落数（默认 30）"},
            },
        },
    },
    {
        "name": "word_replace_paragraph",
        "description": "替换活动 Word/WPS 文档或指定 .docx 文件中第 index 个非空段落的正文（Word/WPS 模式下可选开启修订模式）。",
        "inputSchema": {
            "type": "object",
            "required": ["index", "new_text"],
            "properties": {
                "file_path": {"type": "string", "description": "可选：本地 .docx 路径；留空则直接修改当前打开的 Word/WPS 文档"},
                "index": {"type": "integer", "description": "非空段落编号（从 1 开始，对应 Draftfolio 中的 P1, P2...）"},
                "new_text": {"type": "string", "description": "替换后的段落正文"},
                "track_changes": {"type": "boolean", "description": "Word/WPS 模式下是否开启修订模式（默认 true）"},
            },
        },
    },
    {
        "name": "word_add_comment",
        "description": "在当前打开的 Word/WPS 文档中，给第 index 个非空段落添加原生批注（Comment）。",
        "inputSchema": {
            "type": "object",
            "required": ["index", "comment"],
            "properties": {
                "index": {"type": "integer", "description": "非空段落编号（从 1 开始）"},
                "comment": {"type": "string", "description": "批注内容"},
            },
        },
    },
    {
        "name": "word_save_document",
        "description": "保存当前在 Microsoft Word 或 WPS 文字中打开的活动文档。",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]


def _get_live_app():
    if os.name != "nt":
        raise RuntimeError("实时控制 Word/WPS 需要在 Windows 下运行（可传入 file_path 直接读写 .docx 文件）")
    try:
        import pythoncom
        import win32com.client
    except ImportError as exc:
        raise RuntimeError("实时控制 Word/WPS 需要先安装 pywin32：pip install pywin32") from exc
    pythoncom.CoInitialize()
    for prog_id in ("Word.Application", "KWPS.Application", "WPS.Application"):
        try:
            app = win32com.client.GetActiveObject(prog_id)
            if app.Documents.Count > 0:
                return app, prog_id
        except Exception:
            continue
    raise RuntimeError("未检测到已打开文档的 Microsoft Word 或 WPS 文字窗口，请先打开论文 .docx 文件")


def _active_nonempty_paragraphs(doc):
    result = []
    for p in doc.Paragraphs:
        text = (p.Range.Text or "").rstrip("\r\x07\n")
        if text.strip():
            result.append((p, text))
    return result


def _docx_nonempty_paragraphs(doc):
    return [(p, p.text) for p in doc.paragraphs if p.text.strip()]


def call_tool(name, args):
    args = args or {}
    file_path = str(args.get("file_path", "")).strip()

    if name == "word_get_active_document":
        app, prog = _get_live_app()
        doc = app.ActiveDocument
        paras = _active_nonempty_paragraphs(doc)
        return {
            "application": prog,
            "name": doc.Name,
            "full_name": doc.FullName,
            "nonempty_paragraphs": len(paras),
            "track_revisions": bool(doc.TrackRevisions),
        }

    if name == "word_list_paragraphs":
        query = str(args.get("query", "")).strip().lower()
        start = max(1, int(args.get("start", 1)))
        limit = max(1, min(100, int(args.get("limit", 30))))
        if file_path:
            path = Path(file_path).resolve()
            if not path.is_file():
                raise ValueError(f"文件不存在: {path}")
            doc = Document(str(path))
            paras = [(i, t) for i, (_, t) in enumerate(_docx_nonempty_paragraphs(doc), 1)]
            source = str(path)
        else:
            app, prog = _get_live_app()
            doc = app.ActiveDocument
            paras = [(i, t) for i, (_, t) in enumerate(_active_nonempty_paragraphs(doc), 1)]
            source = f"{prog}: {doc.Name}"
        filtered = [(i, t) for i, t in paras if not query or query in t.lower()]
        sliced = [
            {"index": i, "label": f"P{i}", "text": t}
            for i, t in filtered
            if i >= start
        ][:limit]
        return {"source": source, "total_nonempty": len(paras), "matched": len(filtered), "paragraphs": sliced}

    if name == "word_replace_paragraph":
        idx = int(args["index"])
        new_text = str(args["new_text"])
        if file_path:
            path = Path(file_path).resolve()
            if not path.is_file():
                raise ValueError(f"文件不存在: {path}")
            doc = Document(str(path))
            paras = _docx_nonempty_paragraphs(doc)
            if not (1 <= idx <= len(paras)):
                raise ValueError(f"段落号超出范围（共 {len(paras)} 段）")
            para, old_text = paras[idx - 1]
            para.text = new_text
            doc.save(str(path))
            return {"source": str(path), "index": idx, "old_text": old_text, "new_text": new_text, "saved": True}
        app, prog = _get_live_app()
        doc = app.ActiveDocument
        paras = _active_nonempty_paragraphs(doc)
        if not (1 <= idx <= len(paras)):
            raise ValueError(f"段落号超出范围（共 {len(paras)} 段）")
        para, old_text = paras[idx - 1]
        prev_track = bool(doc.TrackRevisions)
        if args.get("track_changes", True):
            doc.TrackRevisions = True
        rng = para.Range
        if rng.End > rng.Start:
            rng.End = rng.End - 1  # Keep paragraph break intact
        rng.Text = new_text
        doc.TrackRevisions = prev_track
        return {
            "application": prog,
            "document": doc.Name,
            "index": idx,
            "old_text": old_text,
            "new_text": new_text,
            "track_changes_used": bool(args.get("track_changes", True)),
        }

    if name == "word_add_comment":
        idx = int(args["index"])
        comment = str(args["comment"]).strip()
        if not comment:
            raise ValueError("批注内容不能为空")
        app, prog = _get_live_app()
        doc = app.ActiveDocument
        paras = _active_nonempty_paragraphs(doc)
        if not (1 <= idx <= len(paras)):
            raise ValueError(f"段落号超出范围（共 {len(paras)} 段）")
        para, _ = paras[idx - 1]
        doc.Comments.Add(Range=para.Range, Text=comment)
        return {"application": prog, "document": doc.Name, "index": idx, "comment_added": comment}

    if name == "word_save_document":
        app, prog = _get_live_app()
        doc = app.ActiveDocument
        doc.Save()
        return {"application": prog, "document": doc.Name, "saved": True}

    raise ValueError(f"未知工具: {name}")


class MCPHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, payload, status=200):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("MCP-Protocol-Version", PROTOCOL_VERSION)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        if self.path.rstrip("/") != "/mcp":
            return self._send({"error": "not found"}, 404)
        length = int(self.headers.get("Content-Length", "0"))
        req = json.loads(self.rfile.read(length))
        method = req.get("method")
        jid = req.get("id")
        if method == "notifications/initialized":
            return self._send({}, 200)
        try:
            if method == "initialize":
                result = {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "Draftfolio-Word-WPS-MCP", "version": "1.0.0"},
                }
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                params = req.get("params") or {}
                out = call_tool(params.get("name"), params.get("arguments") or {})
                result = {
                    "content": [
                        {"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=2)}
                    ]
                }
            else:
                return self._send(
                    {"jsonrpc": "2.0", "id": jid, "error": {"code": -32601, "message": "Method not found"}},
                    200,
                )
            return self._send({"jsonrpc": "2.0", "id": jid, "result": result}, 200)
        except Exception as exc:
            return self._send(
                {"jsonrpc": "2.0", "id": jid, "error": {"code": -32000, "message": str(exc)}},
                200,
            )


def main():
    parser = argparse.ArgumentParser(description="Draftfolio Local Word/WPS MCP Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8790)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), MCPHandler)
    print(f"Draftfolio Word/WPS MCP Server running at http://{args.host}:{args.port}/mcp")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
