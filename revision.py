import re, uuid, hashlib, base64, io, zipfile, json
from pathlib import Path
from datetime import datetime, timezone
from difflib import SequenceMatcher
from docx import Document
from docx.oxml import parse_xml
from word_runs import _diff_runs
from lxml import etree as ET


def uid():
    return uuid.uuid4().hex


def check(ok, msg="输入不合法"):
    if not ok:
        raise ValueError(msg)


def _extract_pdf_text(raw):
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ValueError("当前环境未安装 pypdf，暂不支持解析 PDF") from exc
    reader = PdfReader(io.BytesIO(raw))
    pages = [(page.extract_text() or "").strip() for page in reader.pages]
    text = "\n\n".join(p for p in pages if p)
    check(text.strip(), "该 PDF 未提取到可选中文字（可能是扫描件），请先 OCR 或粘贴文本")
    return text


def unpack(f):
    raw = base64.b64decode(f["data"], validate=True)
    name = Path(f["name"]).name
    ext = Path(name).suffix.lower()
    check(
        ext in [".docx", ".txt", ".md", ".pdf", ".png", ".jpg"]
        and len(raw) <= 24000000,
        "文件格式或大小不支持",
    )
    info = dict(name=name, hash=hashlib.sha256(raw).hexdigest(), size=len(raw))
    if ext == ".docx":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            check(
                sum(i.file_size for i in z.infolist()) < 96000000
                and not any("vbaproject" in n.lower() for n in z.namelist()),
                "Word 包过大或含宏",
            )
            xml = z.read("word/document.xml")
            check(b"<!DOCTYPE" not in xml)
            body = ET.fromstring(
                xml, ET.XMLParser(resolve_entities=False, no_network=True)
            )
            ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            lines = []
            if f["role"] == "letter":
                normalize_reply_tables(body, ns)
            for p in body.iter(ns + "p"):
                if any(
                    a.tag in (ns + "del", ns + "moveFrom") for a in p.iterancestors()
                ):
                    continue
                lines.append("".join(t.text or "" for t in p.iter(ns + "t")))
            info["objects"] = [
                k
                for k in "ins del moveFrom tbl drawing fldChar hyperlink commentRangeStart".split()
                if body.find(".//" + ns + k) is not None
            ]
            content = "\n".join(lines)
    elif ext in [".txt", ".md"]:
        content = raw.decode("utf-8-sig")
    elif ext == ".pdf" and f["role"] in ("decision", "letter"):
        content = _extract_pdf_text(raw)
    else:
        check(f["role"].startswith("attachment"), "PDF 和图片仅作附件（决定信与回复信支持 PDF）")
        content = ""
    check(len(content) < 600000, "文本过长")
    return info, raw, content


def normalize_reply_tables(body, ns):
    """Recognize explicitly headed comment/response columns; leave other tables in reading order."""
    for table in body.iter(ns + "tbl"):
        rows = table.findall(ns + "tr")
        if not rows:
            continue
        headers = [
            "".join(cell.itertext()).strip().lower()
            for cell in rows[0].findall(ns + "tc")
        ]
        comment = next(
            (
                i
                for i, h in enumerate(headers)
                if h in ("comment", "comments", "意见", "审稿意见", "description")
            ),
            None,
        )
        answer = next(
            (
                i
                for i, h in enumerate(headers)
                if h in ("response", "reply", "author reply", "回复", "答复")
            ),
            None,
        )
        if comment is None or answer is None:
            continue
        for n, tr in enumerate(rows[1:], 1):
            cells = tr.findall(ns + "tc")
            if len(cells) != len(headers):
                continue
            for col, prefix, pattern in [
                (comment, f"Comment {n}: ", NUMBER),
                (answer, "Response: ", ANSWER),
            ]:
                first = next(
                    (t for t in cells[col].iter(ns + "t") if (t.text or "").strip()),
                    None,
                )
                if first is not None and not re.match(
                    pattern, first.text.strip(), re.I
                ):
                    first.text = prefix + first.text


HEADER = r"^(?:comments?\s+(?:from|by)\s+|response\s+to\s+)?(associate editor|handling editor|editor(?:’s|\'s)?|reviewer|referee|审稿人|编辑|[ER]|期刊办公室|editorial office|editorial|审稿专家|主编)\s*(?:#|no\.?)?\s*(\d*)\s*(?:comments?)?\s*(?:[:：\-]\s*(.*)|$)"
NUMBER = (
    r"^(?:[.·•-]?\s*(?:comment|point|意见|问题|C)\s*#?\s*)?[\[(（#]?(\d+(?:\.\d+)*)[\])）.:、：\-]\s*(.*)"
)
ANSWER = r"^(?:author[s’\' ]*\s*)?(?:response|reply|answer|回复|答复)\s*#?(\d*)\s*[:：]\s*(.*)"


