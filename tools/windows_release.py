"""Package a clean, versioned Windows application checkout."""
import argparse
import hashlib
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from register.version import VERSION

APP_FILES = ("register/", "forms/", "codes/")
TOP_FILES = {"Start Aangan.bat", "Make desktop shortcut.bat", "Pilot drill.bat", "tools/pilot_drill.py",
             "config.example.ini", "README.md", "LICENSE", "requirements.txt"}


def release(out, tag):
    if tag != f"v{VERSION}":
        raise ValueError(f"The release tag must be v{VERSION}.")
    out.mkdir(parents=True, exist_ok=True)
    zip_path = out / f"Aangan-{tag}-Windows.zip"
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    with ZipFile(zip_path, "w", ZIP_DEFLATED) as archive:
        for name in tracked:
            if name == "register/dictionary/nepal_drugs.csv":
                continue  # never package the bulk DDA snapshot
            if name in TOP_FILES or name.startswith(APP_FILES):
                archive.write(ROOT / name, f"Aangan-{tag}/{name}")
    with zip_path.open("rb") as built:
        checksum = hashlib.file_digest(built, "sha256").hexdigest()
    zip_path.with_suffix(".zip.sha256").write_text(f"{checksum}  {zip_path.name}\n", encoding="ascii")
    return zip_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tag")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    print(release(args.output, args.tag))
