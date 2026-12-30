"""Render inline WordprocessingML for Draftfolio's exports and in-place DOCX patching."""

from copy import deepcopy
from difflib import SequenceMatcher
import re
from lxml import etree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
TOKENS = re.compile(r"[A-Za-z0-9’'-]+|\s+|.", re.S)


def _diff_runs(orig, current, *, mode, color, rev_counter, date_iso, base_rpr=None):
    root = etree.Element("runs", nsmap={"w": W[1:-1]})

    def emit(text, kind="equal"):
        if not text:
            return
        parent = root
        if mode == "track" and kind != "equal":
            parent = etree.SubElement(
                root,
                W + kind,
                {
                    W + "id": str(rev_counter[0]),
                    W + "date": date_iso,
                    W + "author": "Draftfolio",
                },
            )
            rev_counter[0] += 1
        run = etree.SubElement(parent, W + "r")
        if base_rpr is not None:
            props = deepcopy(base_rpr)
            run.append(props)
        else:
            props = None
        if mode == "marked" and kind == "ins":
            if props is None:
                props = etree.SubElement(run, W + "rPr")
            for existing_color in props.findall(W + "color"):
                props.remove(existing_color)
            etree.SubElement(props, W + "color", {W + "val": color})
        node = etree.SubElement(run, W + ("delText" if kind == "del" else "t"))
        node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        node.text = text

    if mode == "clean" or orig == current:
        emit(current)
    else:
        left, right = TOKENS.findall(orig), TOKENS.findall(current)
        for op, a, b, i, j in SequenceMatcher(
            None, left, right, autojunk=False
        ).get_opcodes():
            if mode == "track" and a < b and op != "equal":
                emit("".join(left[a:b]), "del")
            emit("".join(right[i:j]), "equal" if op == "equal" else "ins")
    return "".join(etree.tostring(child, encoding="unicode") for child in root)
