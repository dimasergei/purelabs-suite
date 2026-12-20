"""The macOS wheel is tagged x86_64 even though its ADB is universal."""
import hashlib
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import adbutils

ADB = Path(adbutils.__file__).parent / "binaries" / "adb"
SHA256 = "0e8bb380b1993eac9d2433a05d92a33035971cd25542b1c36b3537ddd6defe94"


def install():
    if not ADB.exists():
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run([sys.executable, "-m", "pip", "download", "--no-deps",
                            "--platform", "macosx_10_10_x86_64", "--only-binary=:all:",
                            "adbutils==2.12.0", "-d", folder], check=True)
            with zipfile.ZipFile(next(Path(folder).glob("*.whl"))) as archive:
                binary = archive.read("adbutils/binaries/adb")
            if hashlib.sha256(binary).hexdigest() != SHA256:
                raise RuntimeError("Unexpected adbutils binary")
            ADB.write_bytes(binary)
    ADB.chmod(0o755)
    subprocess.run([ADB, "version"], check=True)


if __name__ == "__main__":
    install()
