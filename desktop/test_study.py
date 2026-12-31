"""Offline browser regression with synthetic reviewer input and a simulated model."""
import json, os, sys, threading, tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))

def generate(a,p,**kwargs):
    msg=p['message']
    if '"groups"' in msg:
        records=json.loads(msg.split('\n',1)[1])
        assert all(set(x)=={'i','text','topic'} for x in records)
        return json.dumps(dict(groups=[dict(i=x['i'],topic='证据',reason='相同修改目标') for x in reversed(records)]))
    if 'translations' in msg:
        return json.dumps(dict(translations=['测试译文']))
    if 'changes' in msg:
        return json.dumps(dict(changes=[dict(block=0,after='New evidence.')],reply='Thank you.',note='修改说明'))
    return json.dumps(dict(zh='概括',suggestion='建议',quotes=[dict(block=0,quote='evidence')]))

def check_ui(pw,url):
    browser=pw.chromium.launch(channel='msedge')
    page=browser.new_page()
    page.set_default_timeout(5500)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    def dialog(d):
        if d.type=='alert': errors.append(d.message)
        d.accept()
    page.on('dialog',dialog)
    def until(expr,timeout=12):
        for _ in range(int(timeout*10)):
            if page.evaluate(expr): return
            page.wait_for_timeout(100)
        raise TimeoutError(expr)
    def click(text):
        page.get_by_role('button',name=text,exact=True).first.click()
    try:
        page.goto(url)
        click('新建项目')
        page.locator('#v1').set_input_files(dict(name='demo.txt',mimeType='text/plain',buffer=b'Old evidence.'))
        click('逐条录入')
        page.locator('.ri-card textarea').first.fill('Please add evidence')
        page.locator('#ri-owner').fill('R2')
        page.locator('#ri-add').click()
        page.locator('.ri-card textarea').last.fill('Please add more evidence')
        page.locator('#ri-save').click()
        page.wait_for_selector('#desk')
        before=page.evaluate('comments()');assert len(before)==2
        click('AI 辅助归类');page.check('#useTopic0');page.fill('#aiTopic0','补充证据');click('保存勾选的归类');until('!pending')
        assert page.evaluate('comments()')==[dict(before[0],topic='补充证据'),before[1]]
        click('组管理 / 批量归类');page.select_option('#topicTarget','补充证据');click('按相似推荐勾选')
        assert page.locator('[data-topic-pick]:checked').count()==1
        click('AI 审核勾选项');page.wait_for_selector('#useTopic0');click('关闭')
        click('组管理 / 批量归类');page.select_option('#topicTarget','补充证据');click('按相似推荐勾选');click('加入所选组');until('!pending')
        assert page.evaluate('comments()')==[dict(r,topic='补充证据') for r in before]
        print('PASS grouping, selective approval, manual edit, local matching, cancel')
        click('精读');click('全文精读 · 继续未完成部分')
        page.wait_for_selector('.para mark')
        assert '测试译文' in page.locator('.para').first.inner_text()
        other=browser.new_page();other.goto(page.url);other.wait_for_selector('#desk')
        other.get_by_role('button',name='编辑 P1',exact=True).click()
        other.fill('#draft','unsaved')
        click('+ 待改');until('!pending')
        page.evaluate('go(comments()[1])')
        click('+ 待改');until('!pending')
        click('待改 2');click('生成待审改稿')
        page.wait_for_selector('text=审阅改稿')
        other.wait_for_timeout(1800)
        assert other.input_value('#draft')=='unsaved'
        other.get_by_role('button',name='关闭',exact=True).click()
        other.wait_for_selector('text=审阅改稿',timeout=6000)
        assert page.evaluate('s.blocks[0]')=='Old evidence.'
        click('审阅改稿');page.check('#take0');page.check('#replyTake');click('确认选择并归档')
        until("s.blocks[0]==='New evidence.' && row.reply==='Thank you.'")
        click('差异');page.wait_for_selector('.para del');page.wait_for_selector('.para ins')
        page.evaluate('go(comments()[0])');click('审阅改稿')
        assert page.locator('#take0').count()==0
        click('关闭')
        from agent_bridge import Bridge
        b=Bridge('127.0.0.1',int(url.split(':')[-1]));b.fetch_token()
        pid=page.evaluate('pid');ws=b.workspace(pid)
        ws['state']['rows'][0]['discussion']='bridge note'
        b.save(pid,ws['state'],ws['version'],'bridge test')
        try:b.save(pid,ws['state'],ws['version'],'stale')
        except SystemExit as e:assert '409' in str(e)
        else:raise AssertionError('stale write accepted')
        until("row.discussion==='bridge note'")
        assert not errors,errors
        print('PASS manual entry, translation, quote, queue, draft safety, sync, approval, diff')
    finally:
        if errors:print(errors)
        browser.close()

if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir=root.parent) as tmp, sync_playwright() as pw:
        os.environ['DRAFTFOLIO_HOME']=tmp
        import app_server as app
        app.connections.read=lambda:dict(api=dict(enabled=True,url='http://localhost',entries=[dict(id='demo',alias='demo')],selected=0,revision='demo'))
        app.connections.generate=generate
        app.init()
        with app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler) as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:check_ui(pw,'http://127.0.0.1:'+str(server.server_port))
            finally:server.shutdown();app.cancel_shutdown_timer()
