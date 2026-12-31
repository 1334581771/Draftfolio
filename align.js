"use strict";
const sourceNames={decision:'决定信',letter:'已有回复信',v1:'已改稿 V1'};
const letterText=l=>[l.text,l.reply].filter(Boolean).join('\n');
const assignedTo=r=>s.letter.flatMap((l,i)=>l.assigned===r.id?[i]:[]);
function alignmentDetail(r){
  if(r.kind!=='comment')return '';
  const links=r.alignment?.blocks||[];
  return `<div class="bar">${button('对照回复与已改稿',()=>alignPanel(r))}<small>已关联回复 ${assignedTo(r).length} 条</small>${links.map(i=>button('V1 · P'+(i+1),()=>{block=i;view='导入稿';render();$('#p'+i)?.scrollIntoView({block:'center'});})).join('')}</div>`;
}
function ranked(text,items,getText){
  const terms=topicTokens(text);
  return items.map((x,i)=>{
    const tokens=topicTokens(getText(x));let hits=0;
    for(const t of tokens)if(terms.has(t))hits++;
    return {i,score:hits/Math.sqrt((terms.size||1)*(tokens.size||1))};
  }).sort((a,b)=>b.score-a.score).map(x=>x.i);
}
function candidates(r){
  const current=assignedTo(r);
  const free=s.letter.map((l,i)=>({l,i})).filter(({l})=>!l.assigned&&l.kind==='comment');
  const order=ranked(r.text,free,x=>letterText(x.l));
  const weight=({l})=>Number(l.source===r.source&&r.source!=='?')*2+Number(!!r.num&&l.num===r.num);
  order.sort((a,b)=>weight(free[b])-weight(free[a]));
  const letters=current.concat(order.map(j=>free[j].i));
  const best=letters[0], query=r.text+' '+(best===undefined?'':letterText(s.letter[best]));
  const linked=r.requirements.flatMap(q=>s.tasks[q.task].links).filter(k=>/^\d+$/.test(k)).map(Number);
  const blocks=s.docs.v1?[...new Set([...(r.alignment?.blocks||[]),...linked,...ranked(query,s.base,x=>x)])]:[];
  return {letters,blocks};
}
function alignPanel(r=row,proposal=null){
  const rows=comments();if(!rows.includes(r))r=rows[0];
  const tabs=Object.keys(sourceNames).map(k=>button('精读'+sourceNames[k],()=>sourcePanel(k))).join('');
  if(!r)return popup('三稿对照',tabs+'<p>请先补录决定信意见。</p>');
  const {letters,blocks}=candidates(r), current=assignedTo(r);
  const use=proposal||{letters:current,blocks:r.alignment?.blocks||[]};
  const list=(indices,key,html)=>{
    const order=[...new Set([...use[key],...indices])];
    const entry=i=>`<div class="task"><label><input type="checkbox" data-map="${key}" value="${i}" ${use[key].includes(i)?'checked':''}>${html(i)}</label></div>`;
    const count=Math.max(3,use[key].length);
    return order.slice(0,count).map(entry).join('')+(order.length>count?`<details><summary>展开其余 ${order.length-count} 项</summary>${order.slice(count).map(entry).join('')}</details>`:'');
  };
  const checked=k=>Array.from(modal.querySelectorAll(`[data-map="${k}"]:checked`),c=>Number(c.value));
  const existing=r.alignment;
  const note=proposal?.note||(existing?.source===r.text && JSON.stringify(current)===JSON.stringify(existing.letters)?existing.note:'');
  popup('三稿对照 · '+tag(r),`<div class="bar">${tabs}</div><p>按决定信逐条核对。切换意见前请保存勾选。V1 为导入时的已改稿。</p>
    ${select(rows.map(x=>[x.id,`${tag(x)} · ${topicSnip(x.text,40)}`]),r.id,id=>alignPanel(rows.find(x=>x.id===id)))}
    <h4>决定信 · ${esc(tag(r))} ${r.start?'L'+r.start+'–'+r.end:'手工录入'}</h4><pre>${esc(r.text)}</pre>
    ${button('AI 匹配并核查本条',()=>matchSources(r,letters,blocks,checked),'primary')}
    ${note?`<div class="task"><b>${proposal?'AI 建议 · 尚未保存':'已保存的 AI 核查意见'}</b><pre>${esc(note)}</pre></div>`:''}
    <h4>已有回复信 · 已认领或可选片段</h4>${list(letters,'letters',i=>{const l=s.letter[i];return `${esc(l.source)} · L${l.start}–${l.end} ${current.includes(i)?'已认领':''}<pre>${esc(letterText(l))}</pre>`;})||'暂无可选回复，请查看「已有回复」中的分配。'}
    <h4>已改稿 V1 · 相关段落</h4>${list(blocks,'blocks',i=>`P${i+1}<pre>${esc(s.base[i])}</pre>${s.base[i]!==s.blocks[i]?'<small>当前工作稿已另有修改</small>':''}`)||'项目未导入已改稿 V1。'}
    <p>只保存关联，不自动核对任务或批准回复。取消勾选会解除本条对应关系。</p>
    ${!r.approved&&!r.reply?'<label><input type="checkbox" id="adoptLetter">将所选回复正文填入空白回复草稿</label>':'保留已有回复草稿或已确认回复。'}
    ${button('保存三稿关联',async()=>{
      const ls=checked('letters').sort((a,b)=>a-b), ps=checked('blocks');
      const next=structuredClone(s),target=next.rows.find(x=>x.id===r.id);
      for(const i of current)next.letter[i].assigned='';
      for(const i of ls)next.letter[i].assigned=r.id;
      if($('#adoptLetter')?.checked){
        if(!ls.length||ls.some(i=>!s.letter[i].reply))throw Error('所选片段未识别到回复正文，请取消填入或手工编辑回复');
        target.reply=ls.map(i=>s.letter[i].reply).join('\n');
      }
      const same=(a,b)=>a.length===b.length&&a.every(i=>b.includes(i));
      target.alignment={source:r.text,letters:ls,blocks:ps,note:same(ls,use.letters)&&same(ps,use.blocks)?note:''};
      await api('save',{state:next,event:'三稿关联 '+tag(r)});modal.close();row=r;filter=severity=category=topicFilter='';await refresh();
    },'primary')}`);
}
async function matchSources(r,letters,blocks,checked){
  const cfg=await api('probe');
  const pick=(key,all,n)=>[...new Set([...checked(key),...all.slice(0,n)])];
  const ls=pick('letters',letters,6),ps=pick('blocks',blocks,12);
  if(!confirm(`向 ${cfg.url} 的 ${cfg.model} 发送本条意见、${ls.length} 条回复片段和 ${ps.length} 段 V1 候选原文，可能计费。仅预览建议，保存后生效。继续？`))return;
  const data={review:{source:r.source,num:r.num,text:r.text},letters:ls.map(i=>({i,source:s.letter[i].source,num:s.letter[i].num,text:letterText(s.letter[i])})),blocks:ps.map(i=>({i,text:s.base[i]}))};
  const message='三稿核查。按来源、编号和语义找对应回复及能证明回复陈述的V1段落。不得仅凭同号或关键词认定。找不到则返回空数组，不假设修改已完成。中文说明每个要求是否有回应、证据和差距，指出数字矛盾。只返回 JSON {"letters":[片段i],"blocks":[段落i],"note":"中文核查理由"}，沿用输入i。\n'+JSON.stringify(data);
  const out=await sourceAI(cfg,message);
  for(const [key,ids] of [['letters',ls],['blocks',ps]])if(!Array.isArray(out[key])||out[key].some(i=>!ids.includes(i)))throw Error('模型返回未知编号，未保存');
  alignPanel(r,{letters:out.letters,blocks:out.blocks,note:nonempty(out.note)});
}
async function sourceAI(cfg,message){
  const {result}=await api('study',{...cfg,confirmed:true,message});
  try{return JSON.parse(result.trim().replace(/^```(?:json)?\s*|\s*```$/gi,''));}catch{throw Error('模型返回格式异常，本批未保存');}
}
async function sourcePanel(role){
  const lines=(await api('source-lines'))[role], title=sourceNames[role];
  const ids=lines.map((_,i)=>i).filter(i=>lines[i].trim());
  const saved=s.sourceReading?.[role]||{};
  const missing=ids.filter(i=>saved[i]?.source!==lines[i]);
  popup('精读'+title,`<p>${ids.length} 段 · ${missing.length} 段未完成。译文和解读仅供对照。</p>`+
    button('返回三稿对照',()=>alignPanel())+(missing.length?button('精读未完成段落',()=>readLines(missing),'primary'):'')+
    (ids.map(i=>`<div class="task"><b>${role==='v1'?'P':'L'}${i+1}</b><pre>${esc(lines[i])}</pre>${saved[i]?.source===lines[i]?`<pre style="color:#186561">${esc(saved[i].zh)}</pre><small>${esc(saved[i].note)}</small>`:''}${button('精读此段',()=>readLines([i]))}</div>`).join('')||'未读到文本，请确认已上传对应文件。扫描件需先识别文字。'));
  async function readLines(indices){
    const cfg=await api('probe');
    if(!confirm(`向 ${cfg.url} 的 ${cfg.model} 发送${title}的 ${indices.length} 段原文，可能含姓名和稿号并产生费用。确认已脱敏并继续？`))return;
    let stop=false;
    popup('精读'+title,'<p id="lineProgress"></p><button id="lineStop">本批完成后停止</button>');
    $('#lineStop').onclick=()=>{stop=true;};modal.querySelector('button').disabled=true;
    try{
      for(let j=0;j<indices.length&&!stop&&modal.open;j+=4){
        const batch=indices.slice(j,j+4);
        $('#lineProgress').textContent=`已处理 ${j} / ${indices.length} 段`;
        const message=`对${title}逐段精读，译为中文，保留所有数字单位、引文及语气。简析要求、回应或证据，指出需核实之处。按输入 i 返回 JSON {"items":[{"i":0,"zh":"译文","note":"中文解读"}]}。\n`+JSON.stringify(batch.map(i=>({i,text:lines[i]})));
        const {items}=await sourceAI(cfg,message);
        if(!Array.isArray(items)||items.length!==batch.length)throw Error('返回段数错误，本批未保存');
        const next=structuredClone(s), dest=((next.sourceReading??={})[role]??={});
        for(const i of batch){
          const item=items.find(t=>t.i===i);
          dest[i]={source:lines[i],zh:nonempty(item?.zh),note:nonempty(item?.note)};
          if(role==='v1'&&lines[i]===next.blocks[i]&&!next.reading?.[i]) (next.reading??={})[i]={source:lines[i],zh:dest[i].zh};
        }
        const result=await api('save',{state:next,event:'精读'+title});s=next;v=result.version;
      }
    }finally{const reopen=modal.open;modal.close();await refresh();if(reopen)await sourcePanel(role);}
  }
}