def parse(text, letter=False):
    from review_input import decision_rows, plain
    if not letter:
        return decision_rows(text)
    source = "?"
    label = ""
    severity = "未指定"
    items = []
    current = None
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        m = re.match(HEADER, plain(line), re.I)
        if m:
            role, num, line = m.groups()
            label = m[0][: len(m[0]) - len(line or "")].strip()
            prefix = (
                "O"
                if "office" in role.lower() or role == "期刊办公室"
                else "R" if role.lower().startswith(("r", "审")) else "E"
            )
            source = (
                prefix + (num or ("1" if prefix != "R" else ""))
                if num or prefix != "R"
                else "?"
            )
            severity = "未指定"
            current = None
            if not line:
                continue
        if re.fullmatch(r"(major|minor)( comments?| issues?)?[:：]?", line, re.I):
            severity = line[:5].title()
            current = None
            continue
        a = re.match(ANSWER, line, re.I) if letter else None
        m = re.match(NUMBER, line, re.I)
        if a and current and current["kind"] == "comment" and not current["reply"]:
            current["reply"] = line
            current["end"] = n
            continue
        if (
            not a
            and not m
            and current
            and not re.match(
                r"^(?:(?:comment|意见)\s*[:：]|Sincerely|Best regards|Deadline|截止|此致)",
                line,
                re.I,
            )
        ):
            key = "reply" if current["reply"] else "text"
            current[key] += "\n" + line
            current["end"] = n
            continue
        kind = (
            "note"
            if (
                letter
                and not m
                and not a
                and not re.match(r"^(comment|意见)", line, re.I)
            )
            or re.match(
                r"^(Dear |Sincerely|Deadline|截止|请逐条处理下列全部意见)", line, re.I
            )
            else "comment"
        )
        current = dict(
            id=uid(),
            source=source,
            label=label,
            num=(m or a)[1] if m or a else "",
            start=n,
            end=n,
            text="" if a else line,
            reply=line if a else "",
            severity=severity,
            kind=kind,
        )
        items.append(current)
    return items


def task(title):
    return dict(
        title=title,
        links=[],
        reason="",
        ok=False,
        material=bool(re.search("上传|清稿|附件|upload|clean copy", title, re.I)),
        submitted=False,
    )


def prepare(files):
    docs, blobs, contents = {}, {}, {}
    for f in files:
        role = f["role"]
        check(
            re.fullmatch("v0|v1|decision|letter|attachment[0-9]+", role)
            and role not in docs
        )
        meta, raw, content = unpack(f)
        docs[role] = meta
        blobs[meta["hash"]] = raw
        contents[role] = content
    base = contents.get("v1") or contents.get("v0", "")
    check(base.strip(), "请提供原稿或已改稿")
    letter = parse(contents.get("letter", ""), True)
    decision = contents.get("decision", "")
    rows = (
        parse(decision)
        if decision.strip()
        else [dict(x, id=uid(), reply="") for x in letter if x["text"]]
    )
    blocks = [s for s in base.splitlines() if s.strip()]
    tasks = {}
    for r in rows:
        r.update(
            reply="",
            approved=False,
            requirements=[],
            conflict="",
            resolution="",
            category="科学内容",
            priority="待确认",
        )
        for part in re.split(r"[；;]|[，,]\s*并|与(?= PDI)|\band also\b", r["text"]):
            if part.strip():
                tid = uid()
                tasks[tid] = task(part.strip())
                r["requirements"].append(dict(id=uid(), title=part.strip(), task=tid))
    for l in letter:
        l["assigned"] = ""
        candidates = [
            r
            for r in rows
            if r["source"] == l["source"] != "?" and r["kind"] == "comment"
        ]
        l["choices"] = [
            r["id"]
            for r in sorted(
                candidates,
                key=lambda r: SequenceMatcher(
                    None, l["text"][:500], r["text"][:500]
                ).ratio(),
                reverse=True,
            )[:3]
        ]
    return (
        dict(
            docs=docs,
            base=blocks,
            original=contents.get("v0", "").splitlines(),
            blocks=blocks.copy(),
            rows=rows,
            tasks=tasks,
            letter=letter,
            coverage=bool(decision.strip()),
            intro="",
            ending="",
            connection="off",
            model="",
        ),
        blobs,
    )


def audit(s):
    issues = []
    for r in s["rows"]:
        if r["kind"] == "note":
            continue
        errors = []
        if r.get("requirementsReview"):
            errors.append("意见已修改，请核对子要求与原证据")
        if not re.fullmatch("[ERO][1-9][0-9]*", r["source"]):
            errors.append("来源待确认")
        if not r["approved"] or not r["reply"].strip():
            errors.append("回复待确认")
        if r["conflict"] and not r["resolution"].strip():
            errors.append("冲突未处置")
        if not r["requirements"]:
            errors.append("缺子要求")
        for q in r["requirements"]:
            t = s["tasks"][q["task"]]
            if not t["ok"] or not (t["links"] or t["reason"].strip()):
                errors.append("待核对 " + q["title"])
            if t["material"] and not any(
                k.startswith("attachment") for k in t["links"]
            ):
                errors.append("缺附件")
        if errors:
            issues.append([r["id"], " / ".join(errors)])
    if not any(r["kind"] == "comment" for r in s["rows"]):
        issues.append(["", "无应答条目"])
    if any(
        re.search(r"\b(?:TODO|TBD|XXX)\b|待补|待填写|\?\?\?", x, re.I)
        for x in s["blocks"]
        + [s["intro"], s["ending"]]
        + [r["reply"] for r in s["rows"]]
    ):
        issues.append(["", "存在占位符"])
    return issues


