"""Private, per-Windows-user connections. No secrets in project snapshots."""

import ctypes as c
import json, os, threading, re, uuid
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, ProxyHandler
from gateway import NoRedirect, models, messages
from revision import check

FILE = (
    Path(os.environ.get("LOCALAPPDATA", Path.home()))
    / "Draftfolio"
    / "connections.dpapi"
)
lock = threading.RLock()


class Blob(c.Structure):
    _fields_ = [("size", c.c_uint32), ("data", c.c_void_p)]


def crypt(raw, protect):
    check(os.name == "nt", "本地凭据保存需要 Windows")
    buf = c.create_string_buffer(raw)
    src = Blob(len(raw), c.addressof(buf))
    dst = Blob()
    fn = (
        c.windll.crypt32.CryptProtectData
        if protect
        else c.windll.crypt32.CryptUnprotectData
    )
    check(
        fn(c.byref(src), None, None, None, None, 1, c.byref(dst)), "系统凭据加解密失败"
    )
    try:
        return c.string_at(dst.data, dst.size)
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(dst.data))


def read():
    if not FILE.exists():
        return dict(api={}, servers={})
    return json.loads(crypt(FILE.read_bytes(), False))


def write(data):
    FILE.parent.mkdir(exist_ok=True, parents=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_bytes(crypt(json.dumps(data).encode(), True))
    tmp.replace(FILE)


def endpoint(url):
    url = url.strip().rstrip("/")
    u = urlsplit(url)
    check(
        u.hostname
        and u.username is None
        and not u.query
        and not u.fragment
        and not re.search(r"[\s\\]", url)
        and (
            u.scheme == "https"
            or u.scheme == "http"
            and u.hostname in ("localhost", "127.0.0.1", "::1")
        ),
        "请使用 HTTPS 或本机 HTTP 地址",
    )
    return url


def profile(data, p):
    url = endpoint(p["url"])
    if not urlsplit(url).path:
        url += "/v1"
    old = data["api"]
    key = p.get("key", "").strip()
    if not key and url == old.get("url") and not p.get("clear"):
        key = old.get("key", "")
    return dict(url=url, key=key)


def describe(data):
    a = data["api"]
    return dict(
        api={k: v for k, v in a.items() if k != "key"},
        hasKey=bool(a.get("key")),
        servers=[
            dict(name=k, url=v["url"], auth=bool(v.get("headers")))
            for k, v in data["servers"].items()
        ],
    )


def settings(op, p):
    with lock:
        d = read()
        if op == "get":
            return describe(d)
        if op == "save":
            if not p.get("url", "").strip() and not p["enabled"]:
                d["api"] = {}
            else:
                a = profile(d, p)
                entries = []
                for row in p["entries"]:
                    mid = row["id"].strip()
                    check(
                        mid and row["protocol"] in ("chat", "responses", "anthropic"),
                        "请输入模型 ID 和协议",
                    )
                    suffix = row["suffix"].strip()
                    check(
                        not suffix
                        or re.fullmatch(r"/[a-zA-Z0-9_:/.-]+", suffix)
                        and ".." not in suffix
                        and "//" not in suffix,
                        "接口后缀应为 / 开头的路径",
                    )
                    entries.append(
                        dict(
                            id=mid,
                            alias=row["alias"].strip(),
                            protocol=row["protocol"],
                            suffix=suffix,
                        )
                    )
                check(
                    not p["enabled"] or 0 <= p["selected"] < len(entries),
                    "请选择默认模型",
                )
                d["api"] = dict(
                    **a,
                    entries=entries,
                    selected=p["selected"],
                    enabled=bool(p["enabled"]),
                    revision=uuid.uuid4().hex
                )
        elif op == "import":
            servers = p["config"]["mcpServers"]
            check(servers, "缺少 MCP 服务")
            for name, server in servers.items():
                check(
                    name.strip()
                    and server.get("type", "http") in ("http", "streamable-http"),
                    "仅支持 HTTP MCP 服务",
                )
                headers = server.get("headers", {})
                for k, v in headers.items():
                    check(
                        re.fullmatch(r"[\w-]+", k)
                        and k.lower()
                        not in (
                            "host",
                            "content-length",
                            "transfer-encoding",
                            "connection",
                            "accept",
                            "content-type",
                        )
                        and isinstance(v, str)
                        and not re.search(r"[\r\n]", v),
                        "无效请求头",
                    )
                d["servers"][name] = dict(url=endpoint(server["url"]), headers=headers)
        elif op == "remove":
            d["servers"].pop(p["name"], None)
        elif op == "models":
            a = profile(d, p)
        elif op in ("tools", "call"):
            server = d["servers"][p["name"]]
            check(server["url"] == p["url"], "服务地址已变化，请重新打开")
        elif op != "test":
            raise ValueError("未知设置")
        if op in ("save", "import", "remove"):
            write(d)
            return describe(d)
    if op == "models":
        return models(a["url"], a["key"])
    if op == "test":
        check(
            p.get("confirmed") and p.get("revision") == d["api"].get("revision"),
            "请确认已保存的连接",
        )
        result = generate(d["api"], dict(message="仅返回 RD-OK"))
        check(result.strip() == "RD-OK", "未通过回显测试")
        return dict(result="RD-OK")
    return mcp(server, p if op == "call" else None)


def active(a):
    check(a.get("enabled"), "请在首页设置中启用 API 接入")
    return a["entries"][a["selected"]]


def generate(a, p, system_prompt=None, max_tokens=4096, timeout=60):
    m = active(a)
    protocol = m["protocol"]
    seq = messages(p, system_prompt=system_prompt)
    body = dict(model=m["id"])
    headers = {"Content-Type": "application/json"}
    if protocol == "anthropic":
        headers.update({"x-api-key": a["key"], "anthropic-version": "2023-06-01"})
        body.update(system=seq[0]["content"], messages=seq[1:], max_tokens=max_tokens)
        path = "/messages"
    else:
        if a["key"]:
            headers["Authorization"] = "Bearer " + a["key"]
        if protocol == "chat":
            path = "/chat/completions"
            body.update(messages=seq)
        else:
            path = "/responses"
            body.update(input=seq)
    req = Request(a["url"] + (m["suffix"] or path), json.dumps(body).encode(), headers)
    with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=timeout) as res:
        data = json.loads(res.read(4000000))
    if protocol == "chat":
        out = data["choices"][0]
        check(
            out.get("finish_reason") == "stop" and not out["message"].get("refusal"),
            "模型拒绝或输出截断",
        )
        text = out["message"]["content"]
    elif protocol == "responses":
        check(data["status"] == "completed", "模型输出未完成")
        text = "".join(
            c["text"]
            for item in data["output"]
            if item["type"] == "message"
            for c in item["content"]
            if c["type"] == "output_text"
        )
    else:
        check(data["stop_reason"] == "end_turn", "模型输出未完成")
        text = "".join(c["text"] for c in data["content"] if c["type"] == "text")
    check(isinstance(text, str) and text.strip(), "模型回复为空")
    return text


