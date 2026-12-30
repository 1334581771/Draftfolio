"""Build the synthetic Word fixture without accessing local projects."""

from pathlib import Path
from docx import Document
from revision import prepare, export, base64


def build(folder):
    folder.mkdir(exist_ok=True)
    files = []
    for role, text in {
        "v0": "Nanoparticles\nTable 1. Size 80 nm",
        "v1": "Nanoparticles\nTable 1. Size 80 nm, PDI 0.15",
        "decision": "Editor:\n1. 请报告 PDI，并单独上传清稿\nReviewer #1:\n2. 请补充 PDI\nReviewer #2:\n4. 请报告粒径分布与 PDI\nReviewer #3:\n1. 请解释血清稳定性",
        "letter": "Reviewer #1:\nComment 2: 请补充 PDI\nResponse: Table 1 reports a PDI of 0.15.\nReviewer #2:\nComment 4: 请报告粒径分布与 PDI\nResponse: We added Figure 2.",
    }.items():
        d = Document()
        for line in text.splitlines():
            d.add_paragraph(line)
        path = folder / (role + ".docx")
        d.save(path)
        files.append(
            dict(
                role=role,
                name=path.name,
                data=base64.b64encode(path.read_bytes()).decode(),
            )
        )
    s, _ = prepare(files)
    assert len(s["rows"]) == 4 and len(s["tasks"]) == 6 and len(s["letter"]) == 2
    s["blocks"][1] = "Table 1. Particle size 80 nm, PDI 0.15."
    (folder / "example.zip").write_bytes(export(s, 1))


if __name__ == "__main__":
    build(Path("samples"))
