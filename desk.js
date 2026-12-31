"use strict";
const $ = (q) => document.querySelector(q),
  shell = $("#shell"),
  modal = $("dialog");
const esc = (x) =>
  String(x ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const id = () => crypto.randomUUID(),
  brand = "<strong>Draftfolio</strong>";
let projectName = "",
  actions = [],
  pid = location.hash.slice(1),
  s,
  v = 0,
  issues,
  historyList,
  row,
  block = 0,
  view = "工作稿",
  filter = "",
  severity = "",
  category = "",
  pending = false;
const button = (label, fn, c = "") =>
  `<button class="${c}" data-action="${actions.push(fn) - 1}">${esc(label)}</button>`;
const options = (pairs, value) =>
  pairs
    .map(
      ([k, n]) =>
        `<option value="${esc(k)}" ${k === value ? "selected" : ""}>${esc(n)}</option>`,
    )
    .join("");
const select = (pairs, value, fn) =>
  `<select data-change="${actions.push(fn) - 1}">${options(pairs, value)}</select>`;
const choice = (list, value, fn) =>
  select(
    list.map((k) => [k, k]),
    value,
    fn,
  );
function popup(title, html) {
  modal.innerHTML = `<div class="bar"><h3 style="margin-right:auto">${esc(title)}</h3>${button("关闭", () => modal.close())}</div>${html}`;
  modal.showModal();
  modal.scrollTop = 0;
}
async function run(fn) {
  if (pending) return;
  pending = true;
  try {
    await fn();
  } catch (e) {
    alert(e.message);
  } finally {
    pending = false;
  }
}
document.addEventListener("click", (e) => {
  const a = e.target.closest("[data-action]");
  if (a) run(actions[a.dataset.action]);
});
document.addEventListener("dblclick", (e) => {
  const pEl = e.target.closest(".para");
  if (pEl && view !== "原稿" && s) {
    block = Number(pEl.id.slice(1));
    render();
    editBlock();
  }
});
document.addEventListener("change", (e) => {
  if (e.target.dataset.change)
    run(() => actions[e.target.dataset.change](e.target.value));
});
async function api(op, data = {}, binary = false) {
  const res = await fetch(op.startsWith("/") ? op : `/p/${pid}/api/v2/${op}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-RD": $("meta[name=token]").content,
    },
    body: JSON.stringify({
      ...data,
      roundId: 1,
      requestId: id(),
      baseVersion: v,
    }),
  });
  if (!res.ok) throw Error(await res.json());
  return binary ? res.blob() : res.json();
}
const clientId = id();
let quitting = false;
fetch("/api/client-open", {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    "X-RD": $("meta[name=token]").content,
  },
  body: JSON.stringify({ clientId }),
}).catch(() => {});
window.addEventListener("pagehide", () => {
  if (quitting) return;
  const token = $("meta[name=token]").content;
  const body = JSON.stringify({ clientId, token });
  try {
    fetch("/api/client-close", {
      method: "POST",
      keepalive: true,
      headers: { "Content-Type": "application/json", "X-RD": token },
      body,
    });
  } catch (_) {}
});
async function quitApp() {
  if (!confirm("确定完全退出 Draftfolio？后台服务将立即停止（请确保所有修改已保存）。"))
    return;
  quitting = true;
  await api("/api/quit");
  if (modal.open) modal.close();
  shell.innerHTML =
    '<main class="hub"><div class="card"><h2>Draftfolio 已完全退出</h2><p>后台服务已停止，您现在可以安全关闭此网页。</p></div></main>';
  setTimeout(() => window.close(), 300);
}
async function download(op, data, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await api(op, data, true));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 20000);
}
const roles = {
  v0: "原稿 V0",
  v1: "已改稿 V1",
  decision: "决定信",
  letter: "已有回复信",
  attachment: "补充材料 / 清稿",
};
function openProject(k) {
  location.hash = k;
  location.reload();
}
let defaultRoot = "",
  showArchived = false;
async function home() {
  const list = await api("/api/list");
  defaultRoot = list.root;
  const archivedCount = list.projects.filter((p) => p.archived).length;
  actions = [];
  shell.innerHTML = `<main class="hub"><div class="heading"><div><h1>Draftfolio <small>v0.3.0</small></h1><p>每次返修都是一个独立项目，稿件、审稿意见和回复保存在本机。</p></div>
 <div class="bar"><input type="search" id="search" placeholder="搜索项目" aria-label="搜索项目">
 ${archivedCount ? button(showArchived ? "隐藏已归档" : "已归档 (" + archivedCount + ")", () => { showArchived = !showArchived; home(); }, showArchived ? "active" : "") : ""}
 ${button("新建项目", createProject, "primary")}<button class="gear" title="设置" aria-label="设置" data-action="${actions.push(showSettings) - 1}"><svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><path d="M10 2h4l.6 2.6 2 .9 2.4-1.2 2.3 3.6-2 2 .1 3.6 2 2-2.4 4-2.6-1-1.9 1L14 22h-4l-.6-2.6-2-.9-2.4 1.2-2.4-4 2-2v-3.4l-2-2L5 4.4l2.5 1.1 2-.9z"/><circle cx="12" cy="12" r="3.3"/></svg></button>${button("完全退出", quitApp, "danger")}</div></div>
 <section id="cards"></section><div class="extras">${button("载入 PDI 演示材料", () => preview(null, true))} ${list.legacy.map((n) => button("从旧版复制 · " + n, () => preview(n))).join("")}</div></main>`;
  const base = actions.length;
  function draw() {
    actions.length = base;
    const term = $("#search").value.trim().toLowerCase();
    const items = list.projects.filter(
      (p) =>
        (showArchived || !p.archived) &&
        [p.name, p.summary, p.file].join(" ").toLowerCase().includes(term),
    );
    $("#cards").innerHTML =
      items
        .map((p) => {
          const percent = p.total ? Math.floor((100 * p.done) / p.total) : 0;
          const date = new Date(p.updated.replace(" ", "T") + "Z")
            .toLocaleDateString("zh-CN")
            .replaceAll("/", ".");
          return `<div class="tile tone${p.color}">
 <button class="enter" data-action="${actions.push(() => openProject(p.pid)) - 1}">
 <span class="tileTitle"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M5 4v16M9 6v14M13 4l5 16M2 20h19"/></svg><b>${esc(p.name)}</b></span>
 <span class="summary">${esc(p.summary || p.file)}</span>
 <span class="stats"><span>${p.total ? `已完成 ${p.done} / ${p.total} 条意见` : "尚无应答意见"}</span>更新于 ${date}</span>
 <span class="meter"><progress value="${percent}" max="100" aria-label="意见完成率"></progress>${percent}%</span></button>
 <button class="more" aria-label="编辑项目信息" title="编辑项目信息" data-action="${actions.push(() => editProject(p)) - 1}">•••</button></div>`;
        })
        .join("") +
      (term
        ? items.length
          ? ""
          : "<p>没有找到匹配的项目</p>"
        : button("新建返修项目", createProject, "addTile"));
  }
  $("#search").oninput = draw;
  draw();
}
function editProject(p) {
  popup(
    "编辑项目信息",
    `<label>项目名称 <input id="rename" maxlength="100" value="${esc(p.name)}"></label><label>项目描述<textarea maxlength="300" id="description">${esc(p.summary)}</textarea></label><div class="bar">${button(
      "保存",
      async () => {
        await api("/api/metadata", {
          pid: p.pid,
          name: $("#rename").value,
          summary: $("#description").value,
        });
        modal.close();
        await home();
      },
      "primary",
    )}${button(p.archived ? "取消归档" : "归档项目", async () => {
      await api("/api/archive", { pid: p.pid, archived: !p.archived });
      modal.close();
      await home();
    })}${button(
      "从列表移除",
      async () => {
        if (!confirm("确定从项目列表移除「" + p.name + "」？\n（本机工作目录里的原件与导出文件不会被删除，仍保留在磁盘上。）"))
          return;
        await api("/api/delete-project", { pid: p.pid });
        modal.close();
        await home();
      },
      "danger",
    )}</div>`,
  );
}
function createProject() {
  shell.innerHTML = `<main class="importer">${button("← 我的项目", home)}<div class="card"><h2>新建返修项目</h2><input id="name" maxlength="100" placeholder="项目名称"><textarea id="description" maxlength="300" placeholder="项目描述（可选）"></textarea>${folderInput(defaultRoot)}<small>至少选择一份稿件（DOCX、TXT、MD；导出时 DOCX 原稿将就地修补以保留图表公式）。决定信与回复信另支持直接导入 PDF；附件支持 PDF、PNG、JPG。</small>
 ${Object.entries(roles)
   .map(
     ([k, n]) =>
       `<label>${n}<input type=file id="${k}" ${k === "attachment" ? "multiple" : ""}></label>`,
   )
   .join("")}
 <textarea id="paste" placeholder="也可在此粘贴决定信（优先使用所选文件）"></textarea><div class="bar">${button("逐条录入",()=>preview(null,false,true))}${button("预览并核对来源 →", () => preview(), "primary")}</div><small>只需稿件即可手动录入。支持改归属、原号、分段和载入草稿。</small></div>
</main>`;
}
async function preview(legacy, demo, manual=false) {
  let files = [];
  async function add(role, file) {
    if (file.size > 24000000) throw Error("单文件限 24 MB");
    let data = await new Promise((resolve, reject) => {
      let reader = new FileReader();
      reader.onload = () => resolve(reader.result.split(",")[1]);
      reader.onerror = reject;
      reader.readAsDataURL(file);
    });
    files.push({ role, name: file.name, data });
  }
  if (demo) {
    for (const [role, text] of Object.entries({
      v0: "Nanoparticles\nTable 1. Size 80 nm",
      v1: "Nanoparticles\nTable 1. Size 80 nm, PDI 0.15",
      decision:
        "Editor:\n1. 请报告 PDI，并单独上传清稿\nReviewer #1:\n2. 请补充 PDI\nReviewer #2:\n4. 请报告粒径分布与 PDI\nReviewer #3:\n1. 请解释血清稳定性",
      letter:
        "Reviewer #1:\nComment 2: 请补充 PDI\nResponse: Table 1 reports a PDI of 0.15.\nReviewer #2:\nComment 4: 请报告粒径分布与 PDI\nResponse: We added Figure 2.",
    }))
      await add(role, new File([text], role + ".txt"));
  } else if (!legacy) {
    for (const k in roles)
      for (const [i, f] of Array.from($("#" + k).files).entries())
        await add(k === "attachment" ? k + i : k, f);
    if (!$("#decision").files.length && $("#paste").value)
      await add("decision", new File([$("#paste").value], "decision.txt"));
  }
  const data = { files, legacy },
    x = await api("/api/preview", data);
  if(!legacy && !demo) {
    return reviewEditor({
      start:manual?[]:x.rows, original:x.decisionText, mode:"new", add:manual,
      onSave:async (records,reviewReference)=>{
        const input={...data,reviewRecords:records,reviewReference,docs:x.docs,
          name:$("#name").value.trim()||files[0].name,location:$("#projectRoot").value.trim(),
          summary:$("#description").value};
        let result=await api("/api/projects",input);
        if(result.duplicate && confirm("有相同材料。新建独立项目？取消则打开已有项目。"))
          result=await api("/api/projects",{...input,separate:true});
        openProject(result.pid);
      }
    });
  }
  popup(
    "核对来源 · " + x.rows.length + " 条记录",
    `<p class="warn">${legacy ? "旧版仅复制段落、修改文本、意见与回复。原库保留历史与附件，来源须重核。" : ""}${x.coverage ? "" : "无决定信，覆盖范围未知。"} 请核对分段及 E1/E2 含义。未知填 ?。Word 仅读取可见文本，修订与复杂对象需人工核对。</p>
 ${Object.entries(x.docs)
   .map(
     ([k, d]) =>
       `<b>${roles[k] || "附件"} · ${esc(d.name)}</b> ${esc(d.objects?.join(" "))}<small>${d.hash}</small>`,
   )
   .join("")}
 <p>${x.blocks.length} 段 · 回复信 ${x.letter.length} 个片段</p>
 ${x.rows.map((r) => `<div class="task"><input class="src" size="5" value="${esc(r.source)}"> ${esc(r.label)} L${r.start}–${r.end}<pre>${esc(r.text)}</pre></div>`).join("")}
 ${button(
   "确认导入",
   async () => {
     const input = {
       location: $("#projectRoot")?.value.trim(),
       summary: $("#description")?.value || "",
       ...data,
       name:
         legacy ||
         (demo ? "PDI · 合成练习" : $("#name").value.trim() || files[0].name),
       docs: x.docs,
       sources: Array.from(document.querySelectorAll(".src"), (a) =>
         a.value.trim(),
       ),
     };
     let result = await api("/api/projects", input);
     if (
       result.duplicate &&
       confirm("已有相同材料。确定新建独立项目？取消将打开已有项目。")
     )
       result = await api("/api/projects", { ...input, separate: true });
     openProject(result.pid);
   },
   "primary",
 )}`,
  );
}
const dependents = (tid) =>
  s.rows.filter((r) => r.requirements.some((q) => q.task === tid));
const comments = () => s.rows.filter((r) => r.kind === "comment");
const tasks = () => [
  ...new Set(comments().flatMap((r) => r.requirements.map((q) => q.task))),
];
const tag = (r) => {
  const group=s.rows.filter(a=>a.source===r.source && a.kind===r.kind);
  const code=r.kind==="note" ? "背景"+(group.indexOf(r)+1) : r.num ? "C"+r.num :
    "U"+(group.filter(a=>!a.num).indexOf(r)+1);
  return r.source+"-"+code+" · "+(r.start?"L"+r.start:"手录");
};
const err = (r) => issues.find(([k]) => k === r.id)?.[1];
async function refresh(snapshot) {
  const data = snapshot || await api("workspace");
  syncBlocked = false;
  projectName = data.name;
  document.title = projectName + " · Draftfolio";
  s = data.state;
  v = data.version;
  issues = data.issues;
  historyList = data.history;
  row =
    s.rows.find((r) => r.id === row?.id) ||
    s.rows.find((r) => r.source === "E1") ||
    s.rows[0];
  render();
}
async function save(event) {
  syncBlocked = true;
  await api("save", { event, state: s });
  modal.close();
  await refresh();
}
function change(obj, key, value) {
  obj[key] = value;
  return save("调整 " + key);
}
function go(r) {
  modal.close();
  row = r;
  render();
  $("aside").scrollTop = 0;
}
function render() {
  const y = $("article")?.scrollTop || 0,
    z = $("aside")?.scrollTop || 0;
  actions = [];
  if (view === "原稿" && block >= s.blocks.length) block = 0;
  const rs = comments(),
    ts = tasks(),
    sources = [...new Set(s.rows.map((r) => r.source))].sort((a, b) =>
      a.localeCompare(b, "en", { numeric: true }),
    );
  const shown = [...s.rows]
    .sort((a, b) => Number(b.source === "E1") - Number(a.source === "E1"))
    .filter(
      (r) =>
        (!filter || filter === r.source || (filter === "pending" && err(r))) &&
        (!severity || severity === r.severity) &&
        (!category || category === r.category) && topicMatches(r),
    );
  shell.innerHTML = `<header>${brand}<span class="projectName">${esc(projectName)}</span> ${button("项目", () => openProject(""))}${button("工作目录", projectFolder)}${button("原件与历史", versions)}${button("已有回复 " + s.letter.filter((l) => !l.assigned).length, inbox)}${button("MCP 工具", () => showServices(false))}${button("审稿回信", responsePanel)}${button("核查与导出", auditPanel)}${button("完全退出", quitApp, "danger")}</header>
 <div id="tools" class="bar">${studyBar()}${button('三稿对照',()=>alignPanel())} 待处理 ${rs.filter(err).length}/${rs.length}　独立任务 ${ts.filter((k) => !s.tasks[k].ok).length}/${ts.length}　未确认回复 ${rs.filter((r) => !r.approved).length}　待备材料 ${ts.filter((k) => s.tasks[k].material && !s.tasks[k].ok).length}　阻断 ${issues.length}
 ${!s.coverage ? '<b class="warn">覆盖未知</b>' : ""}</div>
 <div id="desk"><article><div class="bar sticky">${[
   "工作稿",
   "原稿",
   "导入稿",
   "差异",
 ]
   .map((k) =>
     button(
       k,
       () => {
         view = k;
         render();
       },
       view === k ? "active" : "",
     ),
   )
   .join(
     "",
   )}${view === "原稿" ? "" : button("编辑 P" + (block + 1), editBlock)}</div>
 ${s.original.length ? "" : "<small>缺 V0，仅可比较导入后变化</small>"}
 ${(view === "原稿" ? s.original : s.blocks)
   .map(
     (w, i) =>
       `<div id="p${i}" title="${view === "原稿" ? "" : "双击可直接编辑本段"}" class="para ${i === block ? "selected" : ""}" data-action="${
         actions.push(() => {
           if (view !== "原稿") {
             block = i;
             render();
           }
         }) - 1
       }"><small>P${i + 1} · ${
         view === "原稿"
           ? ""
           : esc(
               rs
                 .filter((r) =>
                   r.requirements.some((q) =>
                     s.tasks[q.task].links.includes(String(i)),
                   ),
                 )
                 .map(tag)
                 .join(" / "),
             )
       }</small>${view === "差异" ? diff(i) : view === "工作稿" ? bilingual(i,w) : esc(view === "导入稿" ? s.base[i] : w)}</div>`,
   )
   .join("")}</article>
 <aside>${topicBar()}<div class="bar">${button("补录意见", ()=>editReviewList(true))}${button("意见纠错",()=>editReviewList(false))}${select(
   [
     ["", "全部来源"],
     ["pending", "未完成"],
     ...sources.map((k) => [
       k,
       k + " (" + rs.filter((r) => r.source === k).length + ")",
     ]),
   ],
   filter,
   (k) => {
     filter = k;
     render();
   },
 )}
 ${select([["", "严重度"], ...severities.map((k) => [k, k])], severity, (k) => {
   severity = k;
   render();
 })}
 ${select([["", "性质"], ...categories.map((k) => [k, k])], category, (k) => {
   category = k;
   render();
 })}</div>
 <div class="bar" style="margin:12px 0">${shown.map((r) => button((err(r) ? "○ " : r.kind === "note" ? "◇ " : "✓ ") + tag(r), () => go(r), r === row ? "active" : "")).join("") || "无匹配条目"}</div><hr>${row && shown.includes(row) ? detail() : "请选择意见"}</aside></div>`;
  $("article").scrollTop = y;
  $("aside").scrollTop = z;
}
const severities = ["未指定", "Major", "Minor"],
  categories = ["科学内容", "格式", "伦理声明", "附件", "投稿操作", "通知"];
function diff(i) {
  const seq = [s.original.filter((x) => x.trim())[i], s.base[i], s.blocks[i]];
  return (
    (s.original.length ? "V0 同序段落（需核对） · " + esc(seq[0]) + "\n" : "") +
    (seq[1] === seq[2]
      ? esc(seq[2])
      : wordDiff(seq[1], seq[2]))
  );
}

function edit(title, text, fn) {
  popup(
    title,
    `<textarea rows="10" id="draft">${esc(text)}</textarea><div class="bar">${button("保存", () => fn($("#draft").value), "primary")}<small>支持 Ctrl + Enter 快捷保存</small></div>`,
  );
  const ta = $("#draft");
  if (ta) {
    ta.focus();
    ta.onkeydown = (e) => {
      if ((e.ctrlKey || e.metaKey) && (e.key === "Enter" || e.key.toLowerCase() === "s")) {
        e.preventDefault();
        run(() => fn(ta.value));
      }
    };
  }
}
function editBlock() {
  edit(
    "工作稿 P" + (block + 1) + " · 关联任务将重新核对",
    s.blocks[block],
    (x) => {
      const zh = $('#parallelZh').value.trim();
      if (!zh && s.reading) delete s.reading[block];
      else if (zh && (zh !== s.reading?.[block]?.zh || $('#verifiedZh').checked))
        (s.reading ??= {})[block] = {source:x, zh};
      return change(s.blocks, block, x);
    },
  );
  $('#draft').insertAdjacentHTML('afterend', `<label>中文对照（可选，仅作阅读参考）<textarea id="parallelZh" rows="5">${esc(s.reading?.[block]?.zh)}</textarea></label><label><input type="checkbox" id="verifiedZh">已核对原译文仍适用于修改后的正文</label>`);
  $('#parallelZh').onkeydown = $('#draft').onkeydown;
}
function detail() {
  const r = row;
  return `<h3>${esc(tag(r))}　${esc(r.label)} ${esc(r.legacy)}</h3><blockquote>${esc(r.text)}</blockquote>${alignmentDetail(r)}${topicDetail(r)}${studyDetail(r)}
 <div class="bar">${button("调整来源", () => {
   const k = prompt("E1、R1、O1 或 ?", r.source);
   if (k && /^([ERO][1-9]\d*|\?)$/.test(k)) return change(r, "source", k);
 })}
 ${choice(severities, r.severity, (x) => change(r, "severity", x))}${choice(categories, r.category, (x) => change(r, "category", x))}
 ${choice(["待确认", "必须", "建议"], r.priority, (x) => change(r, "priority", x))}
 ${button(r.kind === "note" ? "设为意见" : "仅通知 / 无需回复", () => {
   if (r.kind === "note" || confirm("确认仅为通知？此条将不计入应答。"))
     return change(r, "kind", r.kind === "note" ? "comment" : "note");
 })}</div>
 ${
   r.kind === "note"
     ? ""
     : `<p class="warn">${esc(err(r) || "已核对")}</p>
 ${r.requirementsReview?'<p class="warn">原意见已修改，请核对原有证据和子要求，必要时补录。</p>'+button("已核对原有要求",()=>change(r,"requirementsReview",false)):""}
 <div class="bar"><b>子要求与证据</b>${button("新增要求", () => {
   const title = prompt("子要求");
   if (title) {
     const task = id();
     s.tasks[task] = fresh(title);
     r.requirements.push({ id: id(), title, task });
     return save("新增要求");
   }
 })}${button("✨ AI 拆分子要求", aiSplitRequirements)}${button("✨ AI 定位段落", aiLocateBlocks)}
 ${button("冲突与处置", () =>
   popup(
     "记录冲突",
     `<textarea id="conf" placeholder="相反要求及来源">${esc(r.conflict)}</textarea><textarea id="res" placeholder="处置依据">${esc(r.resolution)}</textarea>${button(
       "保存",
       () => {
         r.conflict = $("#conf").value;
         r.resolution = $("#res").value;
         return save("冲突处理");
       },
     )}`,
   ),
 )}</div>
 ${r.requirements.map(taskCard).join("")}
 <h3>逐条回复 · ${r.approved ? "已确认" : r.reply ? "待核对" : "缺失"}</h3>
 <blockquote>${esc(r.reply || "尚无回复")}</blockquote>
 <div class="bar">${button(r.approved ? "解锁复核" : "编辑回复", () => (r.approved ? change(r, "approved", false) : edit("编辑独立回复", r.reply, (x) => change(r, "reply", x))))}
 ${button("已有回复", inbox)}${button("AI 提议", () => assistant(false))}${button("✨ AI 起草回复", () => assistant(true))}
 ${!r.requirementsReview && !r.approved && r.reply.trim() && r.requirements.every((q) => s.tasks[q.task].ok) ? button("确认回复", () => change(r, "approved", true), "primary") : ""}</div>`
 }`;
}
function fresh(title) {
  return {
    title,
    links: [],
    reason: "",
    ok: false,
    material: false,
    submitted: false,
  };
}
function taskCard(q) {
  const k = q.task,
    t = s.tasks[k],
    related = dependents(k),
    p = String(block);
  return `<div class="task"><b>${t.ok ? "✓" : "○"} ${esc(q.title)}</b><small>任务 · ${esc(t.title)} ｜ ${esc(related.map(tag).join("、"))}</small>
 ${t.links
   .map((l) =>
     l.startsWith("attachment")
       ? esc(s.docs[l].name)
       : button("P" + (+l + 1), () => {
           block = +l;
           view = "工作稿";
           render();
           $("#p" + l).scrollIntoView({ block: "center" });
         }),
   )
   .join(" ")}
 <pre>${esc(t.reason)}</pre><div class="bar">
 ${button((t.links.includes(p) ? "解除" : "绑定") + " P" + (block + 1), () => change(t, "links", t.links.includes(p) ? t.links.filter((l) => l !== p) : [...t.links, p]))}
 ${button("处置 / 附件", () =>
   popup(
     "处置理由与交付材料",
     `<textarea id="why" placeholder="无需改稿的依据、实验记录或其他说明">${esc(t.reason)}</textarea>
 <label><input type=checkbox id="mat" ${t.material ? "checked" : ""}> 必需交付材料</label>
 ${Object.keys(s.docs)
   .filter((k) => k.startsWith("attachment"))
   .map(
     (k) =>
       `<label><input class="att" type=checkbox value="${k}" ${t.links.includes(k) ? "checked" : ""}> ${esc(s.docs[k].name)}</label>`,
   )
   .join("")}
 <label><input type=checkbox id="submitted" ${t.submitted ? "checked" : ""}> 已向期刊提交</label>
 ${button("保存", () => {
   t.reason = $("#why").value;
   t.material = $("#mat").checked;
   t.submitted = $("#submitted").checked;
   t.links = t.links
     .filter((l) => !l.startsWith("attachment"))
     .concat(
       Array.from(document.querySelectorAll(".att:checked"), (x) => x.value),
     );
   return save("记录处置");
 })}`,
   ),
 )}
 ${button("共享任务", () => merge(q))}
 ${
   related.length > 1
     ? button("拆出", () => {
         q.task = id();
         s.tasks[q.task] = fresh(q.title);
         return save("拆出任务，重新分配证据");
       })
     : ""
 }
 ${button(
   t.ok ? "重审" : "核对完成",
   () => {
     if (
       !t.ok &&
       (!(t.reason.trim() || t.links.length) ||
         (t.material && !t.links.some((l) => l.startsWith("attachment"))))
     )
       throw Error("请先绑定证据或填写理由。必需材料须附文件。");
     return change(t, "ok", !t.ok);
   },
   "primary",
 )}</div></div>`;
}
function merge(q) {
  const old = s.tasks[q.task];
  popup(
    "选择共用任务",
    `<p>将“${esc(q.title)}”关联到下列任务。请核对动作、条件与证据。原映射可从历史恢复。</p>${tasks()
      .filter((k) => !dependents(k).includes(row))
      .map((k) => {
        const t = s.tasks[k];
        return `<div class="task">${esc(t.title)}<small>${esc(dependents(k).map(tag).join(" / "))} · ${esc(t.links)} ${esc(t.reason)}</small>${button(
          "确认共享",
          () => {
            if (old.material !== t.material)
              throw Error("材料与正文任务不可直接合并");
            q.task = k;
            t.ok = false;
            for (const r of dependents(k)) r.approved = false;
            return save("共享 " + q.title);
          },
        )}</div>`;
      })
      .join("")}`,
  );
}
function inbox() {
  popup(
    "回复信原文 · 人工匹配",
    s.letter
      .map(
        (
          l,
        ) => `<div class="task"><b>${esc(l.label)} L${l.start} · ${esc(s.rows.find((r) => r.id === l.assigned)?.source || l.assigned || "待认领")}</b>
 <pre>${esc(l.text)}\n${esc(l.reply)}</pre>
 <small>同来源候选　${esc(
   l.choices
     .map((k) => s.rows.find((r) => r.id === k))
     .filter(Boolean)
     .map(tag)
     .join(" / "),
 )}</small>
 ${
   row
     ? button("用于 " + tag(row), () => {
         if (row.approved) throw Error("请先解锁已确认回复");
         if (confirm("请核对来源。采用原文并替换当前回复草稿？")) {
           row.reply = l.reply || l.text;
           l.assigned = row.id;
           return save("认领回复");
         }
       })
     : ""
 }
 ${["intro", "ending"]
   .map((k, i) =>
     button(i ? "作为结尾" : "作为开头", () => {
       s[k] = [l.text, l.reply].filter(Boolean).join("\n");
       l.assigned = k;
       return save("全局说明");
     }),
   )
   .join("")}</div>`,
      )
      .join("") || "未导入回复信",
  );
}
function versions() {
  popup(
    "原件与版本记录",
    "<input type=file id=more>" +
      button("补充附件", attachment) +
      button("对照外部稿", external) +
      "<hr>" +
      Object.entries(s.docs)
        .map(([k, d]) =>
          button(d.name, () => download("original", { role: k }, d.name)),
        )
        .join(" ") +
      "<hr>" +
      historyList
        .map(
          ([n, event, time]) =>
            `<p>v${n} · ${esc(event)} · ${time} UTC ${n !== v ? button("恢复为新版本", () => restore(n)) : ""}</p>`,
        )
        .join(""),
  );
}
async function restore(target) {
  if (confirm("保留所有历史并恢复至 v" + target + "？")) {
    await api("restore", { target });
    modal.close();
    await refresh();
  }
}
function auditPanel() {
  popup(
    "核查与导出 · v" + v,
    `<p class="warn">${issues.length ? "存在阻断，仅可导出草稿" : "规则核查通过，仍需人工签收"}。${s.coverage ? "" : "决定信覆盖未知。"}正文仅重建文本，修订基于导入稿。请另行核对数字、图表、域、引文、页行号和投稿材料。</p>
 ${issues
   .map(([k, msg]) => {
     let r = s.rows.find((r) => r.id === k);
     return `<p>${
       r
         ? button(tag(r), () => {
             filter = severity = category = "";
             go(r);
           })
         : ""
     } ${esc(msg)}</p>`;
   })
   .join("")}
 ${comments()
   .map((r) => {
     let evidence = r.requirements
       .flatMap((q) => s.tasks[q.task].links)
       .map((k) => s.blocks[k] || "")
       .join(" ");
     let missing = (r.reply.match(/\d+(?:\.\d+)?/g) || []).filter(
       (n) => !evidence.includes(n),
     );
     return missing.length
       ? `<p>${button(tag(r), () => {
           filter = severity = category = "";
           go(r);
         })} 证据中未找到数字 ${esc(missing.join("、"))}，请核对</p>`
       : "";
   })
   .join("")}
 ${button("下载四份 Word 与内部核查表", () => download("exports", {}, "ReviseDesk-v" + v + ".zip"), "primary")}`,
  );
}

async function aiSplitRequirements() {
  const probe = await api("/api/ai-probe");
  if (!probe.enabled) throw Error("请先返回首页，在右上角「设置」中启用 API 接入。");
  if (
    !confirm(
      "将使用 " +
        (probe.alias || probe.model) +
        " 拆解当前审稿意见为多条可逐项核对的子要求。继续？",
    )
  )
    return;
  const res = await api("ai-split-requirements", {
    confirmed: true,
    url: probe.url,
    model: probe.model,
    revision: probe.revision,
    reviewId: row.id,
  });
  const list = res.requirements || [];
  popup(
    "AI 拆分子要求 · " + list.length + " 条",
    `<p>请核对拆解结果，可选择追加到当前子要求，或替换尚未绑定证据的初始要求。</p>` +
      list.map((t, i) => `<div class="task"><b>${i + 1}.</b> ${esc(t)}</div>`).join("") +
      `<div class="bar">${button(
        "追加为子要求",
        () => {
          for (const title of list) {
            const task = id();
            s.tasks[task] = fresh(title);
            row.requirements.push({ id: id(), title, task });
          }
          return save("AI 拆分子要求");
        },
        "primary",
      )}${
        row.requirements.every((q) => !s.tasks[q.task].links.length && !s.tasks[q.task].ok)
          ? button("替换当前未处理子要求", () => {
              row.requirements = list.map((title) => {
                const task = id();
                s.tasks[task] = fresh(title);
                return { id: id(), title, task };
              });
              return save("AI 替换子要求");
            })
          : ""
      }</div>`,
  );
}
async function aiLocateBlocks() {
  const probe = await api("/api/ai-probe");
  if (!probe.enabled) throw Error("请先返回首页，在右上角「设置」中启用 API 接入。");
  if (
    !confirm(
      "将使用 " +
        (probe.alias || probe.model) +
        " 扫描论文段落，自动推荐与当前审稿意见最相关的段落。继续？",
    )
  )
    return;
  const res = await api("ai-locate-blocks", {
    confirmed: true,
    url: probe.url,
    model: probe.model,
    revision: probe.revision,
    reviewId: row.id,
  });
  const targetTask =
    row.requirements.find((q) => !s.tasks[q.task].ok)?.task ||
    row.requirements[0]?.task;
  popup(
    "AI 推荐相关段落 · " + res.matches.length + " 处",
    res.matches
      .map(
        (m) => `<div class="task"><b>${esc(m.label)}</b> · ${esc(m.reason)}<pre>${esc(m.preview)}</pre><div class="bar">${button("跳转查看", () => {
          block = m.block;
          view = "工作稿";
          modal.close();
          render();
          $("#p" + m.block)?.scrollIntoView({ block: "center" });
        })}${
          targetTask
            ? button(
                "绑定 " + m.label + " 为证据",
                () => {
                  const t = s.tasks[targetTask];
                  const k = String(m.block);
                  if (!t.links.includes(k)) t.links = [...t.links, k];
                  return save("AI 定位并绑定 " + m.label);
                },
                "primary",
              )
            : ""
        }</div></div>`,
      )
      .join(""),
  );
}
async function assistant(draftReply = false) {
  const config = await api("/api/settings/get");
  if (!config.api.enabled)
    throw Error("请返回首页，在右上角设置中启用 API 接入。");
  const { url, model, revision, alias } = await api("probe"),
    reviewId = row.id,
    blockId = block;
  let messages = [];
  const linkedIdx = [
    ...new Set(
      row.requirements
        .flatMap((q) => s.tasks[q.task].links)
        .filter((k) => /^\d+$/.test(k))
        .map(Number),
    ),
  ];
  const ctxBlocks = (linkedIdx.length ? linkedIdx : [block]).map(
    (i) =>
      `[P${i + 1} 修改前] ${s.base[i] || ""}\n[P${i + 1} 修改后] ${s.blocks[i] || ""}`,
  );
  const initialContext = draftReply
    ? [
        `审稿意见 (${tag(row)}):`,
        row.text,
        "关联文稿修改对照:",
        ...ctxBlocks,
        row.reply ? "已有回复草稿:\n" + row.reply : "",
      ]
        .filter(Boolean)
        .join("\n\n")
    : [tag(row), row.text, s.blocks[block], row.reply].join("\n");
  const defaultInstruction = draftReply
    ? "请根据上述审稿意见与文稿修改前后对照，起草一段礼貌、专业、客观的英文 Response to Reviewer 回复（先感谢意见，说明具体修改内容并引用修改后的关键句，保留所有原始数字与单位，不捏造实验）。"
    : "";
  popup(
    (draftReply ? "AI 起草回复 · " : "候选提议 · ") + esc(alias || model),
    `<p>${esc(url)} · 可能远程处理并计费。仅发送下方材料及本次对话，发送前请脱敏。</p><pre id="past"></pre>
 <textarea rows="9" id="message">${esc(initialContext)}</textarea>
 <input id="instruction" style="width:100%" value="${esc(defaultInstruction)}" placeholder="本轮指令，例如仅返回润色后的段落">
 ${button(
   "确认并发送",
   async () => {
     const instruction = $("#instruction").value.trim();
     if (!instruction) throw Error("请填写指令");
     const seq = [
       ...messages,
       {
         role: "user",
         content: [$("#message").value, instruction].filter(Boolean).join("\n"),
       },
     ];
     const { result } = await api("proposals", {
       confirmed: true,
       url,
       model,
       revision,
       reviewId,
       blockId,
       messages: seq,
     });
     messages = [...seq, { role: "assistant", content: result }];
     $("#past").textContent = messages.map((x) => x.content).join("\n\n");
     $("#message").value = "";
     $("#instruction").value = "";
     $("#proposal").innerHTML =
       `<textarea id="candidate" rows="6">${esc(result)}</textarea>${button("替换工作段落", () => apply(s.blocks, block))} ${button("采用为回复草稿", () => apply(row, "reply"))}${button("拒绝", () => modal.close())}`;
   },
   "primary",
 )}<div id="proposal"></div>`,
  );
  function apply(obj, key) {
    if (
      (row.conflict && !row.resolution.trim()) ||
      (key === "reply" && row.approved)
    )
      throw Error("请先处置冲突或解锁回复");
    if (confirm("已核对数字与原文，确认替换？")) {
      obj[key] = $("#candidate").value;
      return save("采纳 " + "API " + model);
    }
  }
}
async function attachment() {
  const file = $("#more").files[0];
  if (!file || file.size > 24000000) throw Error("请选择不超过 24 MB 的附件");
  const data = await new Promise((resolve, reject) => {
    let reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",")[1]);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
  await api("attachment", { file: { name: file.name, data } });
  modal.close();
  await refresh();
}
run(pid ? refresh : home);

function external() {
  popup(
    "对照外部稿",
    `<p>请确认有共同基准。按非空段落顺序逐段对照，移动、拆分及表格请先在 Word 副本核对。</p><input type=file id="external">
 <select id="baseline"><option value="">请选择共同基准</option>${options(historyList.map(([n, event]) => [n, "v" + n + " " + event]))}</select>
 ${button("预览差异", async () => {
   const f = $("#external").files[0],
     target = Number($("#baseline").value);
   if (!target || !f || f.size > 24000000)
     throw Error("请选择共同基准和文件（≤24 MB）");
   const data = await new Promise((resolve, reject) => {
     let reader = new FileReader();
     reader.onload = () => resolve(reader.result.split(",")[1]);
     reader.onerror = reject;
     reader.readAsDataURL(f);
   });
   const input = { target, file: { name: f.name, data } },
     result = await api("compare", input);
   popup(
     "逐处确认 · " + result.changes.length + " 处",
     result.changes
       .map(
         (c) =>
           `<div class="task"><b>P${c.i + 1} · ${c.kind}</b><pre>基准　${esc(c.base)}\n工作稿　${esc(c.w)}\n外部稿　${esc(c.new)}</pre><select class="pick" id="c${c.i}"><option value="">请选择</option><option value="w">保留工作稿</option><option value="new">采用外部稿</option></select></div>`,
       )
       .join("") +
       button(
         "确认并保留外部原件",
         async () => {
           const choices = Object.fromEntries(
             result.changes.map((c) => [c.i, $("#c" + c.i).value]),
           );
           if (Object.values(choices).includes(""))
             throw Error("仍有未处理段落");
           await api("external", { ...input, hash: result.hash, choices });
           modal.close();
           await refresh();
         },
         "primary",
       ),
   );
 })}`,
  );
}

async function editReviewList(add){
 const details=await api("review-input");
 reviewEditor({start:s.rows, original:details.text, locked:details.locked,
    mode:pid, focusId:row?.id, add,
    onSave:async (records,reviewReference)=>{
      await api("correct-reviews",{records,reviewReference});
      modal.close();filter=severity=category="";
      await refresh();
      if(add && s.rows.length)go(s.rows.at(-1));
    }});
}
const configApi = (op, data) => api("/api/settings/" + op, data);
function tabs(current) {
  return `<div class="bar tabs">${button("API 接入", showSettings, current === "api" ? "active" : "")}${button("MCP 服务", () => showServices(true), current === "mcp" ? "active" : "")}${button("工作目录", storageSettings, current === "storage" ? "active" : "")}</div>`;
}
async function showSettings() {
  const { api: a, hasKey } = await configApi("get");
  popup(
    "设置",
    tabs("api") +
      `<section class="preferences">
 <label><input type="checkbox" id="enabled" ${a.enabled ? "checked" : ""}> 启用 API 接入 · 所有本地项目共用</label>
 <label>Base URL（基础地址）<input type="url" id="endpoint" placeholder="https://api.example.com/v1" value="${esc(a.url)}"></label>
 <small>可填根地址，默认追加 /v1。自定义路径按原样使用。</small>
 <label>API 密钥<input type="password" autocomplete="new-password" id="secret" placeholder="${hasKey ? "已加密保存，地址不变时留空复用" : "可选，本机无密钥服务可留空"}"></label>
 ${hasKey ? '<label><input type="checkbox" id="clearKey"> 清除已保存密钥</label>' : ""}
 <div class="bar"><b>模型</b>${button("获取模型列表", async () => {
   const ms = await configApi("models", credentials());
   $("#catalog").innerHTML =
     `<select id="remote">${options(ms.map((m) => [m.id, m.id]))}</select>${button(
       "添加所选模型",
       () => {
         const blank = Array.from(document.querySelectorAll(".mid")).find(
           (el) => !el.value.trim(),
         );
         if (blank) blank.value = $("#remote").value;
         else addModel({ id: $("#remote").value });
       },
     )}`;
 })}</div><div id="catalog" class="bar"></div>
 <div id="entries"></div>${button("＋ 添加模型", () => addModel({}))}
 <small>选择默认模型供各项目使用。切换标签前请保存更改。</small>
 </section>
 <div class="bar footer">${button(
   "保存设置",
   async () => {
     const rows = Array.from(document.querySelectorAll(".modelRow"));
     const entries = rows.map((el) =>
       Object.fromEntries(
         ["id", "alias", "suffix", "protocol"].map((k) => [
           k,
           el.querySelector('[name="' + k + '"]').value,
         ]),
       ),
     );
     const selected = rows.findIndex(
       (el) => el.querySelector("input[type=radio]").checked,
     );
     await configApi("save", {
       ...credentials(),
       enabled: $("#enabled").checked,
       entries,
       selected,
     });
     await showSettings();
     $("#feedback").textContent = "已保存到本机";
   },
   "primary",
 )}${
   a.enabled
     ? button("测试已保存模型", async () => {
         if (
           !confirm(
             a.url +
               " · " +
               a.entries[a.selected].id +
               " 将发送 RD-OK 测试，可能计费。继续？",
           )
         )
           return;
         const r = await configApi("test", {
           confirmed: true,
           revision: a.revision,
         });
         $("#feedback").textContent = "连接成功 · " + r.result;
       })
     : ""
 }<span id="feedback"></span></div>`,
  );
  function credentials() {
    return {
      url: $("#endpoint").value.trim(),
      key: $("#secret").value,
      clear: $("#clearKey")?.checked,
    };
  }
  function addModel(m, selected = false) {
    const el = document.createElement("div");
    el.className = "modelRow";
    el.innerHTML = `<div class="fields"><label>协议<select name="protocol">${options(
      [
        ["chat", "OpenAI Chat Completions"],
        ["responses", "OpenAI Responses"],
        ["anthropic", "Anthropic"],
      ],
      m.protocol,
    )}</select></label>
 <label>模型 ID<input name="id" class="mid" placeholder="输入模型 ID" value="${esc(m.id)}"></label>
 <label>显示名称<input name="alias" placeholder="可选" value="${esc(m.alias)}"></label></div>
 <label>Endpoint 后缀<input name="suffix" placeholder="可选，例如 /chat/completions" value="${esc(m.suffix)}"></label>
 <div class="bar"><label><input type="radio" name="default" ${selected || !$(".modelRow") ? "checked" : ""}> 默认模型</label>${button(
   "移除",
   () => {
     el.remove();
     if (!$(".modelRow input:checked") && $(".modelRow"))
       $(".modelRow input[type=radio]").checked = true;
   },
 )}</div>`;
    $("#entries").append(el);
  }
  (a.entries?.length ? a.entries : [{}]).forEach((m, i) =>
    addModel(m, i === a.selected),
  );
}
async function showServices(manage = true) {
  const { servers } = await configApi("get");
  popup(
    manage ? "设置" : "MCP 工具",
    (manage ? tabs("mcp") : "") +
      `<section class="preferences">
 ${
   servers
     .map(
       (
         server,
       ) => `<div class="modelRow"><b>${esc(server.name)}</b><small>${esc(server.url)} · ${server.auth ? "已配置请求头" : "无鉴权头"}</small>
 <div class="bar">${button("连接并查看工具", () => showTools(server, manage))}${
   manage
     ? button("移除", async () => {
         if (confirm("移除此服务及本机凭据？")) {
           await configApi("remove", { name: server.name });
           await showServices();
         }
       })
     : ""
 }</div></div>`,
     )
     .join("") || "<p>暂无服务，请在首页设置中添加 MCP 服务。</p>"
 }
 ${
   manage
     ? `<label>导入 MCP 配置（HTTP）<textarea rows="7" id="mcpJson" spellcheck="false" autocomplete="off" placeholder='{"mcpServers":{"example":{"type":"http","url":"http://127.0.0.1:4878/mcp","headers":{"Authorization":"Bearer …"}}}}'></textarea></label>
 <small>粘贴完整 JSON。同名服务会覆盖原配置。请求头由 Windows 加密保存在本机，不随项目导出。</small>
 <div class="bar">${button("填入本机 Word/WPS MCP 模板", () => {
   $("#mcpJson").value = JSON.stringify(
     { mcpServers: { "word-wps": { type: "http", url: "http://127.0.0.1:8790/mcp" } } },
     null,
     2,
   );
 })}${button(
   "保存 MCP 配置",
   async () => {
     let config;
     try {
       config = JSON.parse($("#mcpJson").value);
     } catch {
       throw Error("请粘贴有效的 JSON");
     }
     if (!config?.mcpServers) throw Error("缺少 mcpServers");
     if (
       !confirm(
         "确认保存以下服务并替换同名配置？\n" +
           Object.keys(config.mcpServers).join("\n"),
       )
     )
       return;
     await configApi("import", { config });
     await showServices();
   },
   "primary",
 )}</div>`
     : ""
 }</section>`,
  );
}
async function showTools(server, manage) {
  const { tools, version } = await configApi("tools", server);
  popup(
    server.name,
    `<div class="bar">${button("← 返回", () => showServices(manage))} 已连接 · ${tools.length} 个工具 · ${esc(version)}</div>
 <section class="preferences"><input id="toolSearch" placeholder="筛选工具"><select id="toolList" aria-label="选择工具"></select>
 <p id="toolDescription"></p><details><summary>参数格式</summary><pre id="schema"></pre></details>
 <label>调用参数（JSON）<textarea id="args" rows="4">{}</textarea></label>
 ${button(
   "预览并调用",
   async () => {
     const tool = $("#toolList").value;
     if (!tool) throw Error("请选择工具");
     let args;
     try {
       args = JSON.parse($("#args").value);
     } catch {
       throw Error("参数须为 JSON 对象");
     }
     if (
       !confirm(
         "工具可能修改数据或访问网络，请核对后继续。\n" +
           server.url +
           "\n" +
           tool +
           "\n" +
           JSON.stringify(args, null, 2),
       )
     )
       return;
     const result = await configApi("call", {
       ...server,
       tool,
       arguments: args,
       confirmed: true,
     });
     $("#output").textContent = JSON.stringify(result, null, 2);
   },
   "primary",
 )}<pre id="output"></pre></section>`,
  );
  function selectTool() {
    const t = tools.find((t) => t.name === $("#toolList").value);
    $("#toolDescription").textContent = t?.description || "没有匹配的工具";
    $("#schema").textContent = JSON.stringify(t?.inputSchema || {}, null, 2);
    $("#args").value = "{}";
    $("#output").textContent = "";
  }
  function find() {
    const q = $("#toolSearch").value.toLowerCase();
    $("#toolList").innerHTML = options(
      tools
        .filter((t) => (t.name + " " + t.description).toLowerCase().includes(q))
        .map((t) => [t.name, t.name]),
    );
    selectTool();
  }
  $("#toolSearch").oninput = find;
  $("#toolList").onchange = selectTool;
  find();
}
modal.addEventListener("close", () => {
  if (!modal.open) modal.replaceChildren();
});
async function responsePanel() {
  const data = await api("letter-preview");
  const fields = {
    title: "稿件标题",
    authors: "作者",
    journal: "期刊",
    number: "稿件编号",
    round: "返修轮次",
    date: "回信日期",
    author: "通讯作者",
    email: "邮箱",
    unit: "单位",
    address: "地址",
  };
  const candidates = data.entries.filter((e) => !e.existing && e.reply);
  const dirty = () =>
    Object.keys(fields).some(
      (k) => $("#letter-" + k).value.trim() !== (data.info[k] || ""),
    );
  async function persist() {
    const info = Object.fromEntries(
      Object.keys(fields).map((k) => [k, $("#letter-" + k).value.trim()]),
    );
    s.letterInfo = info;
    await save("保存回信信息");
  }
  popup(
    "生成审稿回信",
    `<div class="bar">
 ${button("保存回信信息", async () => {
   await persist();
   await responsePanel();
 })}
 ${button(
   "下载 Word 回信",
   async () => {
     if (dirty()) await persist();
     await download("letter-docx", {}, "Response_to_Reviewers.docx");
   },
   "primary",
 )}</div>
 <p>${data.template ? "已载入 Word 模板" : "使用内置回信版式"} · ${data.entries.length} 条意见 · ${candidates.length} 条候选回复 · ${data.summary.length} 处段落修改</p>
 <small>请核对自动识别的信息。已有回复优先保留，空缺处根据绑定证据生成草稿。未签收或信息不完整时，Word 会标注 DRAFT。段落号按工作稿计算。</small>
 <details open><summary>稿件与署名</summary><div class="letterFields">${Object.entries(
   fields,
 )
   .map(
     ([k, label]) =>
       `<label>${label}<input id="letter-${k}" value="${esc(data.info[k])}" placeholder="${["email", "unit", "address"].includes(k) ? "选填" : "待填写"}"></label>`,
   )
   .join("")}</div></details>
 <details><summary>修改摘要（最多展示前三处）</summary>${
   data.summary
     .slice(0, 3)
     .map((x) => `<pre>${esc(x)}</pre>`)
     .join("") || "暂无导入后的段落修改"
 }</details>
 ${data.entries
   .map(
     (
       e,
     ) => `<div class="task"><b>${esc(e.code)} · ${e.approved ? "已确认" : e.existing ? "已有回复" : e.reply ? "自动草稿" : "缺少回复依据"}</b>
 <blockquote>${esc(e.comment)}</blockquote><pre>${esc(e.reply || "请先绑定正文证据或手写回复")}</pre>
 <small>${esc(e.changes)}<br>${esc(e.location)}</small>
 ${button("定位意见", async () => {
   if (dirty()) await persist();
   filter = severity = category = "";
   go(s.rows.find((r) => r.id === e.id));
 })}
 ${
   !e.existing && e.reply
     ? button("采用为回复草稿", async () => {
         if (dirty()) await persist();
         const r = s.rows.find((x) => x.id === e.id);
         if (r.reply.trim() || r.approved) throw Error("已有回复，请先核对");
         r.reply = e.reply;
         await save("采用回信草稿 " + e.code);
         await responsePanel();
       })
     : ""
 }</div>`,
   )
   .join("")}`,
  );
}
function folderInput(path) {
  return `<label>项目存放位置</label><div class="bar"><input id="projectRoot" style="flex:1;min-width:12em" value="${esc(path)}" placeholder="输入本机文件夹路径">${button(
    "选择文件夹",
    async () => {
      const { path } = await api("/api/pick");
      if (path) $("#projectRoot").value = path;
    },
  )}</div><small>在所选位置自动创建「项目名-独立编号」子文件夹，避免混入其他文件。</small>`;
}
async function storageSettings() {
  const { path, autoExit } = await api("/api/storage");
  popup(
    "设置",
    tabs("storage") +
      `<section class="preferences">${folderInput(path)}
 <p>此设置只影响新项目。已有项目可在工作台单独更换位置。</p>
 <p>项目文件夹含原件 Originals、工作稿 Working、版本 History 和导出 Exports。工作稿是自动更新的副本，请在工作台编辑。项目数据库仍保留在程序目录。</p>
 ${button(
   "保存默认目录",
   async () => {
     const saved = await api("/api/storage", {
       path: $("#projectRoot").value.trim(),
     });
     defaultRoot = saved.path;
     modal.close();
   },
   "primary",
 )}
 <hr>
 <label><input type="checkbox" id="autoExit" ${autoExit ? "checked" : ""}> 关闭所有 Draftfolio 网页标签后自动退出后台服务（约 6 秒无新连接后停止）</label>
 ${button("保存后台退出设置", async () => {
   await api("/api/auto-exit", { enabled: $("#autoExit").checked });
   alert("已保存后台退出设置");
 })}</section><hr>${button("完全退出程序", quitApp, "danger")}`,
  );
}
async function projectFolder() {
  const { path } = await api("folder");
  popup(
    "工作目录",
    `<div class="task"><pre>${esc(path)}</pre>${button("打开文件夹", () => api("folder", { open: true }), "primary")}</div>
 <p>工作稿和逐条回复自动保存在 Working，下载回信或导出整套材料时，文件也会保存在 Exports。</p>
 <details><summary>更换项目位置</summary>${folderInput("")}
 <p>会重新生成原件、工作稿和历史，并复制原目录中可用的导出文件。原目录保留，手动添加的其他文件请自行核对。</p>
 ${button("保存新位置", async () => {
   const location = $("#projectRoot").value.trim();
   if (!location) throw Error("请选择文件夹");
   await api("folder", { location });
   await projectFolder();
 })}</details>`,
  );
}
