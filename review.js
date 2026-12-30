"use strict";
// The editor owns a detached draft. Only explicit confirmation creates a version.
function reviewEditor({start,original,mode,locked=[],focusId,add,onSave}) {
  const fresh=mode==="new", protectedIds=new Set(locked);
  const kinds={comment:"具体意见",candidate:"候选意见",overview:"总评",closing:"小结 / 结语",heading:"分组标题",reference:"参考文献",action:"投稿说明",other:"背景 / 其他"};
  const active=r=>["comment","candidate"].includes(r.role);
  const sourceOK=k=>/^[ERO][1-9]\d{0,3}$/.test(k);
  let rows=start.map((r,i)=>({id:fresh?null:r.id,initial:fresh?i:null,
    source:r.source,num:r.num||"",text:r.text,start:r.start,group:r.group,
    severity:r.severity||"未指定",role:r.role||(r.kind==="comment"?"comment":"other")}));
  const dlg=document.createElement("dialog");
  dlg.className="intake";
  dlg.innerHTML=`
   <div class="ri-bar"><b>意见录入与核对</b><span id="ri-stats"></span>
    <button id="ri-undo">撤销</button><button id="ri-draft">存为草稿</button>
    <button id="ri-load">载入草稿</button><input hidden type="file" accept=".json" id="ri-file"></div>
   <div class="ri-grid"><div class="ri-source">
    <small>决定信原文 · 选中文字可添加意见</small>
    <textarea id="ri-raw" aria-label="对照原文" placeholder="可以粘贴原文作参考，或只填右栏。参考文本不替代上传的原件。"></textarea>
    <button id="ri-pick">选区加入一条</button></div>
    <div class="ri-main"><div class="ri-bar ri-tools">
      <input aria-label="新意见来源" id="ri-owner" value="E1" list="ri-choices"><datalist id="ri-choices"></datalist>
      <button class="primary" id="ri-add">＋ 逐条添加</button><button id="ri-e">＋ 编辑</button>
      <button id="ri-r">＋ 审稿人</button><button id="ri-ai" title="使用已配置的 AI 自动合并多行意见、识别来源并过滤署名和客套话">✨ AI 智能归位</button><button id="ri-merge" disabled title="勾选多条卡片后批量合并为一条">合并所选</button><label style="display:inline-flex;align-items:center;gap:4px;margin:0;font-size:13px"><input type="checkbox" id="ri-only" style="width:auto"> 仅看应答</label><select aria-label="筛选来源" id="ri-filter"></select></div>
      <small>原号可留空。Ctrl + Enter 继续同一来源。只有具体意见和候选意见进入回复表，其他段落作为背景保留。</small>
      <div id="ri-cards"></div>
    </div></div>
    <div class="ri-bar"><b id="ri-msg"></b><button id="ri-cancel">取消</button>
    <button class="primary" id="ri-save">${fresh?"确认导入":"保存纠错版本"}</button></div>`;
  document.body.append(dlg);
  const get=k=>dlg.querySelector("#ri-"+k);
  const el=get("raw"),filterEl=get("filter"),who=get("owner");
  el.value=original||"";el.readOnly=!!original;
  let undo=[],dirty=false,saving=false,selected=new Set(),onlyActive=false;
  function syncMergeBtn(){const b=get("merge");b.disabled=selected.size<2;b.textContent=selected.size>1?"合并所选 ("+selected.size+")":"合并所选";}
  function tip(msg,bad=false){get("msg").textContent=msg;get("msg").className=bad?"warn":"";}
  function remember(){dirty=true;undo.push(JSON.stringify(rows));if(undo.length>40)undo.shift();get("undo").disabled=false;}
  function clearFilter(){filterEl.value="";}
  function stats(){
    const ids=[...new Set(rows.map(r=>r.source))],f=filterEl.value,a=rows.filter(active);
    get("stats").textContent="应答 "+a.length+" 条　"+ids.map(k=>k+" · "+a.filter(r=>r.source===k).length).join("　");
    filterEl.replaceChildren(new Option("全部来源",""),...ids.map(k=>new Option(k,k)));
    if(ids.includes(f))filterEl.value=f;
    get("choices").replaceChildren(...[...new Set(["E1","R1","R2","R3","O1",...ids])].filter(sourceOK).map(k=>new Option(k,k)));
    get("undo").disabled=!undo.length;
  }
  function jump(i){
    const item=get("card-"+i);
    if(item){item.scrollIntoView({block:"center"});item.querySelector("textarea").focus({preventScroll:true});}
  }
  function insert(src,text="",i=rows.length){
    src=src.trim().toUpperCase();
    if(!sourceOK(src))return tip("请指定 E1、R1、O1 等来源",true);
    remember();who.value=src;clearFilter();
    if(rows.length===1&&!rows[0].text.trim()&&!rows[0].id&&!rows[0].num){rows=[];i=0;}
    rows.splice(i,0,{source:src,num:"",text,role:"comment",severity:"未指定"});
    draw();jump(i);
  }
  function draw(){
    stats();selected=new Set([...selected].filter(i=>i>=0&&i<rows.length&&!protectedIds.has(rows[i].id)));syncMergeBtn();
    get("cards").replaceChildren();
    rows.forEach((r,i)=>{
      if(filterEl.value&&filterEl.value!==r.source)return;
      if(onlyActive&&!active(r))return;
      const card=document.createElement("div");card.id="ri-card-"+i;
      const protect=protectedIds.has(r.id);
      const paint=()=>card.className="ri-card"+(!active(r)?" note":r.role==="candidate"||!sourceOK(r.source)?" warned":"");
      paint();
      card.innerHTML=`<div class="bar">${protect?"":`<input type="checkbox" class="ri-sel" aria-label="选中合并" style="width:auto" ${selected.has(i)?"checked":""}>`}<b>${i+1}</b>
       <input aria-label="来源" list="ri-choices" maxlength="5">
       <input class="ri-no" aria-label="原号" maxlength="40" placeholder="原号可空">
       <select aria-label="角色">${options(Object.entries(kinds),r.role)}</select>
       <select aria-label="分级">${options(["未指定","Major","Minor"].map(k=>[k,k]),r.severity)}</select>
       <small>${r.start?"L"+esc(r.start):"手录"}${protect?" · 已关联":""}</small></div>
       <textarea aria-label="意见内容" placeholder="一条意见可包含多段原文"></textarea><div class="bar"></div>`;
      const selBox=card.querySelector(".ri-sel");
      if(selBox)selBox.onchange=()=>{if(selBox.checked)selected.add(i);else selected.delete(i);syncMergeBtn();};
      const [src,num,kind,level,body]=card.querySelectorAll("input:not(.ri-sel),select,textarea");
      for(const [e,k] of [[src,"source"],[num,"num"],[kind,"role"],[level,"severity"],[body,"text"]]){
        e.value=r[k];e.onfocus=()=>e.dataset.touched="";
        e.oninput=()=>{
          if(!e.dataset.touched||e.tagName==="SELECT"){remember();e.dataset.touched="y";}
          r[k]=e===src?e.value.trim().toUpperCase():e.value;
          if(e!==body){stats();paint();}
        };
      }
      body.rows=Math.min(9,Math.max(3,Math.ceil(r.text.length/80)));
      body.onkeydown=e=>{if((e.ctrlKey||e.metaKey)&&e.key==="Enter"){e.preventDefault();insert(r.source,"",i+1);}};
      function btn(label,fn){const b=document.createElement("button");b.textContent=label;b.onclick=fn;card.lastChild.append(b);}
      btn("＋ 下插",()=>insert(r.source,"",i+1));
      for(const d of [-1,1])if(rows[i+d]&&!filterEl.value)btn(d<0?"上移":"下移",()=>{
        remember();[rows[i],rows[i+d]]=[rows[i+d],r];draw();jump(i+d);
      });
      btn("从光标拆开",()=>{
        const k=body.selectionStart;
        if(!r.text.slice(0,k).trim()||!r.text.slice(k).trim())return tip("将光标放到正文分界处",true);
        remember();const tail=r.text.slice(k);r.text=r.text.slice(0,k);
        rows.splice(i+1,0,{source:r.source,num:"",severity:r.severity,role:r.role,text:tail,group:r.group});
        draw();jump(i+1);
      });
      if(i&&!protect&&r.source===rows[i-1].source)btn("合入上一条",()=>{
        if(!confirm("保留上条编号和角色，将本条正文追加至上条？"))return;
        remember();rows[i-1].text+="\n\n"+r.text;rows.splice(i,1);draw();jump(i-1);
      });
      btn("从此处改归属",()=>{
        let dest=prompt("输入目标代号，如 R1。将调整同组中从此处开始的连续同来源段落。",who.value);
        if(!dest)return;dest=dest.trim().toUpperCase();
        if(!sourceOK(dest))return tip("来源格式无效",true);
        let j=i+1;while(j<rows.length&&rows[j].source===r.source&&rows[j].group===r.group)j++;
        if(!confirm("第 "+(i+1)+" 至 "+j+" 条共 "+(j-i)+" 段改归 "+dest+"？"))return;
        remember();for(let k=i;k<j;k++)rows[k].source=dest;
        clearFilter();draw();jump(i);
      });
      if(r.start&&el.value)btn("定位原文",()=>{
        const lines=el.value.split("\n"),a=lines.slice(0,r.start-1).reduce((n,l)=>n+l.length+1,0);
        el.focus();el.setSelectionRange(a,a+(lines[r.start-1]||"").length);
        el.scrollTop=el.scrollHeight*a/el.value.length-50;
      });
      if(!protect)btn("移除",()=>{remember();rows.splice(i,1);draw();});
      get("cards").append(card);
    });
  }
  filterEl.onchange=()=>{if(sourceOK(filterEl.value))who.value=filterEl.value;draw();};
  get("only").onchange=()=>{onlyActive=get("only").checked;draw();};
  get("merge").onclick=()=>{
    const idxs=[...selected].sort((a,b)=>a-b);
    if(idxs.length<2)return;
    if(!confirm("将选中的 "+idxs.length+" 条卡片合并到第 "+(idxs[0]+1)+" 条（保留其来源、编号与角色）？"))return;
    remember();
    const first=rows[idxs[0]];
    first.text=idxs.map(i=>rows[i].text.trim()).filter(Boolean).join("\n\n");
    for(let k=idxs.length-1;k>=1;k--)rows.splice(idxs[k],1);
    selected.clear();draw();jump(idxs[0]);
    tip("已合并 "+idxs.length+" 条卡片。");
  };
  get("add").onclick=()=>insert(who.value);
  for(const prefix of ["E","R"])get(prefix.toLowerCase()).onclick=()=>{
    let n=1;while(rows.some(r=>r.source===prefix+n))n++;insert(prefix+n);
  };
  get("ai").onclick=async()=>{
    if(saving)return;
    if(protectedIds.size){
      return tip("当前列表存在已关联回复或任务的意见，为保护已有进度，AI 全文归位仅适用于新建导入或尚未关联回复的列表。",true);
    }
    const sourceText=el.value.trim()||rows.map(r=>r.text).join("\n\n").trim();
    if(!sourceText)return tip("请先在左侧粘贴或导入决定信原文",true);
    const aiBtn=get("ai");
    try{
      const probe=await api("/api/ai-probe");
      if(!probe.enabled)return tip("请先返回首页右上角「设置」中启用 API 接入，再使用 AI 智能归位。",true);
      if(!confirm("将使用 "+(probe.alias||probe.model)+"（"+probe.url+"）对决定信进行 AI 智能分段与归位（自动合并多行意见、识别审稿人来源并过滤署名/客套话，可随时点击「撤销」恢复）。继续？"))return;
      aiBtn.disabled=true;
      aiBtn.textContent="AI 识别中...";
      tip("正在调用 AI 进行智能分段与归位，请稍候...");
      const res=await api("/api/ai-parse-reviews",{
        text:sourceText,confirmed:true,url:probe.url,model:probe.model,revision:probe.revision
      });
      remember();
      rows=res.rows.map(r=>({
        id:null,initial:null,source:r.source,num:r.num||"",text:r.text,
        start:r.start||0,group:r.group,severity:r.severity||"未指定",role:r.role||"comment"
      }));
      clearFilter();draw();
      const commentCount=rows.filter(active).length,noteCount=rows.length-commentCount;
      tip("AI 已完成归位：识别出 "+commentCount+" 条应答意见、"+noteCount+" 条背景/非意见段落。可继续微调或点击「撤销」恢复。");
    }catch(err){
      tip("AI 归位失败："+err.message,true);
    }finally{
      aiBtn.disabled=false;
      aiBtn.textContent="✨ AI 智能归位";
    }
  };
  get("undo").onclick=()=>{if(undo.length){rows=JSON.parse(undo.pop());clearFilter();draw();}};
  get("pick").onclick=()=>{
    const sel=el.value.slice(el.selectionStart,el.selectionEnd).trim();
    if(!sel)return tip("请在左侧选择原文",true);
    insert(who.value,sel);
  };
  get("draft").onclick=()=>{
    const a=document.createElement("a");a.download="Draftfolio-Reviews.json";
    a.href=URL.createObjectURL(new Blob([JSON.stringify({format:"Draftfolio-02",mode,version:v,raw:el.value,rows})],{type:"application/json"}));
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),20000);
    tip("草稿包含审稿原文，请仅在本地保存。");
  };
  get("file").style.display="none";
  get("load").onclick=()=>get("file").click();
  get("file").onchange=async e=>{
    try{
      const d=JSON.parse(await e.target.files[0].text());
      const earlier=fresh&&d.format==="RD-draft-1"&&!d.project;
      if(!earlier&&(d.format!=="Draftfolio-02"||mode!==d.mode||(!fresh&&v!==d.version)))throw Error("草稿格式、项目或版本不匹配");
      if(!Array.isArray(d.rows)||d.rows.length>5000)throw Error("无效的条目列表");
      const imported=d.rows.map(r=>{
        if(!Object.hasOwn(kinds,r.role)||typeof r.source!=="string"||typeof r.text!=="string")throw Error("条目字段不完整");
        return {...r,id:fresh?null:r.id,initial:earlier?null:r.initial,
           start:earlier?r.line:r.start,num:String(r.num??r.number??""),severity:r.severity||"未指定"};
      });
      if(original&&d.raw!==original)throw Error("当前决定信与草稿不同。请用同一份决定信，或新建项目仅选稿件再载入。");
      if(!confirm("载入草稿并替换当前列表？"))return;
      remember();rows=imported;if(!original)el.value=d.raw||"";
      if(fresh&&!original)rows.forEach(r=>r.initial=null);
      clearFilter();draw();
    }catch(err){tip(err.message,true);}finally{e.target.value="";}
  };
  function leave(){if(!saving&&(!dirty||confirm("放弃尚未确认的更改？")))dlg.close();}
  dlg.oncancel=e=>{e.preventDefault();leave();};dlg.onclose=()=>dlg.remove();
  get("cancel").onclick=leave;
  get("save").onclick=async()=>{
    if(saving)return;
    const invalid=rows.findIndex(r=>!r.text.trim()||(!sourceOK(r.source)&&r.source!=="?"));
    if(invalid!==-1){clearFilter();draw();jump(invalid);return tip("请检查第 "+(invalid+1)+" 条的来源或内容",true);}
    const nums=rows.filter(r=>active(r)&&r.num.trim()).map(r=>r.source+"-"+r.num.trim());
    const warnings=[];
    if(new Set(nums).size!==nums.length)warnings.push("同一来源有重复号，将保留为不同意见。");
    if(rows.some(r=>r.role==="candidate"))warnings.push("候选段落将作为具体意见进入回复表。");
    if(rows.some(r=>r.source==="?"))warnings.push("未知来源需在工作台继续确认。");
    if(warnings.length&&!confirm(warnings.join("\n")+"\n继续保存？"))return;
    saving=true;get("save").disabled=true;
    try{await onSave(rows,original?"":el.value);dlg.close();}catch(err){tip(err.message,true);}
    finally{saving=false;get("save").disabled=false;}
  };
  tip(fresh?"请核对来源、原号和段落角色，也可点击「✨ AI 智能归位」自动整理。":"修改将保存为新版本。已有回复保留，变动项需复核。");
  dlg.showModal();draw();
  if(add)insert(start.find(r=>r.id===focusId&&sourceOK(r.source))?.source||"E1");
  else if(!rows.length)tip("暂未导入意见。可逐条添加，或先创建项目后补录。");
  else if(focusId)jump(rows.findIndex(r=>r.id===focusId));
  else el.focus();
}
