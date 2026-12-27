"""Opt-in installation for the verified, editable Windows build only."""

import ast
import hashlib
import os
from pathlib import Path
import stat

SPEECH_SHA256 = "78a60b3f1e26e046896c70cbec8f24f5837b567aafd3b6e20f7acca25a3c0de9"
MODULES = ("__init__.py", "promises.py")


def plain(path, directory=False):
    mode = path.lstat()
    if getattr(mode, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("link")
    if not (stat.S_ISDIR(mode.st_mode) if directory else stat.S_ISREG(mode.st_mode)):
        raise ValueError("type")


def patched(original):
    if hashlib.sha256(original).hexdigest() != SPEECH_SHA256:
        raise ValueError("version")
    lines = original.decode("utf-8").splitlines(keepends=True)
    tree = ast.parse(original)
    hooks = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            continue
        call = node.value
        if not isinstance(call.func, ast.Attribute) or call.func.attr != "notify":
            continue
        args = {kw.arg: kw.value for kw in call.keywords}
        if "final" in args:
            event = 'if end and text: _bazar_emit("final", text)'
        elif isinstance(args.get("mic"), ast.Constant) and args["mic"].value in {"on", "off"}:
            event = '_bazar_emit("' + args["mic"].value + '")'
        else:
            continue
        hooks[node.end_lineno] = " " * node.col_offset + event + "\n"
    if len(hooks) != 3:
        raise ValueError("signature")
    for pos in sorted(hooks, reverse=True):
        lines.insert(pos, hooks[pos])
    lines.append('''
# Optional numeric-only bridge for Otvechay Za Bazar.
try:
    from bazar_link import emit as _bazar_emit
    _bazar_emit("off")
except Exception:
    def _bazar_emit(*args):
        pass
''')
    result = "".join(lines).encode()
    compile(result, "speech.py", "exec")
    return result


def install(executable):
    """No downloads, executable launches, or changes to the running process."""
    executable = Path(os.path.abspath(executable))
    if executable.name.casefold() != "Читаю чат.exe".casefold():
        raise ValueError("launcher")
    app = executable.parent / "app"
    for parent in (*reversed(app.parents), app):
        plain(parent, True)
    script = app / "speech.py"
    for path in (executable, script, app / "main.py", app / "index.html"):
        plain(path)
    if os.path.lexists(app / "main.pyc") or os.path.lexists(app / "speech.pyc"):
        raise ValueError("compiled")
    launcher = executable.read_bytes()
    if "main.py".encode("utf-16-le") not in launcher or "main.pyc".encode("utf-16-le") in launcher:
        raise ValueError("entry")
    if "Читаю чат" not in (app / "index.html").read_text("utf-8"):
        raise ValueError("host")
    folder = app / "bazar_link"
    backup = app / "speech.py.pre-bazar"
    temporary = app / "speech.py.bazar-new"
    original = script.read_bytes()
    modules = {name: (Path(__file__).parent / "bazar_link" / name).read_bytes() for name in MODULES}
    continuing = os.path.lexists(backup)
    if continuing:
        plain(backup)
        saved = backup.read_bytes()
        if patched(saved) == original:
            plain(folder, True)
            for name, data in modules.items():
                plain(folder / name)
                if (folder / name).read_bytes() != data:
                    raise ValueError("modified")
            return False
        if saved != original:
            raise ValueError("modified")
    updated = patched(original)
    if not continuing and any(os.path.lexists(item) for item in (folder, temporary)):
        raise ValueError("occupied")
    for name, data in modules.items():
        compile(data, name, "exec")
    def create_or_verify(path, content):
        if continuing and os.path.lexists(path):
            plain(path)
            if path.read_bytes() != content:
                raise ValueError("changed")
            return
        with path.open("xb") as file:
            file.write(content)

    create_or_verify(backup, original)
    if continuing and os.path.lexists(folder):
        plain(folder, True)
        if set(os.listdir(folder)) - set(MODULES):
            raise ValueError("occupied")
    else:
        folder.mkdir()
    for name, data in modules.items():
        create_or_verify(folder / name, data)
    create_or_verify(temporary, updated)
    if script.read_bytes() != original or backup.read_bytes() != original:
        raise ValueError("changed")
    os.replace(temporary, script)
    return True
