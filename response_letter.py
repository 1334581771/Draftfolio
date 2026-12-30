"""Local, evidence-based response drafts. No network or automatic approvals."""

from copy import deepcopy
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path
import re
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.table import Table
from docx.text.paragraph import Paragraph

import os

_home = Path(os.environ.get("DRAFTFOLIO_HOME", Path(__file__).parent))
_local_name = _home / ".letter_check" / "template-name.txt"
TEMPLATE = _home / (
    _local_name.read_text("utf8").strip()
    if _local_name.exists()
    else "response-template.docx"
)
FIELDS = {
    "title": "Manuscript title",
    "authors": "Authors",
    "journal": "Journal",
    "number": "Manuscript ID",
    "round": "Revision round",
    "date": "Date",
    "author": "Corresponding author",
    "email": "Email",
    "unit": "Affiliation",
    "address": "Address",
}
LABELS = [
    "(?:manuscript title|title|稿件标题|论文题目)",
    "(?:authors?|作者)",
    "(?:journal(?: name)?|期刊)",
    "(?:manuscript (?:id|no\\.?|number)|稿件编号|稿号)",
    "(?:revision round|返修轮次)",
    "",
    "(?:corresponding author|通讯作者)",
    "(?:e-?mail|邮箱)",
    "(?:affiliation|communication unit|单位)",
    "(?:address|通讯地址)",
]


def metadata(s, extra=""):
    text = (
        "\n".join(s["blocks"][:22])
        + "\n"
        + extra
        + "\n"
        + "\n".join(r["text"] for r in s["rows"] if r["kind"] == "note")
    )
    values = {}
    for key, label in zip(FIELDS, LABELS):
        if not label:
            continue
        m = re.search(
            r"(?:^|\|)[ \t]*" + label + r"[ \t]*[:：][ \t]*([^|\r\n]+)",
            text,
            re.M | re.I,
        )
        if m and "[" not in m[1]:
            values[key] = m[1].strip()
    first = s["blocks"][0].strip()
    if (
        not values.get("title")
        and 2 < len(first) < 260
        and not re.match(r"(?i)abstract\b|introduction\b|摘要|^\w+:", first)
    ):
        values["title"] = first
    values.setdefault("round", "1")
    values.setdefault("date", date.today().strftime("%B %d, %Y"))
    values.update(s.get("letterInfo", {}))
    return values


def short(text, n=230):
    text = text.strip()
    return text if len(text) <= n else text[:n].rstrip() + "…"


def edit_description(old, new):
    a, b = old.split(), new.split()
    parts = []
    for op, i, j, k, l in SequenceMatcher(None, a, b).get_opcodes():
        if op == "equal":
            continue
        before, after = " ".join(a[i:j]), " ".join(b[k:l])
        if (
            op == "replace"
            and before.rstrip(".,;:") == b[k].rstrip(".,;:")
            and l > k + 1
        ):
            after = " ".join(b[k + 1 : l])
            op = "insert"
        if op == "insert":
            parts.append(f"added “{short(after)}”")
        elif op == "delete":
            parts.append(f"removed “{short(before)}”")
        else:
            parts.append(f"replaced “{short(before)}” with “{short(after)}”")
    if not parts or len(parts) > 3:
        return "We revised the passage quoted below."
    return "We " + " and ".join(parts) + ("" if parts[-1].endswith(".”") else ".")


def changes(s, i):
    old, new = s["base"][i].strip(), s["blocks"][i].strip()
    if old == new:
        return f"Current text: “{short(new)}”"
    if not new:
        return f"Removed “{short(old)}”."
    start = 0
    while start < min(len(old), len(new)) and old[start] == new[start]:
        start += 1
    offset = max(new.rfind(mark, 0, start) for mark in ".!?。！？") + 1
    return f"Revised text: “{short(new[offset:] or new)}”"


