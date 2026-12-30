"""Run a copy of the EXE in an isolated folder with synthetic data."""

import hashlib, json, shutil, subprocess, tempfile, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright


def exercise(tmp, pw):
    exe = tmp / "Draftfolio.exe"
    shutil.copy2("Draftfolio.exe", exe)
    instance = hashlib.sha256(str(tmp).lower().encode()).hexdigest()[:20]
    proc = subprocess.Popen(
        [exe, "--no-browser"], cwd=tmp, creationflags=subprocess.CREATE_NO_WINDOW
    )
    browser = pw.chromium.launch(channel="msedge")
    page = browser.new_page()
    page.set_default_timeout(3500)

    def click(name):
        page.get_by_role("button", name=name, exact=True).first.click()
        page.wait_for_timeout(200)

    page.on("dialog", lambda d: d.accept())
    page.on("pageerror", lambda e: print(e))
    try:
        for _ in range(25):
            for port in range(8766, 8786):
                try:
                    url = "http://127.0.0.1:" + str(port)
                    with urllib.request.urlopen(url + "/health", timeout=0.2) as f:
                        if json.load(f).get("instance") == instance:
                            break
                except (OSError, ValueError):
                    pass
            else:
                time.sleep(0.2)
                continue
            break
        else:
            raise RuntimeError("EXE startup failed")
        page.goto(url)
        click("设置")
        click("工作目录")
        base = tmp / "论文 工作区"
        page.fill("#projectRoot", str(base))
        click("保存默认目录")
        click("新建项目")
        assert page.input_value("#projectRoot") == str(base)
        page.fill("#name", "测试论文")
        special = tmp / "自选位置"
        page.fill("#projectRoot", str(special))
        page.locator("#v1").set_input_files("samples/v1.docx")
        page.locator("#decision").set_input_files("samples/decision.docx")
        click("预览并核对来源 →")
        click("确认导入")
        folder = next(special.iterdir())
        assert len(list((folder / "Originals").iterdir())) == 2
        click("编辑 P1")
        page.fill("#draft", "Test revision")
        click("保存")
        assert "Test revision" in (folder / "Working/manuscript.txt").read_text(
            "utf-8-sig"
        )
        click("审稿回信")
        click("下载 Word 回信")
        click("关闭")
        click("核查与导出")
        click("下载四份 Word 与内部核查表")
        click("关闭")
        click("工作目录")
        page.get_by_text("更换项目位置", exact=True).click()
        page.fill("#projectRoot", str(base))
        click("保存新位置")
        target = next(base.iterdir())
        assert len(list(target.glob("Exports/*/*.docx"))) == 5
        assert (target / "History/v000002.json").exists()
        assert folder.exists()
        click("关闭")
        click("项目")
        click("载入 PDI 演示材料")
        click("确认导入")
        assert len(list(base.iterdir())) == 2
        print(
            "PASS: startup, root, override, edits, history, letter, ZIP, relocation, isolation"
        )
    finally:
        if page.url.startswith("http://127.0.0.1:"):
            page.evaluate(
                """async()=>fetch('/api/quit',{method:'POST',headers:{'X-RD':document.querySelector('meta[name=token]').content},body:'{}'})"""
            )
        browser.close()
        proc.wait(timeout=8)
        assert proc.returncode == 0


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        exercise(Path(folder), pw)