def mcp(server, call=None):
    headers = {
        **server["headers"],
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    opener = build_opener(ProxyHandler({}), NoRedirect())

    def rpc(method, params, jid=None):
        body = dict(jsonrpc="2.0", method=method, params=params)
        if jid is not None:
            body["id"] = jid
        req = Request(server["url"], json.dumps(body).encode(), headers)
        with opener.open(req, timeout=25) as res:
            if method == "initialize" and res.headers.get("Mcp-Session-Id"):
                headers["Mcp-Session-Id"] = res.headers["Mcp-Session-Id"]
            if jid is None:
                return
            if res.headers.get_content_type() == "text/event-stream":
                size = 0
                data = []
                while True:
                    line = res.readline(4000001)
                    size += len(line)
                    check(line and size <= 4000000, "MCP 事件流无有效结果")
                    if line.startswith(b"data:"):
                        data.append(line[5:].strip())
                    if not line.strip() and data:
                        result = json.loads(b"\n".join(data))
                        if result.get("id") == jid:
                            break
                        data = []
            else:
                result = json.loads(res.read(4000000))
            check(
                result.get("id") == jid and "result" in result,
                "MCP 服务返回错误，请核对权限和参数",
            )
            return result["result"]

    hello = rpc(
        "initialize",
        dict(
            protocolVersion="2025-03-26",
            capabilities={},
            clientInfo=dict(name="Draftfolio", version="1.0"),
        ),
        1,
    )
    headers["MCP-Protocol-Version"] = hello["protocolVersion"]
    rpc("notifications/initialized", {})
    if call:
        check(
            call.get("confirmed") and isinstance(call["arguments"], dict),
            "请确认工具参数",
        )
        return rpc(
            "tools/call", dict(name=call["tool"], arguments=call["arguments"]), 2
        )
    result = rpc("tools/list", {}, 2)
    return dict(tools=result["tools"], version=hello["protocolVersion"])