def plan(s):
    groups = {}
    for r in s["rows"]:
        if r["kind"] == "comment":
            groups.setdefault(r["source"], []).append(r)
    items = []
    for src in sorted(groups, key=lambda k: (k != "E1", not k.startswith("E"))):
        label = (
            "Response to the Editor / Associate Editor"
            if src == "E1"
            else (
                "Response to Editor " + src
                if src.startswith("E")
                else (
                    "Response to Reviewer #" + src[1:]
                    if src.startswith("R")
                    else (
                        "Response to the Editorial Office " + src
                        if src.startswith("O")
                        else "Unassigned comments"
                    )
                )
            )
        )
        used = set()
        unnumbered = 0
        for r in groups[src]:
            if not r["num"]:
                unnumbered += 1
            code = ("E" if src == "E1" else src) + "." + (r["num"] or f"U{unnumbered}")
            unique = code
            n = 2
            while unique in used:
                unique = f"{code}-{n}"
                n += 1
            used.add(unique)
            evidence = []
            for q in r["requirements"]:
                t = s["tasks"][q["task"]]
                for link in t["links"]:
                    if link.isdecimal():
                        i = int(link)
                        action = changes(s, i)
                        if s["blocks"][i] != s["base"][i]:
                            line = edit_description(s["base"][i], s["blocks"][i])
                        else:
                            line = f"Please see paragraph {i+1} of the working manuscript, quoted below."
                        evidence.append(
                            (line, action, f"Working manuscript, paragraph {i+1}")
                        )
                    else:
                        name = s["docs"][link]["name"]
                        evidence.append(
                            (
                                f"The relevant material is in {name}.",
                                f"Supporting file: {name}",
                                name,
                            )
                        )
                if t["ok"] and t["reason"].strip() and not t["links"]:
                    evidence.append(("", "Explanation provided in the response.", ""))
            evidence = list(dict.fromkeys(evidence))
            items.append(
                dict(
                    id=r["id"],
                    source=src,
                    heading=label,
                    code=unique,
                    comment=r["text"],
                    reply=(
                        r["reply"]
                        if r["reply"].strip()
                        else "\n".join(e[0] for e in evidence if e[0])
                    ),
                    existing=bool(r["reply"].strip()),
                    approved=r["approved"],
                    changes="\n".join(dict.fromkeys(e[1] for e in evidence)),
                    location="; ".join(dict.fromkeys(e[2] for e in evidence if e[2])),
                )
            )
    return items


def summary(s):
    return [
        f"Paragraph {i+1}. " + changes(s, i)
        for i, (a, b) in enumerate(zip(s["base"], s["blocks"]))
        if a.strip() != b.strip()
    ]


def missing(info):
    return [
        FIELDS[k]
        for k in ("title", "authors", "journal", "number", "round", "date", "author")
        if not info.get(k, "").strip()
    ]


def node(tag, **attrs):
    e = OxmlElement("w:" + tag)
    for k, v in attrs.items():
        e.set(qn("w:" + k), str(v))
    return e


