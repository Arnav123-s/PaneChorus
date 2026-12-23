"""Build PaneChorus and its installer for the system this runs on, into ``release``.

    python installer/build.py [--version 1.2.0] [--out release]

Needs ``npm run build`` and ``pip install -r backend/requirements-dev.txt`` first. Windows also needs Inno Setup 6. The result:
PaneChorus-setup.exe, PaneChorus.dmg or panechorus.deb. ``backend/panechorus/updates.py`` looks for exactly these names.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from panechorus import __version__, companion  # noqa: E402
from panechorus.updates import BUNDLE, FILES, LINUX_HOME, numbers  # noqa: E402

EXTRAS = {
    "win32": ["--windowed", "--collect-all", "uiautomation", "--hidden-import", "keyring.backends.Windows"],
    "linux": ["--collect-submodules", "Xlib", "--hidden-import", "keyring.backends.SecretService"],
    "darwin": ["--windowed", "--osx-bundle-identifier", BUNDLE, "--hidden-import", "keyring.backends.macOS"],
}


def run(*command: str | Path) -> None:
    subprocess.run([str(part) for part in command], check=True, cwd=ROOT)


def package(version: str, test: dict[str, str], work: Path) -> Path:
    """The app with everything it needs, in a folder. That starts faster than one big file, which has to unpack itself every time."""
    (work / "release.json").write_text(json.dumps({"version": version, **test}), encoding="utf-8")
    picture = work / "icon.png"
    companion.icon(1024).save(picture)
    data = [(ROOT / "dist", "ui"), (ROOT / "backend/panechorus/pets.json", "panechorus"), (work / "release.json", "panechorus")]
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--name", "PaneChorus", "--icon", picture, "--paths", ROOT / "backend",
        *[part for source, to in data for part in ("--add-data", f"{source}{os.pathsep}{to}")],
        *EXTRAS[sys.platform], "--distpath", work / "app", "--workpath", work / "build", "--specpath", work, ROOT / "backend/app.py")
    return work / "app" / ("PaneChorus.app" if sys.platform == "darwin" else "PaneChorus")


def windows(app: Path, version: str, work: Path, out: Path) -> None:
    companion.icon(256).save(work / "icon.ico", sizes=[(size, size) for size in (16, 24, 32, 48, 64, 128, 256)])
    places = [Path(os.environ.get(base, "")) / "Inno Setup 6/ISCC.exe" for base in ("ProgramFiles(x86)", "ProgramFiles")]
    compiler = shutil.which("iscc") or next((str(place) for place in places if place.exists()), None)
    if not compiler:
        sys.exit("Inno Setup 6 is missing: https://jrsoftware.org/isdl.php")
    run(compiler, "/Qp", f"/DVersion={version}", f"/DApp={app}", f"/DIcon={work / 'icon.ico'}", f"/O{out}", ROOT / "installer/windows.iss")


def mac(app: Path, version: str, work: Path, out: Path) -> None:
    info = app / "Contents/Info.plist"
    for key in ("CFBundleShortVersionString", "CFBundleVersion"):
        run("plutil", "-replace", key, "-string", version, info)
    run("plutil", "-insert", "LSUIElement", "-bool", "true", info)  # it shows itself at the top of the screen, not in the Dock
    for folder in ("Desktop", "Documents", "Downloads"):
        run("plutil", "-insert", f"NS{folder}FolderUsageDescription", "-string", "Agents work with files here when you ask them to.", info)
    run("codesign", "--force", "--deep", "--sign", "-", app)
    run("codesign", "--verify", "--deep", "--strict", app)
    disk = work / "disk"
    disk.mkdir()
    run("ditto", app, disk / app.name)
    (disk / "Applications").symlink_to("/Applications")  # to drag it there
    for attempt in range(5):  # the disk service of macOS is sometimes busy with the last image
        if subprocess.run(["hdiutil", "create", "-volname", "PaneChorus", "-srcfolder", str(disk), "-ov", "-format", "UDZO", str(out / FILES["mac"])]).returncode == 0:
            return
        subprocess.run(["sleep", "5"])
    sys.exit("The disk image could not be made.")


def linux(app: Path, version: str, work: Path, out: Path) -> None:
    tree = work / "deb"
    shutil.copytree(app, tree / LINUX_HOME.relative_to("/"), symlinks=True)
    for folder in ("DEBIAN", "usr/bin", "usr/share/applications", "usr/share/icons/hicolor/256x256/apps"):
        (tree / folder).mkdir(parents=True)
    (tree / "usr/bin/panechorus").symlink_to(LINUX_HOME / "PaneChorus")
    companion.icon(256).save(tree / "usr/share/icons/hicolor/256x256/apps/panechorus.png")
    (tree / "usr/share/applications/panechorus.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=PaneChorus\nComment=AI agents that work next to you\n"
        "Exec=/opt/panechorus/PaneChorus\nIcon=panechorus\nTerminal=false\nCategories=Utility;\n")
    size = sum(f.stat().st_size for f in tree.rglob("*") if f.is_file() and not f.is_symlink()) // 1024
    glibc = os.confstr("CS_GNU_LIBC_VERSION").split()[1]  # type: ignore[union-attr]  # what the parts were built against
    machine = subprocess.run(["dpkg", "--print-architecture"], capture_output=True, text=True, check=True).stdout.strip()
    (tree / "DEBIAN/control").write_text(
        f"Package: panechorus\nVersion: {version}\nArchitecture: {machine}\nInstalled-Size: {size}\nSection: utils\nPriority: optional\n"
        "Maintainer: PaneChorus <noreply@github.com>\nHomepage: https://github.com/Arnav123-s/PaneChorus\n"
        f"Depends: libc6 (>= {glibc}), libx11-6, at-spi2-core\nRecommends: pkexec | policykit-1, fonts-dejavu-core\n"
        "Description: AI agents that work next to you on your desktop\n Several agents, each with its own model and its own labelled cursor.\n")
    for path in [tree, *tree.rglob("*")]:
        if not path.is_symlink():
            path.chmod(0o755 if path.is_dir() or path.stat().st_mode & 0o100 else 0o644)
    run("dpkg-deb", "--root-owner-group", "-Zxz", "--build", tree, out / FILES["linux"])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", default=__version__)
    parser.add_argument("--test-server", default="", help="for check_update.py: look for new versions there instead of on GitHub")
    parser.add_argument("--out", type=Path, default=ROOT / "release")
    options = parser.parse_args()
    out = options.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if not re.fullmatch(r"\d+\.\d+\.\d+", options.version) or not numbers(options.version):
        sys.exit("A version looks like 1.2.0.")
    if not (ROOT / "dist/index.html").exists():
        sys.exit("Run npm run build first.")
    test = {"releases": f"{options.test_server}/latest", "downloads": f"{options.test_server}/download/"} if options.test_server else {}
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder).resolve()
        app = package(options.version, test, work)
        {"win32": windows, "darwin": mac, "linux": linux}[sys.platform](app, options.version, work, out)


if __name__ == "__main__":
    main()
