# AGENT_GUIDE.md — 外部 AI 助手联动 CLI（agent_bridge.py）

面向本地外部 AI 助手（命令行 Agent）的 Draftfolio v3（ReviseDesk 2 / release 0.3.0）联动规范。
替代旧的 `v1_archive/SKILL.md` 文件直写方式：**全部通过运行中 v3 的 localhost HTTP 接口**读写，
带 token 鉴权与版本校验，安全、可并发、不绕过前端。

## 0. 原则（与前端的数据约定）

- **直连**：只连 `http://127.0.0.1:8766`，禁代理、禁重定向（脚本已内置，经过代理会直接报错）。
- **pid 必须显式指定**：用 `list` 命令查看项目后，把 32 位十六进制 pid 传给 `--pid`；
  脚本绝不猜测“最新项目”。
- **token 每次现取**：服务每次启动生成新 token，脚本自动从 `GET /` 页面 meta 提取，
  也可 `--token` 显式传入。不要用旧 token。
- **只写约定字段，不直接改正文或回复**：
  - `s.reading`：对象，键为段号字符串（0 起），值为 `{"source": 当前段原文, "zh": 译文}`；
  - `r.insight`：`{"source": r.text, "zh": 中文概括, "suggestion": 建议, "quotes": [{"block": 0起整数, "quote": 原文片段}]}`；
  - `r.queued`：布尔（改稿队列标记，提交批次时自动清除）；
  - `r.discussion`：字符串；
  - `r.batch`：`{"changes": [{"block": 整数, "before": 原文, "after": 修改后, "decision": "pending"}],
    "reply": 字符串, "note": 字符串, "status": "pending"}`（待审改稿批次）。
  - `state["blocks"]`（正文）与 `row["reply"]`（正式回复）只能由网页端审定，脚本不触碰。
- **版本校验**：每次提交前先重新 `read` 取最新 `version`，保存时携带 `baseVersion`；
  服务端冲突返回 HTTP 409，脚本立即报错退出，**禁止盲目重试**——重新 `read` 后再提交。

## 1. 前提

v3 服务在运行（任务栏 Draftfolio 引擎，或 `python app_server.py --host 127.0.0.1 --port 8766`）。
脚本仅依赖 Python 3 标准库。

```bash
python agent_bridge.py --help          # 全局选项：--host --port --token
```

Windows 控制台请先执行 `chcp 65001` 或 PowerShell 中 `[Console]::OutputEncoding=[Text.Encoding]::UTF8`，
保证中文不乱码。

## 2. 命令

### 2.1 取 token（一般用不到，除命令外每次自动现取）

```bash
python agent_bridge.py token
# {"token": "014c3a..."}
```

### 2.2 列项目（拿 pid）

```bash
python agent_bridge.py list
# {"root": "...", "projects": [{"pid": "ce52...", "name": "...", "updated": "...",
#   "done": 0, "total": 4, "archived": false}]}
```

### 2.3 读取精读输入与改稿队列

```bash
python agent_bridge.py read --pid ce52b6d682634884b3cd334a347c789b --out read.json
# 不带 --out 则打印到 stdout。输出结构：
# {
#   "pid": ..., "name": ..., "version": 3,
#   "blocks":  {"0": "段0原文", "1": "段1原文"},      # 精读输入：全文各段
#   "reading": {"0": {"source": ..., "zh": ...}},     # 已提交的精读对照（可增量补齐）
#   "reviews": [{"i": 行序号, "id": 行id, "source": "R1", "label": ..., "kind": ...,
#                "text": 审稿原文, "queued": false,
#                "insight": ..., "discussion": ..., "batch": ...}],
#   "queue":   [1, 3]                                  # queued=true 的行序号 = 改稿队列
# }
```

### 2.4 提交精读对照（s.reading）

输入 JSON（顶层即 reading 对象，或包一层 `{"reading": {...}}`）：