def letter(s, issues):
    info = metadata(s)
    items = plan(s)
    edits = summary(s)
    draft = bool(
        issues
        or missing(info)
        or not s["coverage"]
        or any(not i["changes"] for i in items)
    )
    ref = Document(TEMPLATE) if TEMPLATE.exists() else None
    d = Document()
    if ref:
        for part, source in [
            (d.styles.element, ref.styles.element),
            (d.part.numbering_part.element, ref.part.numbering_part.element),
        ]:
            part[:] = [deepcopy(n) for n in source]
        for attr in (
            "page_width",
            "page_height",
            "left_margin",
            "right_margin",
            "top_margin",
            "bottom_margin",
            "footer_distance",
            "header_distance",
        ):
            setattr(d.sections[0], attr, getattr(ref.sections[0], attr))
    else:
        d.styles["Normal"].font.name = "Times New Roman"
        d.styles["Normal"].font.size = Pt(12)

    def para(i, text, anchor=None):
        if ref:
            proto = ref.paragraphs[i]
            xml = deepcopy(proto._p)
            xml.attrib.clear()
            for child in list(xml):
                if child.tag != qn("w:pPr"):
                    xml.remove(child)
            d._element.body.insert(-1, xml)
            p = Paragraph(xml, d)
            run = p.add_run(text)
            template = next((r for r in proto.runs if r.text.strip()), None)
            if template is not None and template._r.rPr is not None:
                run._r.insert(0, deepcopy(template._r.rPr))
        else:
            p = d.add_paragraph(
                text,
                style=(
                    "Title"
                    if i == 0
                    else (
                        "Heading 1"
                        if i in (17, 22, 62)
                        else "Heading 2" if i in (18, 25) else "Normal"
                    )
                ),
            )
            if i in (17, 22):
                p.paragraph_format.page_break_before = True
            run = p.runs[0]
        if anchor:
            link = node("hyperlink", anchor=anchor)
            link.append(run._r)
            p._p.append(link)
        return p

    def heading(i, text, k):
        p = para(i, text)
        p._p.insert(1, node("bookmarkStart", id=k, name=f"section{k}"))
        p._p.append(node("bookmarkEnd", id=k))

    def field(k):
        return info.get(k, "").strip() or "[" + FIELDS[k] + "]"

    if draft:
        d.sections[0].header.paragraphs[0].text = "DRAFT  •  Author review required"
    foot = d.sections[0].footer.paragraphs[0]
    foot.alignment = 1
    foot.add_run("Page ")
    foot._p.append(node("fldSimple", instr="PAGE"))
    para(0, "Response to Reviewers")
    para(1, field("title"))
    para(2, "Authors: " + field("authors"))
    para(3, "Journal: " + field("journal") + " | Manuscript ID: " + field("number"))
    para(4, "Revision round: " + field("round") + " | Date: " + field("date"))
    if s["intro"].strip():
        para(6, s["intro"])
    else:
        para(5, "Dear Editor and Reviewers,")
        para(
            6,
            "Thank you for the opportunity to revise our manuscript. We appreciate your careful review. Our responses follow each comment below.",
        )
    if edits:
        para(7, "The main revisions are summarized as follows:")
        for line in edits[:3]:
            para(8, line)
    para(11, "Contents:")
    sections = list(dict.fromkeys(i["heading"] for i in items))
    for k, title in enumerate(sections + ["Conclusion"], 1):
        para(13, title, f"section{k}")
    for k, title in enumerate(sections, 1):
        group = [i for i in items if i["heading"] == title]
        editor = group[0]["source"].startswith("E")
        heading(17 if editor else 22, title, k)
        for item in group:
            code = item["code"]
            if not editor:
                para(24, "Comment " + code).paragraph_format.keep_with_next = True
            if ref:
                xml = deepcopy(ref.tables[0 if editor else 1]._tbl)
                d._element.body.insert(-1, xml)
                table = Table(xml, d)
                for element in xml.iter():
                    for attr in list(element.attrib):
                        if attr.endswith(("}paraId", "}textId")):
                            del element.attrib[attr]
            else:
                table = d.add_table(rows=2, cols=1)
                table.style = "Table Grid"
                table.cell(0, 0)._tc.get_or_add_tcPr().append(
                    node("shd", fill="D7D7D7")
                )
            caption = (
                "Editor / Associate Editor Comment"
                if editor
                else "Reviewer Comment" if item["source"].startswith("R") else "Comment"
            )
            for j, text in enumerate((caption + "  |  " + code, item["comment"])):
                cell = table.cell(j, 0)
                p = cell.paragraphs[0]
                rpr = deepcopy(p.runs[0]._r.rPr) if p.runs else None
                p.clear()
                run = p.add_run(text)
                if rpr is not None:
                    run._r.insert(0, rpr)
                if not j:
                    run.bold = True
            para(
                18 if editor else 25, "Response " + code + ":"
            ).paragraph_format.keep_with_next = True
            para(19 if editor else 26, item["reply"] or "[Missing response]")
            para(
                20 if editor else 27, "Changes made:"
            ).paragraph_format.keep_with_next = True
            details = para(
                21 if editor else 28,
                (item["changes"] or "[Revision details required]")
                + ("\nLocation: " + item["location"] if item["location"] else ""),
            )
            details.alignment = 0
    heading(62, "Conclusion", len(sections) + 1)
    if s["ending"].strip():
        para(63, s["ending"])
    else:
        para(63, "We thank the editor and reviewers for their constructive feedback.")
        para(65, "Thank you for considering our revised manuscript.")
        para(73, "Yours sincerely,")
        para(74, field("author"))
        for i, k in enumerate(("email", "unit", "address"), 75):
            if info.get(k):
                para(i, ("Email: " if k == "email" else "") + info[k])
    return d
