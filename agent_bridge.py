# -*- coding: utf-8 -*-
"""Draftfolio v3 (ReviseDesk 2 / release 0.3.0) 本地外部 AI 助手联动 CLI.

直连运行中的 app_server（默认 http://127.0.0.1:8766）：
- 禁止代理、禁止重定向；
- token 每次从 GET / 的 <meta name="token"> 现取（服务重启即失效，故不缓存）；
- pid 必须由调用方显式指定，不做任何“最新项目”猜测；
- 所有写操作走 /p/<pid>/api/v2/save，携带 baseVersion 做版本校验，
  409 即版本冲突，拒绝盲目重试；
- 只写入约定字段：state["reading"]（精读对照）、row["insight"/"discussion"/"batch"/"queued"]。
  绝不直接改正文（state["blocks"]）或审稿回复（row["reply"]）。

用法见 AGENT_GUIDE.md。仅依赖标准库。
"""

import argparse
import json
import re
import sys
import uuid
from urllib import error, request

HOST = "127.0.0.1"
PORT = 8766
PID_RE = re.compile(r"^[a-f0-9]{32}$")


class Bridge:
    def __init__(self, host, port, token=None):
        self.base = "http://%s:%d" % (host, port)
        self.token = token

        class _NoRedirect(request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                raise RuntimeError("重定向被拒绝：请直连 %s，勿经过代理" % self.base)

        # 空 ProxyHandler = 不走任何代理；NoRedirect = 重定向直接报错
        self.opener = request.build_opener(
            request.ProxyHandler({}), _NoRedirect()
        )

    def _open(self, req):
        try:
            with self.opener.open(req, timeout=30) as r:
                return r.status, r.read()
        except error.HTTPError as e:
            return e.code, e.read()

    def get(self, path):
        status, body = self._open(request.Request(self.base + path))
        if status != 200:
            raise SystemExit("GET %s -> HTTP %s" % (path, status))
        return body

    def post(self, path, payload, use_token=True):
        req = request.Request(
            self.base + path,
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
        )
        req.add_header("Content-Type", "application/json")
        req.add_header("Origin", self.base)  # 服务端校验 Origin == Host
        if use_token:
            if not self.token:
                raise SystemExit("缺少 token")
            req.add_header("X-RD", self.token)
        status, body = self._open(req)
        text = body.decode("utf-8", "replace")
        if status != 200:
            hint = {409: "（版本冲突：请重新 read 后再提交）"}.get(status, "")
            raise SystemExit("POST %s -> HTTP %s%s\n%s" % (path, status, hint, text))
        return json.loads(text)

    # ---- v3 接口 ----

    def health(self):
        return json.loads(self.get("/health"))

    def fetch_token(self):
        m = re.search(
            rb'<meta name="token" content="([0-9a-f]{32,64})"', self.get("/")
        )
        if not m:
            raise SystemExit("GET / 未找到 meta token，服务可能不是 v3")
        self.token = m.group(1).decode()

    def list_projects(self):
        return self.post("/api/list", {})

    def workspace(self, pid):
        return self.post("/p/%s/api/v2/workspace" % pid, {"roundId": 1})

    def save(self, pid, state, base_version, event):
        return self.post(
            "/p/%s/api/v2/save" % pid,
            {
                "roundId": 1,
                "requestId": uuid.uuid4().hex,
                "baseVersion": base_version,
                "state": state,
                "event": event[:100],
            },
        )


def fail(msg):
    raise SystemExit("错误：" + msg)


def check_pid(pid):
    if not PID_RE.match(pid or ""):
        fail("pid 必须是 32 位十六进制字符串（从 list 命令输出获取），收到: %r" % pid)


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        fail("无法读取 JSON %s: %s" % (path, e))


def cmd_token(b, _a):
    print(json.dumps({"token": b.token}, ensure_ascii=False))


def cmd_list(b, _a):
    data = b.list_projects()
    out = [
        {
            "pid": p["pid"],
            "name": p["name"],
            "updated": p["updated"],
            "done": p["done"],
            "total": p["total"],
            "archived": p["archived"],
        }
        for p in data["projects"]
    ]
    print(json.dumps({"root": data["root"], "projects": out}, ensure_ascii=False, indent=2))


def cmd_read(b, a):
    check_pid(a.pid)
    ws = b.workspace(a.pid)
    s = ws["state"]
    blocks = s.get("blocks", [])
    reviews = []
    queue = []
    for i, r in enumerate(s.get("rows", [])):
        item = {
            "i": i,
            "id": r.get("id"),
            "source": r.get("source"),
            "label": r.get("label"),
            "kind": r.get("kind"),
            "text": r.get("text"),
            "queued": bool(r.get("queued")),
            "insight": r.get("insight"),
            "discussion": r.get("discussion"),
            "batch": r.get("batch"),
        }
        reviews.append(item)
        if item["queued"]:
            queue.append(i)
    out = {
        "pid": a.pid,
        "name": ws["name"],
        "version": ws["version"],
        "blocks": {str(i): t for i, t in enumerate(blocks)},
        "reading": s.get("reading", {}),
        "reviews": reviews,
        "queue": queue,
    }
    text = json.dumps(out, ensure_ascii=False, indent=2)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
        print("已写入 %s（version=%s）" % (a.out, ws["version"]))
    else:
        print(text)


def _validate_reading(reading, blocks):
    if not isinstance(reading, dict):
        fail("reading 必须是对象：键为段号字符串（0起），值为 {source, zh}")
    clean = {}
    for k, v in reading.items():
        if not (isinstance(k, str) and k.isdigit()):
            fail("reading 键必须是段号字符串，收到 %r" % k)
        i = int(k)
        if not (0 <= i < len(blocks)):
            fail("段号 %d 越界（共 %d 段）" % (i, len(blocks)))
        if not isinstance(v, dict):
            fail("reading[%s] 必须是对象 {source, zh}" % k)
        src, zh = v.get("source"), v.get("zh")
        if src != blocks[i]:
            fail("reading[%s].source 与当前正文不一致，先重新 read 获取最新版本" % k)
        if not (isinstance(zh, str) and zh.strip()):
            fail("reading[%s].zh 译文为空" % k)
        clean[k] = {"source": src, "zh": zh}
    return clean


def cmd_submit_reading(b, a):
    check_pid(a.pid)
    payload = load_json(a.file)
    reading = payload.get("reading", payload)  # 允许 {"reading": {...}} 或直接 {...}
    ws = b.workspace(a.pid)
    s = ws["state"]
    blocks = s.get("blocks", [])
    s["reading"] = _validate_reading(reading, blocks)
    res = b.save(a.pid, s, ws["version"], "外部精读对照")
    print(json.dumps({"pid": a.pid, "version": res["version"],
                      "reading_blocks": len(s["reading"])}, ensure_ascii=False))


def _validate_batch(batch, blocks, changes_made):
    if not isinstance(batch, dict):
        fail("batch 必须是对象 {changes, reply, note, status}")
    if batch.get("status") != "pending":
        fail("batch.status 必须是 'pending'")
    changes = batch.get("changes")
    if not isinstance(changes, list):
        fail("batch.changes 必须是数组")
    clean_changes = []
    for c in changes:
        if not isinstance(c, dict):
            fail("batch.changes 元素必须是对象")
        blk, before, after = c.get("block"), c.get("before"), c.get("after")
        if not (isinstance(blk, int) and not isinstance(blk, bool)):
            fail("change.block 必须是 0 起整数，收到 %r" % (blk,))
        if not (0 <= blk < len(blocks)):
            fail("change.block %d 越界（共 %d 段）" % (blk, len(blocks)))
        if before != blocks[blk]:
            fail("change.block %d 的 before 与当前正文不一致，先重新 read" % blk)
        if not (isinstance(after, str) and after.strip()):
            fail("change.block %d 的 after 为空" % blk)
        if c.get("decision") != "pending":
            fail("change.decision 必须是 'pending'")
        clean_changes.append({"block": blk, "before": before,
                              "after": after, "decision": "pending"})
        changes_made.add(blk)
    return {
        "changes": clean_changes,
        "reply": str(batch.get("reply", "")),
        "note": str(batch.get("note", "")),
        "status": "pending",
    }


def _validate_insight(insight, blocks):
    if not isinstance(insight, dict):
        fail("insight 必须是对象 {source, zh, suggestion, quotes}")
    quotes = insight.get("quotes", [])
    if not isinstance(quotes, list):
        fail("insight.quotes 必须是数组")
    clean_quotes = []
    for q in quotes:
        if not isinstance(q, dict):
            fail("quotes 元素必须是对象")
        blk, quote = q.get("block"), q.get("quote")
        if not (isinstance(blk, int) and not isinstance(blk, bool)):
            fail("quote.block 必须是 0 起整数，收到 %r" % (blk,))
        if not (0 <= blk < len(blocks)):
            fail("quote.block %d 越界（共 %d 段）" % (blk, len(blocks)))
        if not (isinstance(quote, str) and quote and quote in blocks[blk]):
            fail("quote 必须是第 %d 段的原文片段" % blk)
        clean_quotes.append({"block": blk, "quote": quote})
    for key in ("zh", "suggestion"):
        if not (isinstance(insight.get(key), str) and insight[key].strip()):
            fail("insight.%s 不能为空" % key)
    return {
        "source": str(insight.get("source", "")),
        "zh": insight["zh"],
        "suggestion": insight["suggestion"],
        "quotes": clean_quotes,
    }


def cmd_submit_batch(b, a):
    check_pid(a.pid)
    payload = load_json(a.file)
    ws = b.workspace(a.pid)
    s = ws["state"]
    blocks = s.get("blocks", [])
    rows = s.get("rows", [])
    idx = payload.get("review")
    if isinstance(idx, int) and not isinstance(idx, bool):
        if not (0 <= idx < len(rows)):
            fail("review 序号 %d 越界（共 %d 条）" % (idx, len(rows)))
    elif isinstance(idx, str):
        match = [i for i, r in enumerate(rows) if r.get("id") == idx]
        if not match:
            fail("未找到 review id: %s" % idx)
        idx = match[0]
    else:
        fail("必须提供 review（行序号或行 id）")
    row = rows[idx]

    # 禁止覆盖待审批次
    old_batch = row.get("batch")
    if isinstance(old_batch, dict) and old_batch.get("status") == "pending":
        fail("该审稿意见已有待审批次（status=pending），禁止覆盖；"
             "请先在网页端审定后再提交新批次")

    changes_made = set()
    has_batch = isinstance(payload.get("batch"), dict)
    if has_batch:
        row["batch"] = _validate_batch(payload["batch"], blocks, changes_made)
    if isinstance(payload.get("insight"), dict):
        row["insight"] = _validate_insight(payload["insight"], blocks)
    if isinstance(payload.get("discussion"), str):
        row["discussion"] = payload["discussion"]
    if isinstance(payload.get("queued"), bool):
        row["queued"] = payload["queued"]
    elif has_batch:
        row["queued"] = False  # 提交批次即清除排队标记
    if not (has_batch or payload.get("insight") or payload.get("discussion")):
        fail("文件中没有可提交的内容（batch / insight / discussion）")

    event = payload.get("event") or (
        "外部改稿批次" if has_batch else "外部精读批注"
    )
    res = b.save(a.pid, s, ws["version"], event)
    print(json.dumps({"pid": a.pid, "version": res["version"], "review": idx,
                      "batch_changes": len(changes_made)}, ensure_ascii=False))


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="agent_bridge.py",
        description="Draftfolio v3 本地外部 AI 助手联动 CLI（直连、禁代理、禁重定向）",
    )
    ap.add_argument("--host", default=HOST)
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--token", default=None, help="显式 token（默认自动从 GET / 获取）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("token", help="获取本次服务实例的 token")

    sub.add_parser("list", help="列出项目（显式挑选 pid）")

    p = sub.add_parser("read", help="读取精读输入与改稿队列")
    p.add_argument("--pid", required=True)
    p.add_argument("--out", default=None, help="写出 JSON 文件（默认打印到 stdout）")

    p = sub.add_parser("submit-reading", help="提交精读中文对照 s.reading")
    p.add_argument("--pid", required=True)
    p.add_argument("--file", required=True, help='JSON：{"0": {source, zh}, ...}')

    p = sub.add_parser("submit-batch", help="提交 insight / discussion / 待审改稿批次")
    p.add_argument("--pid", required=True)
    p.add_argument("--file", required=True, help="JSON：{review, insight?, discussion?, batch?}")

    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    b = Bridge(a.host, a.port, a.token)
    info = b.health()
    if info.get("version") != 2 or info.get("release") != "0.3.0":
        fail("服务不是 Draftfolio v3（version=2, release=0.3.0），实际: %s" % info)
    if not b.token:
        b.fetch_token()
    {"token": cmd_token, "list": cmd_list, "read": cmd_read,
     "submit-reading": cmd_submit_reading, "submit-batch": cmd_submit_batch}[a.cmd](b, a)


if __name__ == "__main__":
    main()
