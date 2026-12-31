"use strict";
/* grouping.js — 本地（无 API）中英文相似推荐 + 手工批量归类。
   仅使用 r.topic 字符串标记所属组；不动来源 / 回复 / 子任务等任何已有字段。
   暴露给 desk.js 的全局函数：topicBar()、topicMatches(r)、topicDetail(r)。
   事件全部经 desk.js 的 data-action / data-change 委托，兼容 CSP，无内联事件。 */
let topicFilter = ""; // 当前归类筛选；""=全部，TOPIC_NONE=未归类，其余=组名
const TOPIC_NONE = "__none__";

const topicTrim = (r) => String(r.topic || "").trim();
const topicSnip = (t, n = 48) => {
  t = String(t || "").replace(/\s+/g, " ").trim();
  return t.length > n ? t.slice(0, n) + "…" : t;
};
function topicGroups() {
  const m = new Map();
  for (const r of s.rows) {
    const t = topicTrim(r);
    if (t) m.set(t, (m.get(t) || 0) + 1);
  }
  return [...m.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}
/* 中英文混合分词：英文/数字按词，汉字按二元字组 */
function topicTokens(t) {
  const q = String(t || "").toLowerCase();
  const zh = q.match(/[㐀-䶿一-鿿]/g) || [];
  const en = q.match(/[a-z0-9]{2,}/g) || [];
  const grams = [];
  for (let i = 0; i + 1 < zh.length; i++) grams.push(zh[i] + zh[i + 1]);
  return new Set([...en, ...grams]);
}
function topicSim(a, b) {
  const A = topicTokens(a),
    B = topicTokens(b);
  if (!A.size || !B.size) return { score: 0, jac: 0, inter: 0 };
  let inter = 0;
  for (const x of A) if (B.has(x)) inter++;
  const union = A.size + B.size - inter;
  return { inter, jac: inter / union, score: inter / Math.min(A.size, B.size) };
}
const TOPIC_HIT = (o) => o.inter >= 2 && (o.score >= 0.4 || o.jac >= 0.25);
/* 与 r 最相似的前 n 条（排除同组成员与自身） */
function topicSuggest(r, n = 6) {
  const t = topicTrim(r);
  return s.rows
    .filter((x) => x !== r && (!t || topicTrim(x) !== t))
    .map((x) => ({ x, ...topicSim(r.text, x.text) }))
    .filter(TOPIC_HIT)
    .sort((a, b) => b.score - a.score || b.inter - a.inter)
    .slice(0, n);
}
/* r 最可能属于的现有组（与各组成员平均重叠最高的组） */
function topicBestGroup(r, names) {
  let best = null;
  for (const g of names) {
    const members = s.rows.filter((x) => x !== r && topicTrim(x) === g).slice(0, 8);
    if (!members.length) continue;
    let sum = 0,
      cnt = 0;
    for (const m of members) {
      const o = topicSim(r.text, m.text);
      if (TOPIC_HIT(o)) {
        sum += o.score;
        cnt++;
      }
    }
    if (cnt && (!best || sum / cnt > best.score))
      best = { g, score: sum / cnt };
  }
  return best;
}
/* desk.js 的 render() 过滤条件：topicMatches(r) */
function topicMatches(r) {
  if (!topicFilter) return true;
  const t = topicTrim(r);
  return topicFilter === TOPIC_NONE ? !t : t === topicFilter;
}
/* desk.js 的 aside 开头：筛选入口 + 组管理入口 */
function topicBar() {
  const gs = topicGroups();
  return `<div class="bar topicBar"><b>归类</b>
  ${select(
    [
      ["", "全部意见"],
      [TOPIC_NONE, "未归类 (" + s.rows.filter((r) => !topicTrim(r)).length + ")"],
      ...gs.map(([g, n]) => [g, g + " (" + n + ")"]),
    ],
    topicFilter,
    (k) => {
      topicFilter = k;
      render();
    },
  )}
  ${button("组管理 / 批量归类", topicManager)}${button('AI 辅助归类',()=>auditTopics(comments()))}</div>`;
}
async function auditTopics(rows) {
  if (!rows.length) throw Error('请先录入需要回复的意见');
  const cfg = await api('probe');
  if (!confirm(`向 ${cfg.url} 的 ${cfg.model} 发送 ${rows.length} 条意见原文及现有组名，可能计费。不会发送论文、回复或附件。继续？`)) return;
  const data = rows.map((r,i)=>({i,text:r.text,topic:topicTrim(r)}));
  const message = `逐条审核已录入的意见。按实际修改目标跨审稿人聚类，语义相同可同组，关键词相同但要求不同应分开。优先复用合适的已有组名。指出疑似重复、冲突、多项要求或含义不清，给出中文理由及相关条目序号。不要改写、拆分或合并原文。不确定的组名可留空。每个输入 i 恰好返回一次，格式 {"groups":[{"i":0,"topic":"简短中文组名","reason":"审核理由"}]}。输入如下\n`+JSON.stringify(data);
  const {result}=await api('study',{...cfg,confirmed:true,message});
  let groups;
  try { groups=JSON.parse(result.trim().replace(/^```(?:json)?\s*|\s*```$/gi,'')).groups; } catch {}
  if(!Array.isArray(groups)||groups.length!==rows.length||new Set(groups.map(g=>g?.i)).size!==rows.length||groups.some(g=>!Number.isInteger(g?.i)||!rows[g.i]||typeof g.topic!=='string'||typeof g.reason!=='string'||!g.reason.trim()))
    throw Error('模型结果缺项、重复或格式异常。未改动任何意见，请少选几条重试。');
  groups.sort((a,b)=>a.topic.localeCompare(b.topic));
  popup('AI 归类复核',`<p>只保存勾选项的组名，可先修改。相同组名归到一起。关闭即放弃本轮建议。</p>`+
    groups.map(({i,topic,reason})=>`<div class="task"><b>#${i} · ${esc(tag(rows[i]))} · 当前组 ${esc(data[i].topic||'未归类')}</b><pre>${esc(rows[i].text)}</pre><p>${esc(reason)}</p><label><input type="checkbox" id="useTopic${i}">采用组名</label><input id="aiTopic${i}" value="${esc(topic)}" placeholder="填写组名"></div>`).join('')+
    button('保存勾选的归类',async()=>{
      const next=structuredClone(s), targets=new Map(next.rows.map(r=>[r.id,r]));
      const chosen=groups.filter(g=>$('#useTopic'+g.i).checked);
      if(!chosen.length) throw Error('请勾选要采用的意见');
      for(const {i} of chosen){
        const name=$('#aiTopic'+i).value.trim();
        if(!name||name===TOPIC_NONE)throw Error(`请为 #${i} 填写有效组名`);
        targets.get(rows[i].id).topic=name;
      }
      await api('save',{event:'审核归类 '+chosen.length+' 条',state:next});
      topicFilter='';modal.close();await refresh();
    },'primary'));
}
function topicTarget() {
  const nu = $("#topicNew").value.trim();
  return nu || $("#topicTarget").value;
}
async function topicBatchAssign(clear) {
  const target = clear ? "" : topicTarget();
  if (!clear && !target) throw Error("请先选择目标组或输入新组名");
  const ids = [
    ...modal.querySelectorAll("input[data-topic-pick]:checked"),
  ].map((c) => c.dataset.topicPick);
  if (!ids.length) throw Error("请先勾选条目");
  for (const r of s.rows) if (ids.includes(r.id)) r.topic = target;
  await save(clear ? "批量移出归类组" : "批量归入组 " + target);
}
function topicManager() {
  const gs = topicGroups(),
    names = gs.map(([g]) => g),
    rows = s.rows.filter((r) => r.kind === "comment");
  const pickRows = rows
    .map((r) => {
      const t = topicTrim(r),
        best = names.length && !t ? topicBestGroup(r, names) : null;
      return { r, t, best };
    })
    .sort((a, b) => Number(!!a.t) - Number(!!b.t));
  popup(
    "归类组管理（仅修改 r.topic，不影响来源 / 回复 / 任务）",
    `<h4>现有组（${gs.length}）</h4>
    ${
      gs.length
        ? gs
            .map(
              ([g, n]) => `<div class="bar"><b>${esc(g)}</b><small>${n} 条</small>
    ${button("筛选该组", () => {
      topicFilter = g;
      modal.close();
      render();
    })}
    ${button("重命名", () => {
      const k = prompt("新组名", g);
      if (!k || !k.trim() || k.trim() === g) return;
      const nn = k.trim();
      for (const r of s.rows) if (topicTrim(r) === g) r.topic = nn;
      if (topicFilter === g) topicFilter = nn;
      return save("重命名归类组 " + g);
    })}
    ${button("解散", () => {
      if (!confirm(`解散组「${g}」？成员变为未归类，来源 / 回复 / 任务不受影响。`)) return;
      for (const r of s.rows) if (topicTrim(r) === g) r.topic = "";
      if (topicFilter === g) topicFilter = "";
      return save("解散归类组 " + g);
    }, "danger")}</div>`,
            )
            .join("")
        : "<p>尚无归类组。可在下方输入新组名后勾选条目加入。</p>"
    }
    <h4>批量归类（本地相似推荐，可勾选）</h4>
    <div class="bar">
    <select id="topicTarget">${options([["", "选择目标组…"], ...names.map((g) => [g, g])], "")}</select>
    ${button('AI 审核勾选项',()=>auditTopics(rows.filter((r)=>Array.from(modal.querySelectorAll('[data-topic-pick]:checked')).some(c=>c.dataset.topicPick===r.id))))}
    <input id="topicNew" placeholder="或输入新组名（优先）" style="min-width:10em">
    ${button("按相似推荐勾选", () => {
      const target = topicTarget();
      if (!target) throw Error("请先选择目标组或输入新组名");
      let n = 0;
      for (const c of modal.querySelectorAll("input[data-topic-pick]"))
        if (c.dataset.best === target) {
          c.checked = true;
          n++;
        }
      if (!n) alert("没有可推荐勾选的条目");
    })}
    ${button("全选", () => {
      modal.querySelectorAll("input[data-topic-pick]").forEach((c) => (c.checked = true));
    })}
    ${button("清空勾选", () => {
      modal.querySelectorAll("input[data-topic-pick]").forEach((c) => (c.checked = false));
    })}
    ${button("加入所选组", () => topicBatchAssign(false), "primary")}
    ${button("移出组", () => topicBatchAssign(true))}</div>
    <div style="max-height:38vh;overflow:auto">
    ${pickRows
      .map(
        ({ r, t, best }) => `<label style="display:block;margin:2px 0"><input type="checkbox" data-topic-pick="${r.id}" data-best="${esc(best ? best.g : "")}">
    <small>${esc(tag(r))}${t ? " · " + esc(t) : " · 未归类"}${best ? " · 推荐→" + esc(best.g) : ""}</small>
    ${esc(topicSnip(r.text) || "（无意见内容）")}</label>`,
      )
      .join("") || "<p>暂无意见条目</p>"}
    </div>`,
  );
}
/* desk.js 的 detail() 开头：当前意见快捷归类 + 同组跳转 + 相似推荐勾选 */
function topicDetail(r) {
  const t = topicTrim(r),
    gs = topicGroups(),
    mates = t ? s.rows.filter((x) => x !== r && topicTrim(x) === t) : [],
    sug = topicSuggest(r);
  return `<div class="bar topicDetail"><b>归类</b>
  ${select(
    [["", "未归类"], ...gs.map(([g]) => [g, g])],
    t,
    (k) => {
      r.topic = k.trim();
      return save(k.trim() ? "归入组 " + k.trim() : "移出归类组");
    },
  )}
  ${button("新建组并归入…", () => {
    const n = prompt("新组名", "");
    if (n && n.trim()) {
      r.topic = n.trim();
      return save("新建归类组 " + n.trim());
    }
  })}
  ${
    t
      ? button("移出组", () => {
          r.topic = "";
          return save("移出归类组");
        })
      : ""
  }
  ${
    mates.length
      ? `<small>同组 ${mates.length} 条：</small>` +
        mates.map((m) => button(tag(m), () => go(m))).join(" ")
      : `<small>${t ? "组内暂无其他意见" : "未归入任何组"}</small>`
  }</div>
  ${
    sug.length
      ? `<div class="topicSug"><small>本地相似推荐（可勾选，不上传任何内容）：</small>
    ${sug
      .map(
        (o) => `<label style="display:block;margin:2px 0"><input type="checkbox" data-topic-add="${o.x.id}">
    <small>${esc(tag(o.x))} · ${Math.round(o.score * 100)}%</small> ${esc(topicSnip(o.x.text) || "（无意见内容）")}</label>`,
      )
      .join("")}
    ${button("将勾选并入…", () => {
      let target = topicTrim(r);
      const ids = [
        ...document.querySelectorAll("input[data-topic-add]:checked"),
      ].map((c) => c.dataset.topicAdd);
      if (!ids.length) throw Error("请先勾选推荐项");
      if (!target) {
        const n = prompt("这些意见将加入新组，组名：", "");
        if (!n || !n.trim()) return;
        target = n.trim();
      }
      for (const m of s.rows) if (ids.includes(m.id)) m.topic = target;
      r.topic = target;
      return save("相似推荐归类 " + target);
    })}</div>`
      : ""
  }`;
}
