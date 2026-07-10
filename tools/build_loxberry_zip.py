#!/usr/bin/env python3
"""Build the installable LoxBerry ZIP for CalDAV Extended."""
import configparser
import hashlib
import pathlib
import shutil
import stat
import tempfile
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]


def write_file(z, path, archive_name):
    info = zipfile.ZipInfo(str(archive_name), date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    mode = 0o755 if path.stat().st_mode & stat.S_IXUSR else 0o644
    info.external_attr = (stat.S_IFREG | mode) << 16
    z.writestr(info, path.read_bytes())


def plugin_version() -> str:
    cp = configparser.ConfigParser()
    cp.read(ROOT / "loxberry" / "plugin.cfg")
    return cp["PLUGIN"]["VERSION"]


def build_zip(version=None) -> pathlib.Path:
    version = version or plugin_version()
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    out = dist / f"caldav_extended_service-{version}.zip"
    with tempfile.TemporaryDirectory() as tmp:
        stage = pathlib.Path(tmp) / "plugin"
        shutil.copytree(ROOT / "loxberry", stage)
        shutil.copy2(ROOT / "app.py", stage / "bin" / "app.py")
        shutil.copy2(ROOT / "requirements.txt", stage / "bin" / "requirements.txt")
        license_file = ROOT / "LICENSE"
        if not license_file.exists():
            license_file = ROOT.parents[0] / "LICENSE"
        if license_file.exists():
            shutil.copy2(license_file, stage / "LICENSE")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(stage.rglob("*")):
                if f.is_file():
                    if "__pycache__" in f.parts or f.suffix == ".pyc":
                        continue
                    write_file(z, f, f.relative_to(stage))
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    out.with_suffix(out.suffix + ".sha256").write_text(
        f"{digest}  {out.name}\n", encoding="ascii")
    return out


if __name__ == "__main__":
    print(build_zip())