def _patch_docx(base_docx, base_blocks, current_blocks, mode, date_iso):
    """Patch only modified paragraphs in the original DOCX XML, preserving figures, tables, equations, and styles."""
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(io.BytesIO(base_docx), "r") as zin:
        xml_bytes = zin.read("word/document.xml")
        root = ET.fromstring(
            xml_bytes, ET.XMLParser(resolve_entities=False, no_network=True)
        )
        paragraphs = []
        for p in root.iter(ns + "p"):
            if any(a.tag in (ns + "del", ns + "moveFrom") for a in p.iterancestors()):
                continue
            txt = "".join(t.text or "" for t in p.iter(ns + "t"))
            if txt.strip():
                paragraphs.append((p, txt))
        if len(paragraphs) != len(base_blocks):
            return None
        existing_ids = [
            int(v)
            for v in root.xpath("//@w:id", namespaces={"w": ns[1:-1]})
            if str(v).isdigit()
        ]
        counter = [max(existing_ids, default=0) + 1]
        for (p, _), old, new in zip(paragraphs, base_blocks, current_blocks):
            if old == new:
                continue
            first_rpr = p.find(".//" + ns + "r/" + ns + "rPr")
            keep = []
            for child in list(p):
                if child.tag in (
                    ns + "pPr",
                    ns + "bookmarkStart",
                    ns + "bookmarkEnd",
                ):
                    keep.append(child)
                p.remove(child)
            for child in keep:
                p.append(child)
            runs_xml = _diff_runs(
                old,
                new,
                mode=mode,
                color="1D4ED8",
                rev_counter=counter,
                date_iso=date_iso,
                base_rpr=first_rpr,
            )
            wrapper = ET.fromstring(
                '<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                + runs_xml
                + "</w:p>"
            )
            for child in list(wrapper):
                p.append(child)
        patched_xml = ET.tostring(
            root, xml_declaration=True, encoding="UTF-8", standalone=True
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                if item.filename == "word/document.xml":
                    zout.writestr(item, patched_xml)
                else:
                    zout.writestr(item, zin.read(item.filename))
        raw_out = buf.getvalue()
        Document(io.BytesIO(raw_out))
        return raw_out


def export(s, version, base_docx=None):
    from response_letter import letter, metadata, missing

    issues = audit(s)
    fields = missing(metadata(s))
    if fields:
        issues.append(["", "回信信息待补全 " + ", ".join(fields)])
    if not s["coverage"]:
        issues.append(["", "未提供完整决定信"])
    prefix = "DRAFT" if issues else "CHECKED"
    date_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = io.BytesIO()
    patched_ok = False
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:

        def save(doc, name):
            buf = io.BytesIO()
            doc.save(buf)
            Document(io.BytesIO(buf.getvalue()))
            z.writestr(prefix + "-" + name + ".docx", buf.getvalue())

        def new():
            d = Document()
            d.sections[0].header.paragraphs[0].text = (
                ("DRAFT • " if issues else "")
                + "Text reconstruction • v"
                + str(version)
            )
            return d

        for mode in ("clean", "marked", "track"):
            if base_docx:
                patched = _patch_docx(
                    base_docx, s["base"], s["blocks"], mode, date_iso
                )
                if patched is not None:
                    patched_ok = True
                    z.writestr(prefix + "-" + mode + ".docx", patched)
                    continue
            d = new()
            counter = [1]
            for old, w in zip(s["base"], s["blocks"], strict=True):
                runs = _diff_runs(
                    old,
                    w,
                    mode=mode,
                    color="1D4ED8",
                    rev_counter=counter,
                    date_iso=date_iso,
                )
                d._element.body.insert(
                    -1,
                    parse_xml(
                        '<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                        + runs
                        + "</w:p>"
                    ),
                )
            save(d, mode)
        save(letter(s, issues), "responses")
        report = [
            "工作版本 " + str(version),
            "覆盖范围："
            + ("已提供决定信" if s["coverage"] else "仅所提供内容，决定信覆盖未知"),
            (
                "正文已基于原稿 DOCX 就地修补，保留原稿图表、表格、公式、样式及页眉页脚。"
                if patched_ok
                else "正文为纯文本重建，请在原件副本核对格式、图表、域与分页。"
            ),
        ]
        report.extend(
            k + " " + f["name"] + " " + f["hash"] for k, f in s["docs"].items()
        )
        for r in s["rows"]:
            report.append(
                f"{r['source']} L{r['start']}-{r['end']} {r['text']} "
                + dict(issues).get(r["id"], r["kind"])
            )
            for q in r["requirements"]:
                t = s["tasks"][q["task"]]
                report.append(
                    q["title"]
                    + " → "
                    + str(t["links"])
                    + " "
                    + t["reason"]
                    + (" 已提交" if t["submitted"] else "")
                )
        report.extend(msg for k, msg in issues if not k)
        z.writestr("internal/checklist.txt", "\n".join(report))
    return out.getvalue()