```json
{
  "0": {"source": "Nanoparticles", "zh": "纳米颗粒"},
  "1": {"source": "Table 1. Size 80 nm, PDI 0.15", "zh": "表1. 粒径80 nm，PDI 0.15"}
}
```

```bash
python agent_bridge.py submit-reading --pid ce52b6d682634884b3cd334a347c789b --file reading.json
# {"pid": "...", "version": 2, "reading_blocks": 2}
```

校验：键必须是 `"0"` 起的段号字符串；`source` 必须与当前正文逐字一致（不一致说明版本过期，
先重新 `read`）；`zh` 非空。增量提交：只传新完成的段即可，服务端合并整份 `reading`。

### 2.5 提交精读批注 / 待审改稿批次（r.insight / r.discussion / r.batch）

输入 JSON：

```json
{
  "review": 1,
  "insight": {
    "source": "2. 请补充 PDI",
    "zh": "概括：审稿人要求补报PDI",
    "suggestion": "在表1中补充PDI数值",
    "quotes": [{"block": 1, "quote": "PDI 0.15"}]
  },
  "discussion": "只需补PDI，不必改方法",
  "batch": {
    "changes": [
      {"block": 1, "before": "Table 1. Size 80 nm, PDI 0.15",
       "after": "Table 1. Size 80 nm, PDI 0.15 (n = 3)", "decision": "pending"}
    ],
    "reply": "We have added the PDI value in Table 1.",
    "note": "示例改稿",
    "status": "pending"
  }
}
```

```bash
python agent_bridge.py submit-batch --pid ce52b6d682634884b3cd334a347c789b --file batch.json
# {"pid": "...", "version": 3, "review": 1, "batch_changes": 1}
```

字段均可选，但至少提供一个；`review` 可用行序号（`reviews[].i`）或行 id。
规则：

- `batch.status` 与每个 `change.decision` 必须是 `"pending"`；
- `change.block` 为 0 起整数且在范围内；`before` 必须与当前正文逐字一致；`after` 非空；
- `insight.quotes[].block` 在范围内且 `quote` 是该段原文的子串；
- **提交 batch 自动把该行 `queued` 置 false**（清除改稿队列标记）；
- **该行已有 `status="pending"` 的 batch 时拒绝覆盖**——须先在网页端审定（通过/打回）再提交新批次；
- 只写入上述约定字段：不改正文、不改 `row["reply"]`（batch.reply 是建议回复，供网页端采纳）。

## 3. 典型流程

```bash
# 1. 找到目标项目（用户告知或 list 确认后，显式使用其 pid）
python agent_bridge.py list

# 2. 拉取精读输入 / 改稿队列
python agent_bridge.py read --pid <PID> --out read.json

# 3. AI 完成精读后增量提交译文（脚本自动合并、自动做版本校验）
python agent_bridge.py submit-reading --pid <PID> --file reading.json

# 4. 对队列中的行提交 insight / 待审改稿批次
python agent_bridge.py submit-batch --pid <PID> --file batch.json

# 5. 任何 HTTP 409 / 校验报错：重新 read，基于最新 version 重算后再提交
```

## 4. 错误与退出码

| 现象 | 含义 | 处理 |
|---|---|---|
| `Draftfolio v3 未运行` | 8766 无服务 | 启动引擎或 `python app_server.py` |
| `HTTP 409` | 版本冲突（baseVersion 过期） | 重新 `read` 后重算再提交 |
| `段号/行序号越界` | 输入超出范围 | 以最新 `read` 的 blocks/reviews 为准 |
| `before/source 与当前正文不一致` | 用了过期文本 | 重新 `read` |
| `已有待审批次，禁止覆盖` | 该行 batch 仍 pending | 网页端审定后再提交 |
| `重定向被拒绝` | 走了代理 | 直连 `127.0.0.1:8766`，关闭代理 |
| exit 0 / 1 / 2 | 成功 / 业务或校验错误 / 参数用法错误 | — |
