"""Create a consistent, private local backup without changing live versions."""

from datetime import datetime
from contextlib import closing
import sqlite3
from app_server import DB


def backup():
    if not DB.is_file():
        raise SystemExit("请先启动工作台并创建项目")
    folder = DB.parent / "backups"
    folder.mkdir(exist_ok=True)
    dest = folder / datetime.now().strftime("revisedesk-%Y%m%d-%H%M%S-%f.sqlite3")
    with closing(sqlite3.connect(DB)) as src, closing(sqlite3.connect(dest)) as dst:
        src.backup(dst)
        if dst.execute("pragma integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("备份完整性检查失败")
        print(dest)


if __name__ == "__main__":
    backup()
