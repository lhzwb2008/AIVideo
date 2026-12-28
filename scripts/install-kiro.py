"""Find Kiro CLI on Windows or extract a verified MSI into vendor/kiro."""

from __future__ import annotations

import hashlib
import http.client
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


VERSION = "3.14.0"
URL = (
    f"https://prod.download.cli.kiro.dev/stable/{VERSION}/"
    "kiro-cli-x86_64-pc-windows-msvc.msi"
)
SIZE = 453517312
SHA256 = "19f15ce727b46d31112d7f47751b4b6de2f212659a45e451da7176284b29a2dc"
EXE = "kiro-cli.exe"
DEST = Path(__file__).resolve().parents[1] / "vendor" / "kiro"
MIB = 1024 * 1024


def find_cli() -> Path | None:
    candidates = [DEST / EXE]
    # Skip implicit current-directory searches and command shell shims.
    for item in os.get_exec_path():
        folder = Path(item.strip('"'))
        if folder.is_absolute():
            candidates.append(folder / EXE)
    if "ProgramFiles" in os.environ:
        candidates.append(Path(os.environ["ProgramFiles"]) / "Kiro-Cli" / EXE)
    if "LOCALAPPDATA" in os.environ:
        candidates.append(Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Kiro-Cli" / EXE)
    candidates.append(Path.home() / ".local" / "bin" / EXE)
    return next((path for path in candidates if path.is_file()), None)


def cli_version(path: Path) -> str:
    result = subprocess.run(
        [str(path), "--version"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=30,
        check=True,
    )
    version = re.search(rb"\d+\.\d+\.\d+", result.stdout)
    if not version:
        raise RuntimeError(f"Cannot identify Kiro CLI version at {path}")
    return version[0].decode("ascii")


def download(msi: Path) -> None:
    print(f"Downloading Kiro CLI {VERSION} ({SIZE / MIB:.1f} MiB)...", flush=True)
    deadline = time.monotonic() + 45 * 60
    digest = hashlib.sha256()
    received = 0
    for attempt in range(1, 5):
        request = urllib.request.Request(URL)
        if received:
            request.add_header("Range", f"bytes={received}-")
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                if response.status == 200:
                    # A CDN may ignore Range. Restart instead of appending twice.
                    received = 0
                    digest = hashlib.sha256()
                elif response.status != 206 or not response.headers.get(
                    "Content-Range", ""
                ).startswith(f"bytes {received}-"):
                    raise RuntimeError("Unexpected response to the Kiro MSI download.")
                last_update = time.monotonic()
                with msi.open("ab" if received else "wb") as output:
                    while chunk := response.read(MIB):
                        if time.monotonic() > deadline:
                            raise RuntimeError("Kiro download exceeded 45 minutes.")
                        if received + len(chunk) > SIZE:
                            raise RuntimeError("Kiro download exceeds the expected size.")
                        output.write(chunk)
                        digest.update(chunk)
                        received += len(chunk)
                        if time.monotonic() - last_update >= 5 or received == SIZE:
                            print(f"Downloaded {received / SIZE:.1%}", flush=True)
                            last_update = time.monotonic()
            if received < SIZE:
                raise OSError("Incomplete download")
            if digest.hexdigest() != SHA256:
                raise RuntimeError("Kiro MSI SHA-256 verification failed.")
            print("MSI size and SHA-256 verified.", flush=True)
            return
        except (OSError, http.client.HTTPException) as exc:
            if attempt == 4 or time.monotonic() >= deadline:
                raise RuntimeError(f"Kiro download failed: {exc}") from exc
            print(f"Download interrupted. Retrying ({attempt}/3)...", flush=True)
            time.sleep(2**attempt)


def extract_cli() -> Path:
    if DEST.exists():
        raise RuntimeError(f"Refusing to overwrite an existing directory: {DEST}")
    DEST.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="kiro-", dir=DEST.parent) as scratch:
        work = Path(scratch)
        msi = work / "kiro.msi"
        download(msi)
        image = work / "image"
        image.mkdir()
        msiexec = Path(os.environ["SystemRoot"]) / "System32" / "msiexec.exe"
        print("Extracting a project-local copy of Kiro CLI...", flush=True)
        subprocess.run(
            [str(msiexec), "/a", str(msi), "/qn", "/norestart", f"TARGETDIR={image}"],
            check=True,
            timeout=600,
        )
        executables = list(image.rglob(EXE))
        if len(executables) != 1:
            raise RuntimeError(f"Expected one {EXE} in the MSI image, got {len(executables)}.")
        folder = executables[0].parent
        # An administrative image may also contain a copy of the MSI.
        for package in folder.glob("*.msi"):
            package.unlink()
        if cli_version(folder / EXE) != VERSION:
            raise RuntimeError("Unexpected Kiro CLI version in the extracted MSI.")
        folder.rename(DEST)
    return DEST / EXE


def main() -> int:
    if sys.platform != "win32" or len(sys.argv) != 1:
        print("Usage on Windows: python scripts/install-kiro.py", file=sys.stderr)
        return 2
    try:
        cli = find_cli() or extract_cli()
        print(f"Kiro CLI: {cli}")
        print(f"Version: {cli_version(cli)}")
        return 0
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Kiro CLI setup failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
