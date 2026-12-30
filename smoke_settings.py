import json, threading, tempfile
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from playwright.sync_api import sync_playwright
import app_server as app, connections as c


class Mock(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, obj):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(obj).encode())

    def do_GET(self):
        assert self.path == "/v1/models"
        assert self.headers["Authorization"] == "Bearer synthetic"
        self.send(dict(data=[dict(id="mock/model")]))

    def do_POST(self):
        obj = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/mcp":
            result = {
                "initialize": dict(protocolVersion="2025-03-26"),
                "notifications/initialized": {},
                "tools/list": dict(tools=[dict(name="dummy")]),
                "tools/call": {"content": [{"type": "text", "text": "local result"}]},
            }[obj["method"]]
            return self.send(dict(id=obj.get("id"), result=result))
        assert (
            self.headers["Authorization"] == "Bearer synthetic"
            or self.headers["x-api-key"] == "synthetic"
        )
        if self.path == "/v1/responses":
            return self.send(
                dict(
                    status="completed",
                    output=[
                        dict(
                            type="message",
                            content=[dict(type="output_text", text="RD-OK")],
                        )
                    ],
                )
            )
        if self.path == "/v1/messages":
            return self.send(
                dict(stop_reason="end_turn", content=[dict(type="text", text="RD-OK")])
            )
        assert self.path == "/v1/chat/completions"
        self.send(
            dict(choices=[dict(finish_reason="stop", message=dict(content="RD-OK"))])
        )


def main():
    with tempfile.TemporaryDirectory() as tmp, patch.object(
        c, "FILE", Path(tmp) / "test.dpapi"
    ), patch.object(app, "DB", Path(tmp) / "db"), sync_playwright() as pw:
        app.init()
        servers = [
            ThreadingHTTPServer(("127.0.0.1", 0), handler)
            for handler in (app.Handler, Mock)
        ]
        for srv in servers:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        url, endpoint = ["http://127.0.0.1:" + str(s.server_port) for s in servers]
        b = pw.chromium.launch(channel="msedge")
        page = b.new_page()
        page.set_default_timeout(3000)
        page.on("pageerror", lambda e: print(e))
        page.on("dialog", lambda d: (print(d.type, d.message[:35]), d.accept()))
        page.goto(url)

        def click(name):
            page.get_by_role("button", name=name, exact=True).first.click()
            page.wait_for_timeout(140)

        click("设置")
        page.fill("#endpoint", endpoint)
        page.fill("#secret", "synthetic")
        page.check("#enabled")
        click("获取模型列表")
        click("添加所选模型")
        click("保存设置")
        assert page.input_value("#secret") == ""
        assert b"synthetic" not in c.FILE.read_bytes()
        assert "synthetic" not in str(c.settings("get", {}))
        for protocol in ["responses", "anthropic", "chat"]:
            page.select_option("[name=protocol]", protocol)
            click("保存设置")
            click("测试已保存模型")
            assert "RD-OK" in page.inner_text("#feedback")
        click("MCP 服务")
        page.fill(
            "#mcpJson",
            json.dumps(
                dict(mcpServers=dict(mock=dict(type="http", url=endpoint + "/mcp")))
            ),
        )
        click("保存 MCP 配置")
        click("连接并查看工具")
        click("预览并调用")
        assert "local result" in page.inner_text("#output")
        click("关闭")
        click("载入 PDI 演示材料")
        click("确认导入")
        click("AI 提议")
        page.fill("#instruction", "只改措辞")
        click("确认并发送")
        assert page.input_value("#candidate") == "RD-OK"
        b.close()
        for srv in servers:
            srv.shutdown()
            srv.server_close()
        print("PASS")


if __name__ == "__main__":
    main()
