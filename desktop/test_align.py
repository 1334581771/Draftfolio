"""Exercise three-source matching and reading against a synthetic project."""
import json, os, tempfile, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
from test_study import root

def simulate(cfg,p,**kwargs):
    prompt,raw=p['message'].split('\n',1)
    data=json.loads(raw)
    if '三稿核查' in prompt:
        assert data['review']['source']=='R1'
        return json.dumps(dict(letters=[next(l['i'] for l in data['letters'] if l['source']=='R1')],blocks=[999 if simulate.invalid else 1],note='PDI 已报告'))
    return json.dumps(dict(items=[dict(i=x['i'],zh='译文'+str(x['i']),note='核对数字') for x in data]))

with tempfile.TemporaryDirectory(dir=root.parent) as tmp,sync_playwright() as pw:
    os.environ['DRAFTFOLIO_HOME']=tmp
    import app_server as app
    app.connections.read=lambda:dict(api=dict(enabled=True,url='http://localhost',entries=[dict(id='test',alias='test')],selected=0,revision='test'))
    app.connections.generate=simulate
    app.init()
    with app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        b=pw.chromium.launch(channel='msedge');page=b.new_page();page.set_default_timeout(6000)
        errors=[]
        def dialog(d):
            if d.type=='alert':errors.append(d.message)
            d.accept()
        page.on('dialog',dialog);page.on('pageerror',lambda e:errors.append(str(e)))
        def click(name):
            page.get_by_role('button',name=name,exact=True).first.click()
            for _ in range(100):
                if not page.evaluate('pending'):return
                page.wait_for_timeout(60)
            raise RuntimeError(name)
        try:
            page.goto(f'http://127.0.0.1:{server.server_port}')
            click('载入 PDI 演示材料');click('确认导入');page.wait_for_selector('#desk')
            page.evaluate("go(comments().find(x=>x.source==='R1'))")
            click('三稿对照');simulate.invalid=True
            before=page.evaluate('v');click('AI 匹配并核查本条')
            assert errors.pop()=='模型返回未知编号，未保存' and page.evaluate('v')==before
            simulate.invalid=False;click('AI 匹配并核查本条')
            assert page.locator('[data-map]:checked').count()==2 and page.evaluate('v')==before
            click('保存三稿关联');page.reload();page.wait_for_selector('#desk')
            assert page.evaluate("comments().some(r=>r.source==='R1' && assignedTo(r).length===1 && r.alignment.blocks[0]===1 && !r.reply && !r.approved)")
            for name in ['决定信','已有回复信','已改稿 V1']:
                click('三稿对照');click('精读'+name);click('精读未完成段落')
                assert '核对数字' in page.locator('dialog[open]').inner_text()
                click('关闭')
            page.reload();page.wait_for_selector('#desk');assert page.evaluate('Object.keys(s.sourceReading).length')==3
            assert not errors,errors
            print('PASS match, invalid index, approval, persistence, reading all 3')
        finally:
            print(errors);b.close();server.shutdown();app.cancel_shutdown_timer()
