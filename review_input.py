"""Draftfolio intake: line provenance, independent labels, and versioned edits."""
import re
from collections import Counter
from difflib import SequenceMatcher

from revision import uid, check, task, HEADER, NUMBER

ROLES = {"comment", "candidate", "overview", "heading", "closing", "reference", "action", "other"}


def plain(line):
    return re.sub(r"^#{1,6}\s*", "", line.strip().strip("*_ \t")).strip("*_ \t")


def decision_rows(text):
    lines = [plain(x) for x in text.splitlines()]
    source, label, severity, group = "?", "", "未指定", 0
    first = True
    rows = []
    for i, line in enumerate(lines):
        if not line:
            continue
        match = re.match(HEADER, line, re.I)
        if match:
            role, num, tail = match.groups()
            group += 1
            label = line[:len(line)-len(tail or "")].strip()
            prefix = ("O" if "office" in role.lower() or role == "期刊办公室"
                      else "R" if role.lower().startswith(("r", "审")) else "E")
            source = prefix + (num or "1") if num or prefix != "R" else "?"
            severity, first = "未指定", True
            line = (tail or "").strip()
            if not line:
                continue
        if re.fullmatch(r"(major|minor)( comments?| issues?| points?)?[:：]?", line, re.I):
            severity = line[:5].title()
            continue
        next_line = next((s for s in lines[i+1:i+6] if s), "")
        number = ""
        m = re.match(NUMBER, line, re.I)
        role = "candidate"
        if re.match(r"^\[\d+\]\s+", line) and re.search(
            r"\b(?:doi|journal|science|et al|therapy|20\d\d|vol)\b", line, re.I
        ):
            role = "reference"
        elif m:
            number = m[1]
            role = ("heading" if re.match(
                r"^[.·•-]?\s*(?:comment\s+)?" + re.escape(number) + r"\.\d+", next_line, re.I
            ) else "comment")
            first = False
        elif re.match(r"^(Dear |Sincerely|Kind regards|Best regards|Frontiers Editorial Team|此致)", line, re.I):
            role = "other"
        elif re.search(r"^(Deadline|截止|请逐条处理下列全部意见)|Resubmit manuscript|clicking the .Submit.", line, re.I):
            role = "action"
        elif re.match(r"^(The reviewer believes these|Thank you very much for your submission|In summary[, ]|综上)", line, re.I):
            role = "closing"
        elif first and re.match(r"^(This (study|paper|manuscript)|The (authors|manuscript|paper)|Thank you for this|本文|本研究)", line, re.I):
            role, first = "overview", False
        elif line.endswith((":", "：")) or (
            len(line) < 98 and next_line and re.match(r"^[A-Z]", line)
            and len(line.split()) >= 5 and not re.search(r"[.?!;]$", line)
            and not re.match(r"(Please|Provide|Report|Clarify|Add|Explain|Check)\b", line, re.I)
        ):
            role = "heading"
        else:
            first = False
        rows.append(dict(id=uid(), source=source, label=label, num=number, group=group,
                         start=i+1, end=i+1, text=line, reply="", severity=severity,
                         role=role, kind="comment" if role in ("comment","candidate") else "note"))
    return rows


def protected(s):
    """Prevent destructive merges/deletions if a card has prior work."""
    claimed = {item.get("assigned") for item in s["letter"]}
    count = Counter(q["task"] for r in s["rows"] for q in r["requirements"])
    result = set()
    for r in s["rows"]:
        if (r["id"] in claimed or r["reply"] or r["approved"] or r["conflict"]
                or r["resolution"] or r.get("legacy") or r.get("customRequirements")):
            result.add(r["id"])
        for q in r["requirements"]:
            t = s["tasks"][q["task"]]
            if count[q["task"]] > 1 or t != task(q["title"]):
                result.add(r["id"])
    return result


def revise(s, records):
    """Use server-owned IDs and task data, never accept review status from the client."""
    check(isinstance(records, list) and 0 < len(records) <= 5000, "需要 1–5000 个段落")
    old = {r["id"]: r for r in s["rows"]}
    locked = protected(s)
    rows, retained = [], set()
    for index, rec in enumerate(records, 1):
        cid = rec.get("id")
        src, num, text = (rec[k].strip() for k in ("source", "num", "text"))
        section, role = rec["severity"], rec["role"]
        check(re.fullmatch(r"[ERO][1-9]\d{0,3}|\?", src), f"第 {index} 条来源无效")
        check(len(num) <= 40 and text and role in ROLES and section in ("未指定", "Major", "Minor"),
              f"请核对第 {index} 条原号、类型及正文")
        kind = "comment" if role in ("comment", "candidate") else "note"
        if cid:
            check(cid in old and cid not in retained, "原意见标识重复或不属于当前版本")
            retained.add(cid)
            r = old[cid].copy()
            if kind != r["kind"] and cid in locked:
                check(kind == "comment", "有关联记录的意见不可改为背景，请先核对历史。")
        else:
            r = dict(id=uid(), label="手工录入", start=0, end=0, group=None,
                     requirements=[], approved=False, reply="", priority="待确认",
                     category="科学内容", conflict="", resolution="")
        if any(r.get(k) != x for k, x in zip(("text","source","num","kind","severity"),
                                             (text,src,num,kind,section))):
            r["approved"] = False
            if r.get("source") and src != r["source"]:
                r["label"] = "原来源：" + r["source"]
        if text != r.get("text"):
            if cid in locked:
                r["requirementsReview"] = True
            else:
                r["requirements"] = []
                for part in re.split(r"[；;]|[，,]\s*并|与(?= PDI)|\band also\b", text):
                    if part.strip():
                        tid = uid()
                        s["tasks"][tid] = task(part.strip())
                        r["requirements"].append(dict(id=uid(),title=part.strip(),task=tid))
        r.update(text=text,source=src,num=num,severity=section,role=role,kind=kind)
        rows.append(r)
    check(not locked-retained, "已有回复、任务或证据的意见不可删除或合入其他条目。请撤销后保留。")
    check(any(r["kind"]=="comment" for r in rows), "请至少录入一条需要回复的意见")
    s["rows"] = rows
    used = {q["task"] for r in rows for q in r["requirements"]}
    s["tasks"] = {k:t for k,t in s["tasks"].items() if k in used}
    for item in s["letter"]:
        candidates = [r for r in rows if r["source"] == item["source"] != "?" and r["kind"]=="comment"]
        item["choices"] = [r["id"] for r in sorted(candidates, key=lambda r:
            SequenceMatcher(None,item["text"][:500],r["text"][:500]).ratio(),reverse=True)[:3]]
    return s
