"""Build a standalone Windows executable with its local UI and source-side extension."""

import argparse
import os
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("dist"))
    parser.add_argument("--work", type=Path, default=Path("build"))
    args = parser.parse_args()
    if sys.platform != "win32" or sys.maxsize < 2**32:
        raise SystemExit("Use 64-bit Python on Windows.")
    root = Path(__file__).resolve().parent
    work, out = args.work.resolve(), args.out.resolve()
    work.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PYINSTALLER_CONFIG_DIR=str(work / "cache"), PYTHONDONTWRITEBYTECODE="1")
    cmd = [
        sys.executable, "-B", "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed",
        "--disable-windowed-traceback", "--noupx", "--name", "OtvechayZaBazar",
        "--icon", str(root / "web" / "icon.ico"), "--version-file", str(root / "version.txt"),
        "--workpath", str(work / "tmp"), "--specpath", str(work), "--distpath", str(out),
        "--add-data", f"{root / 'web'}:web",
    ]
    for file in ("__init__.py", "promises.py"):
        cmd += ["--add-data", f"{root / 'bazar_link' / file}:bazar_link"]
    subprocess.run([*cmd, str(root / "app.py")], env=env, cwd=root, check=True)


if __name__ == "__main__":
    main()
