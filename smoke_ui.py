import tempfile, threading
from pathlib import Path
import app_server as app
from playwright.sync_api import sync_playwright


def main():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        app.DB = Path(tmp) / "test.sqlite"
        app.init()
        server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        b = pw.chromium.launch(channel="msedge")
        page = b.new_page()
        page.set_default_timeout(3500)
        page.on("pageerror", lambda e: print("ERROR", e))

        def dialog(d):
            print(d.message)
            d.accept()

        page.on("dialog", dialog)
        page.goto("http://127.0.0.1:" + str(server.server_port))

        def click(text):
            page.get_by_role("button", name=text, exact=True).first.click()
            page.wait_for_timeout(200)

        click("载入 PDI 演示材料")
        click("确认导入")
        print(page.locator("body").inner_text()[:500])
        click("○ R1-C2 · L4")
        click("共享任务")
        click("确认共享")
        click("○ R2-C4 · L6")
        page.get_by_role("button", name="共享任务").last.click()
        click("确认共享")
        assert "独立任务 4/4" in page.locator("body").inner_text()
        click("○ R1-C2 · L4")
        page.locator("#p1").click()
        click("绑定 P2")
        click("核对完成")
        click("已有回复")
        click("用于 R1-C2 · L4")
        click("确认回复")
        assert "待处理 3/4" in page.locator("body").inner_text()
        click("项目")
        assert page.locator("progress").get_attribute("value") == "25"
        page.screenshot(path=str(Path(tmp) / "home.png"))
        page.locator(".enter").click()
        page.locator("#p1").click()
        click("编辑 P2")
        page.locator("#draft").fill("PDI 0.16")
        click("保存")
        assert "待处理 4/4" in page.locator("body").inner_text()
        click("审稿回信")
        page.locator("#letter-journal").fill("Example Journal")
        click("保存回信信息")
        assert page.input_value("#letter-journal") == "Example Journal"
        with page.expect_download() as letter:
            click("下载 Word 回信")
        from docx import Document

        d = Document(letter.value.path())
        assert len(d.tables) == 4
        assert "Example Journal" in d.paragraphs[3].text
        assert any("0.16" in p.text for p in d.paragraphs)
        click("关闭")
        click("核查与导出")
        with page.expect_download() as dl:
            click("下载四份 Word 与内部核查表")
        assert not dl.value.failure()
        click("关闭")
        click("项目")
        assert page.locator("progress").get_attribute("value") == "0"
        click("编辑项目信息")
        page.locator("#rename").fill("修订测试")
        click("保存")
        page.reload()
        page.get_by_text("修订测试").wait_for()
        click("新建项目")
        page.locator("#name").fill("独立项目")
        page.locator("#v1").set_input_files("samples/v1.docx")
        click("预览并核对来源 →")
        click("确认导入")
        click("项目")
        assert page.locator(".tile").count() == 2
        print("PASS")
        b.close()
        server.shutdown()


if __name__ == "__main__":
    main()
