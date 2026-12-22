"""Launch independent local checkouts with private application state and no inherited secrets."""
import argparse
import json
import os
import re
import stat
import sys
from pathlib import Path

_SOURCE = Path(__file__).resolve().parents[1]
_BASE = Path.home() / "Library" / "Application Support" / "PureStudio" / "Workspaces"
_PACKAGES = ("dashboard", "seo_engine", "ad_swipe", "antidetect", "autopilot",
             "mobile_bot", "outreach_crm", "site_auditor", "video_factory")


def _directory(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Workspace directory must belong to this account with mode 0700.")
    return path


def _path(name):
    if not re.fullmatch("[a-z][a-z0-9_-]{1,39}", name):
        raise ValueError("Choose a 2–40 character lowercase workspace identifier.")
    return _BASE / name


def _copy_source(root):
    # Explicit package and extension allowlist. No .env, SQLite, profiles, keys,
    # uploads, provider configuration, tests, logs, or links to the source tree.
    for package in _PACKAGES:
        source = _SOURCE / package
        target = root / package
        if source.is_symlink() or not (source/"__init__.py").is_file():
            raise ValueError("Missing or linked source package.")
        target.mkdir(mode=0o700)
        for item in source.iterdir():
            if not (item.suffix == ".py" or (package == "dashboard" and item.suffix in (".css",".html",".js"))
                    or (package == "ad_swipe" and item.name == "extract.js")):
                continue
            if not stat.S_ISREG(item.lstat().st_mode):
                raise ValueError("Source links and special files are not supported.")
            (target/item.name).write_bytes(item.read_bytes())
    # Bootstrap uses this file to populate settings. Never copy user edits to it.
    (root/"seo_engine"/"config.example.json").write_text("{}\n")


def create(name, port):
    root = _path(name)
    if not 8001 <= port <= 65535:
        raise ValueError("Choose a dedicated port between 8001 and 65535.")
    _BASE.mkdir(parents=True, mode=0o700, exist_ok=True)
    _directory(_BASE)
    for existing in _BASE.iterdir():
        if existing.is_dir() and not existing.is_symlink() and (existing/"workspace.json").is_file():
            if json.loads((existing/"workspace.json").read_text())["port"] == port:
                raise ValueError("Workspace port already assigned.")
    root.mkdir(mode=0o700)
    for child in ("home", "data", "tmp"):
        (root/child).mkdir(mode=0o700)
    _copy_source(root)
    (root/"workspace.json").write_text(json.dumps({"name":name,"port":port}))
    return root


def _environment(root):
    # No inherited provider keys, auth configuration, browser profile or Python paths.
    return {"PATH": os.defpath + ":/usr/local/bin:/opt/homebrew/bin",
            "LANG": "en_US.UTF-8", "HOME": str(root/"home"), "TMPDIR": str(root/"tmp"),
            "PURESTUDIO_WORKSPACE": root.name}


def _launch(name, action, arguments):
    root = _path(name)
    _directory(_BASE)
    _directory(root)
    for folder in (*_PACKAGES, "data", "home", "tmp"):
        _directory(root/folder)
    info = json.loads((root/"workspace.json").read_text())
    if info["name"] != name or type(info["port"]) != int or not 8001 <= info["port"] <= 65535:
        raise ValueError("Invalid workspace metadata.")
    os.chdir(root)
    boot = "import sys,os;sys.path.insert(0,os.getcwd());"
    if action == "team":
        boot += "from dashboard.governance import main;main()"
    else:
        boot += "from dashboard.workspace import serve;serve()"
        arguments = [str(info["port"])]
    os.execve(sys.executable, [sys.executable, "-I", "-c", boot, *arguments], _environment(root))


def serve():
    from dashboard import governance
    from seo_engine import store
    if store.ROOT != Path.cwd() / "data":
        raise RuntimeError("Refusing to open the wrong data root.")
    with governance._database():
        pass
    import uvicorn
    from dashboard.app import app
    from video_factory import DATA
    if DATA != store.ROOT:
        raise RuntimeError("Inconsistent workspace data root.")
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), proxy_headers=False, access_log=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("init", "team", "serve"):
        cmd = commands.add_parser(action)
        cmd.add_argument("name")
        if action == "init":
            cmd.add_argument("--port", type=int, required=True)
            cmd.add_argument("--owner", default="owner")
        if action == "team":
            cmd.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.command == "init":
            if not sys.stdin.isatty():
                parser.error("Use an interactive terminal for owner setup.")
            create(args.name, args.port)
            _launch(args.name, "team", ["setup", args.owner])
        else:
            _launch(args.name, args.command, getattr(args, "arguments", []))
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
