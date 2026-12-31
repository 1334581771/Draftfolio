"use strict";
let syncBlocked=false, showZh=true, checking=false, synced='';
setInterval(async()=>{
  const busy=()=>pending || modal.open || syncBlocked || document.querySelector('dialog[open],textarea:focus,input:focus,select:focus') || !window.getSelection().isCollapsed;
  if(!pid || !s || checking || busy()) return;
  checking=true;
  try {
    const next=await api('version');
    if(next.version>v && !busy()) {
      const old=v, data=await api('workspace');
      if(v!==old || busy()) return;
      synced='已同步 v'+data.version;
      await refresh(data);
    }
  } catch { const label=$('#syncLabel'); if(label) label.textContent='同步中断，正在重试'; }
  finally {checking=false;}
},1500);
function wordDiff(a,b){
  const tokens=x=>x.match(/[\p{Script=Han}]|[a-zA-Z0-9]+|\s+|./gu)||[];
  const x=tokens(a), y=tokens(b), n=x.length,m=y.length;
  if((n+1)*(m+1)>1500000) return `<del>${esc(a)}</del><ins>${esc(b)}</ins>`;
  const l=new Uint32Array((n+1)*(m+1));
  for(let i=n-1;i>=0;i--) for(let j=m-1;j>=0;j--){
    const k=i*(m+1)+j;
    l[k]=x[i]===y[j]?1+l[k+m+2]:Math.max(l[k+1],l[k+m+1]);
  }
  let out='',i=0,j=0;
  while(i<n || j<m){
    const k=i*(m+1)+j;
    if(i<n && x[i]===y[j]){out+=esc(x[i++]);j++;}
    else if(i<n && (j===m || l[k+m+1]>=l[k+1])) out+=`<del>${esc(x[i++])}</del>`;
    else out+=`<ins>${esc(y[j++])}</ins>`;
  }
  return out;
}
function bilingual(i,w){
  let out=esc(w);
  const t=s.reading?.[i], info=row?.insight;
  if(info && info.source===row.text){
    let pos=0; out='';
    const spans=info.quotes.filter(q=>q.block===i && q.quote).map(q=>[w.indexOf(q.quote),q.quote]).sort((a,b)=>a[0]-b[0]);
    for(const [start,q] of spans) if(start>=pos){out+=esc(w.slice(pos,start))+'<mark>'+esc(q)+'</mark>';pos=start+q.length;}
    out+=esc(w.slice(pos));
  }
  if(showZh && t) out+=`<div style="color:#186561;border-left:3px solid #81c6ba;padding-left:12px;margin-top:8px">${t.source===w?esc(t.zh):'正文已变更，请重新精读或校对译文'}</div>`;
  return out;
}
const waiting=r=>r.batch?.status==='pending';
function studyBar(){
  return button('精读',studyPanel,'primary')+button(showZh?'隐藏译文':'显示译文',()=>{showZh=!showZh;view='工作稿';render();})+
    button('待改 '+comments().filter(r=>r.queued).length,queuePanel)+button('待审 '+comments().filter(waiting).length,()=>batchList(false))+
    `<small id="syncLabel">${esc(synced||'同步开启')}</small>`;
}
function studyDetail(r){
  if(r.kind!=='comment') return '';
  const info=r.insight;
  let text='';
  if(info && info.source===r.text) text=`<div class="task"><b>中文概括</b><pre>${esc(info.zh)}</pre><b>修改建议</b><pre>${esc(info.suggestion)}</pre>${info.quotes.map(q=>button('定位 P'+(q.block+1),()=>{block=q.block;view='工作稿';render();$('#p'+block)?.scrollIntoView({block:'center'});})).join('')}</div>`;
  return text+'<div class="bar">'+(waiting(r)?button('审阅改稿',()=>reviewBatch(r),'primary'):button(r.queued?'移出待改':'+ 待改',()=>change(r,'queued',!r.queued)))+button('讨论',()=>edit('改稿讨论 · '+tag(r),r.discussion||'',x=>change(r,'discussion',x)))+button('精读本条',()=>studyPanel(r))+'</div>';
}
function studyPanel(target){
  const missing=s.blocks.map((w,i)=>i).filter(i=>s.reading?.[i]?.source!==s.blocks[i]);
  const rows=target?[target]:comments().filter(r=>r.insight?.source!==r.text);
  popup('双语精读',`<p>工作稿 P${block+1} · ${missing.length} 段待翻译 · ${rows.length} 条意见待精读</p><div class="bar">`+
    button('编辑本段译文',()=>edit('校对译文 P'+(block+1),s.reading?.[block]?.zh||'',zh=>{
      (s.reading??={})[block]={source:s.blocks[block],zh};showZh=true;view='工作稿';return save('校对译文');}))+
    button('翻译本段',()=>study([block],[],[]))+
    (rows.length?button(target?'精读当前意见':'精读全部未处理意见',()=>study([],rows,[])):'')+
    (!target && missing.length?button('全文精读 · 继续未完成部分',()=>study(missing,rows,[]),'primary'):'')+
    '</div><p>翻译只发送所选段落。精读意见会同时发送相关正文片段，用于定位原句。每批保存，可中途停止。译文仅供对照，不进入投稿稿件。</p>');
}
function queuePanel(){
  const list=comments().filter(r=>r.queued&&!waiting(r));
  popup('待改队列',`<p>在右侧逐条点「+ 待改」，用「讨论」补充要求。优先使用任务绑定段落和精读定位，均无时使用当前段落。</p>`+
    list.map(r=>`<div class="task"><b>${esc(tag(r))} · ${contextFor(r,true).map(x=>'P'+(x.block+1)).join(', ')}</b><pre>${esc(r.text)}\n${esc(r.discussion)}</pre>${button('移出',()=>change(r,'queued',false))}</div>`).join('')+
    (list.length?button('生成待审改稿',()=>study([],[],list),'primary'):'')+`<p>外部助手联动 · 项目 ID ${esc(pid)} · 端口 ${location.port}</p>`);
}
function contextFor(r,revise){
  const bound=new Set(r.requirements.flatMap(q=>s.tasks[q.task].links).filter(k=>/^\d+$/.test(k)).map(Number));
  if(r.insight?.source===r.text) for(const q of r.insight.quotes) bound.add(q.block);
  if(revise && !bound.size) bound.add(block);
  const terms=new Set(r.text.toLowerCase().match(/[a-z0-9]{3,}|[\p{Script=Han}]/gu)||[]);
  const all=s.blocks.map((text,block)=>({block,text}));
  if(revise) return all.filter(x=>bound.has(x.block));
  const score=x=>bound.has(x.block)?Infinity:[...terms].filter(w=>x.text.toLowerCase().includes(w)).length;
  return all.map(x=>[score(x),x]).sort((a,b)=>b[0]-a[0]).slice(0,12).map(x=>x[1]);
}
function nonempty(x){if(typeof x!=='string'||!x.trim()) throw Error('模型返回内容不完整');return x.trim();}
async function study(indices,rows,queue){
  const config=await api('probe');
  if(!confirm(`将向 ${config.url} 的 ${config.model} 发送 ${indices.length} 段翻译材料、${rows.length} 条意见及每条最多 12 段相关正文、${queue.length} 条待改意见及其讨论和对应段落。可能产生费用，请核对隐私。继续？`))return;
  const jobs=[];
  for(let i=0;i<indices.length;i+=4) jobs.push({ids:indices.slice(i,i+4)});
  for(const r of rows) jobs.push({r});
  for(const r of queue) jobs.push({r,revise:true});
  popup('精读与改稿','<p id="progress"></p><button id="stopStudy">当前批次完成后停止</button>');
  let stop=false;
  $('#stopStudy').onclick=()=>{stop=true;$('#stopStudy').disabled=true;};
  modal.querySelector('button').disabled=true;
  const prevent=e=>e.preventDefault();modal.addEventListener('cancel',prevent);
  try{
    for(const [n,{ids,r,revise}] of jobs.entries()){
      if(stop)break;
      $('#progress').textContent=`正在处理 ${n+1} / ${jobs.length}`;
      const blocks=ids?ids.map(block=>({block,text:s.blocks[block]})):contextFor(r,revise);
      const instruction=ids?'逐段译为中文，保留数字、单位和术语。按输入顺序返回 {"translations":["译文"]}':revise?
        '按审稿意见和讨论要求精准修订相关英文段落，保留无关文字。缺数据标记[待补]。只列有修改的完整段落，block沿用输入编号。返回 {"changes":[{"block":0,"after":"完整新段"}],"reply":"英文回复草稿","note":"中文说明"}':
        '用中文概括审稿意见并给出建议，精确引用相关英文原句，block沿用输入编号，无匹配则quotes为空数组。返回 {"zh":"概括","suggestion":"建议","quotes":[{"block":0,"quote":"原句"}]}';
      const message=instruction+'\n'+JSON.stringify({blocks,review:r?.text,discussion:revise?r.discussion:undefined});
      const {result}=await api('study',{...config,confirmed:true,message});
      const data=JSON.parse(result.trim().replace(/^```(?:json)?\s*|\s*```$/gi,''));
      const next=structuredClone(s), item=r&&next.rows.find(x=>x.id===r.id);
      if(ids){
        if(data.translations?.length!==ids.length)throw Error('译文段数与原文不符');
        ids.forEach((i,j)=>{(next.reading??={})[i]={source:s.blocks[i],zh:nonempty(data.translations[j])};});
      }else if(revise){
        const seen=new Set();
        const changes=data.changes.map(({block,after})=>{
          if(seen.has(block)||!blocks.some(x=>x.block===block))throw Error('返回的段号重复或超出发送范围');
          seen.add(block);return {block,before:s.blocks[block],after:nonempty(after),decision:'pending'};
        });
        item.batch={changes,reply:nonempty(data.reply),note:nonempty(data.note),status:'pending'};item.queued=false;
      }else{
        const quotes=data.quotes.filter(q=>typeof q.quote==='string'&&q.quote.trim()&&blocks.some(x=>x.block===q.block&&x.text.includes(q.quote))).map(({block,quote})=>({block,quote}));
        item.insight={source:r.text,zh:nonempty(data.zh),suggestion:nonempty(data.suggestion),quotes};
      }
      const saved=await api('save',{state:next,event:revise?'生成待审改稿':'双语精读'});
      v=saved.version;
      // Keep the original row references for subsequent jobs until the final refresh.
      if(ids)s.reading=next.reading;else Object.assign(r,item);
    }
  }finally{modal.removeEventListener('cancel',prevent);modal.close();showZh=true;view='工作稿';await refresh();}
}
function batchList(archive){
  const rows=comments().filter(r=>r.batch && waiting(r)!==archive);
  popup(archive?'已归档改稿':'待审改稿',button(archive?'查看待审':'查看归档',()=>batchList(!archive))+
    (rows.map(r=>`<div class="task">${button(tag(r),()=>reviewBatch(r))} ${esc(r.text)}<pre>${esc(r.batch.note)}</pre></div>`).join('')||'<p>暂无记录</p>')+
    '<small>每条意见展示最近批次。更早记录可在「原件与历史」中恢复。</small>');
}
function reviewBatch(r){
  const b=r.batch;
  const tint=['#6941aa','#1763a1','#08796e','#ac4e12','#ad2560'][s.rows.indexOf(r)%5];
  const changes=b.changes.map((c,i)=>{
    const stale=s.blocks[c.block]!==c.before;
    return `<div class="task" style="border-left:4px solid ${tint}"><b>P${c.block+1}</b><pre>${wordDiff(c.before,c.after)}</pre>`+
      (waiting(r)?(stale?'<b class="warn">正文已变更，此建议不可直接采用</b>':`<label><input type="checkbox" id="take${i}">采用本段修改</label>`):c.decision==='accepted'?'已采用':'已拒绝')+'</div>';
  }).join('');
  const locked=r.approved || (r.conflict && !r.resolution.trim());
  popup('改稿 · '+tag(r),`<blockquote>${esc(r.text)}</blockquote><pre>${esc(b.note)}</pre>${changes}<b>回复草稿</b><pre>${esc(b.reply)}</pre>`+
    (waiting(r)?(locked?'回复已锁定或冲突未处置，请先核对。':b.reply?'<label><input type="checkbox" id="replyTake">用此草稿替换当前回复</label>':'')+
    button('确认选择并归档',async()=>{
      if(!confirm('仅采用勾选项，未勾选项将记为拒绝。请先核对回复与实际修改是否相符。'))return;
      const next=structuredClone(s), item=next.rows.find(x=>x.id===r.id);
      item.batch.changes.forEach((c,i)=>{
        const take=$('#take'+i)?.checked;
        if(take && next.blocks[c.block]!==c.before)throw Error('原文已变化，请重新生成');
        if(take)next.blocks[c.block]=c.after;
        c.decision=take?'accepted':'rejected';
      });
      item.batch.replyAccepted=!!$('#replyTake')?.checked;
      if(item.batch.replyAccepted)item.reply=b.reply;
      item.batch.status='archived';
      await api('save',{state:next,event:'审阅改稿 '+tag(r)});modal.close();await refresh();
    },'primary'):(b.replyAccepted?'已采用回复':'未采用回复')));
}
