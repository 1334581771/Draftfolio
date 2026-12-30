"""Project-specific files. SQLite remains the transaction log and recovery source."""

import io, json, os, re, subprocess, uuid, zipfile, shutil
from datetime import datetime
from pathlib import Path
from revision import check


def root(db):
    saved = db.execute("SELECT value FROM preferences WHERE key='root'").fetchone()
    return (
        Path(saved[0])
        if saved
        else Path(db.execute("pragma database_list").fetchone()[2]).parent
        / "DraftfolioProjects"
    )


def pick():
    check(os.name == "nt", "请手动输入目录")
    script = """Add-Type -AssemblyName System.Windows.Forms
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$dialog=New-Object System.Windows.Forms.FolderBrowserDialog
$dialog.Description='Draftfolio - Select workspace folder'
$owner=New-Object System.Windows.Forms.Form
$owner.TopMost=$true
try { if ($dialog.ShowDialog($owner) -eq 'OK') { [Console]::Write($dialog.SelectedPath) } }
finally { $dialog.Dispose(); $owner.Dispose() }"""
    return subprocess.check_output(
        [
            str(
                Path(os.environ["SystemRoot"])
                / "System32/WindowsPowerShell/v1.0/powershell.exe"
            ),
            "-NoProfile",
            "-STA",
            "-Command",
            script,
        ],
        creationflags=subprocess.CREATE_NO_WINDOW,
    ).decode("utf-8-sig")


def parent(path):
    p = Path(path)
    check(p.is_absolute() and not str(p).startswith("\\\\"), "请选择本机绝对路径")
    p = p.resolve()
    try:
        p.mkdir(parents=True, exist_ok=True)
        probe = p / (".draftfolio-" + uuid.uuid4().hex)
        with probe.open("xb"):
            pass
        probe.unlink()
    except OSError:
        raise ValueError("目录不可写，请选择其他位置") from None
    return p


def clean(name):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name).strip(". ")[:72] or "Project"


def current(db, pid):
    rec = db.execute("SELECT path FROM folders WHERE pid=?", (pid,)).fetchone()
    return Path(rec[0]) if rec else None


def safe(folder, *parts):
    path = folder.joinpath(*parts)
    check(path.resolve().is_relative_to(folder.resolve()), "项目目录中存在外部链接")
    return path


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name("." + uuid.uuid4().hex + ".tmp")
    try:
        with temp.open("xb") as f:
            f.write(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def sync(db, pid, location=None):
    folder = current(db, pid)
    name, desc = db.execute(
        "SELECT name,summary FROM projects LEFT JOIN descriptions USING(pid) WHERE pid=?",
        (pid,),
    ).fetchone()
    previous = folder
    if location is not None or not folder:
        base = parent(location or root(db))
        if folder and base == folder.parent and folder.is_dir():
            return folder
        check(
            not folder or not base.is_relative_to(folder), "请选择原项目目录之外的位置"
        )
        folder = base / (clean(name) + "-" + pid[:10])
        if folder.exists():
            folder = base / (folder.name + "-" + uuid.uuid4().hex[:6])
        folder.mkdir()
        # A user may choose a parent inside a source repository.
        atomic(folder / ".gitignore", b"*\n")
        if previous and previous.is_dir():
            old = safe(previous, "Exports")
            if old.is_dir():
                check(
                    not any(
                        x.is_symlink() or not x.resolve().is_relative_to(old.resolve())
                        for x in old.rglob("*")
                    ),
                    "导出目录中存在外部链接",
                )
                shutil.copytree(old, folder / "Exports")
        db.execute("INSERT OR REPLACE INTO folders VALUES(?,?)", (pid, str(folder)))
    check(folder.is_dir(), "工作目录不可用，请重新连接磁盘或更换项目目录")
    last = db.execute("SELECT max(v) FROM versions WHERE pid=?", (pid,)).fetchone()[0]
    for v, event, created in db.execute(
        "SELECT v,event,created FROM versions WHERE pid=? ORDER BY v", (pid,)
    ):
        dest = safe(folder, "History", f"v{v:06d}.json")
        if v != last and dest.is_file():
            continue
        state = json.loads(
            db.execute(
                "SELECT state FROM versions WHERE pid=? AND v=?", (pid, v)
            ).fetchone()[0]
        )
        for role, f in state["docs"].items():
            out = safe(
                folder,
                "Originals",
                clean(role) + "-" + f["hash"][:12] + "-" + clean(f["name"]),
            )
            if not out.exists():
                raw = db.execute(
                    "SELECT body FROM originals WHERE pid=? AND hash=?",
                    (pid, f["hash"]),
                ).fetchone()[0]
                atomic(out, raw)
        atomic(
            dest,
            json.dumps(
                dict(version=v, event=event, created=created, state=state),
                ensure_ascii=False,
                indent=2,
            ).encode(),
        )
    s = state
    atomic(
        safe(folder, "Working", "manuscript.txt"),
        "\n\n".join(s["blocks"]).encode("utf-8-sig"),
    )
    atomic(
        safe(folder, "Working", "responses.txt"),
        "\n\n".join(
            f"{r['source']} {r['text']}\n{r['reply']}"
            for r in s["rows"]
            if r["kind"] == "comment"
        ).encode("utf-8-sig"),
    )
    atomic(
        safe(folder, "project.json"),
        json.dumps(
            dict(pid=pid, name=name, summary=desc, version=last),
            ensure_ascii=False,
            indent=2,
        ).encode(),
    )
    safe(folder, "Exports").mkdir(exist_ok=True)
    return folder


def output(db, pid, v, data, archive=False):
    folder = current(db, pid) or sync(db, pid)
    check(folder.is_dir(), "工作目录不可用，请先更换目录")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    dest = safe(folder, "Exports", f"v{v}-{stamp}")
    dest.mkdir(parents=True)
    if archive:
        atomic(dest / "Draftfolio.zip", data)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for entry in z.namelist():
                atomic(safe(dest, entry), z.read(entry))
    else:
        atomic(dest / "Response_to_Reviewers.docx", data)
    return data
