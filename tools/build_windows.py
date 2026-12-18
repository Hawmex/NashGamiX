"""Build a Windows release from a tested wheel and source distribution."""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path
from sysconfig import get_platform
from tempfile import TemporaryDirectory
from zipfile import ZipFile

TOOLS = Path(__file__).resolve().parent


def verify_wheel(wheel, app):
    """Prevent accidentally freezing a stale install, including one with the same version."""

    with ZipFile(wheel) as archive:
        for name in archive.namelist():
            if name.endswith("/") or name.endswith(".dist-info/RECORD"):
                continue

            if archive.read(name) != app.locate_file(name).read_bytes():
                raise ValueError(f"Installed file differs from {wheel.name}: {name}")

        license_file = f"nashgamix-{app.version}.dist-info/licenses/LICENSE"

        # A Windows checkout may use CRLF even when the wheel was built on Linux.
        if (
            archive.read(license_file).splitlines()
            != (TOOLS.parent / "LICENSE").read_bytes().splitlines()
        ):
            raise ValueError("The wheel and checkout have different licenses.")


def smoke_test(exe, version, directory):
    """Run outside the checkout with no external solver on the search path."""

    windows = Path(os.environ["SYSTEMROOT"])
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join(map(str, (windows / "System32", windows)))

    for key in ("PYTHONHOME", "PYTHONPATH", "CBCBOX_BUILD", "CBCBOX_VERBOSE"):
        env.pop(key, None)

    def run(*args):
        result = subprocess.run(
            [exe, *args],
            cwd=directory,
            env=env,
            timeout=120,
            capture_output=True,
            encoding="utf-8",
        )

        if result.returncode:
            raise RuntimeError(f"Failed to run {args}: {result.stderr or result.stdout}")

        return result

    if run("--version").stdout.strip() != f"nashgamix {version}":
        raise RuntimeError("The executable reports the wrong version.")

    if "cbc" not in run("--list-backends").stdout.splitlines():
        raise RuntimeError("Bundled CBC is missing.")

    pdf = directory / "morra.pdf"

    for solver in ("matrix", "bimatrix", "tensor"):
        options = ["-o", pdf] if solver == "tensor" else []
        result = run("--example", "morra", "--solver", solver, "--no-input", "--verify", *options)

        if "Verification: passed" not in result.stderr:
            raise RuntimeError(f"{solver} failed verification: {result.stderr}")

    if not pdf.read_bytes().startswith(b"%PDF-"):
        raise RuntimeError("PDF export failed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument("dist", type=Path, help="directory with the wheel and source archive")
    parser.add_argument("release", type=Path, help="empty directory for the GitHub assets")

    args = parser.parse_args()
    output = args.release.resolve()

    if get_platform() != "win-amd64":
        parser.error("Use a Windows x64 Python interpreter.")

    if output.exists() and any(output.iterdir()):
        parser.error(f"Choose an empty release directory: {output}")

    app = distribution("nashgamix")
    wheel = args.dist / f"nashgamix-{app.version}-py3-none-any.whl"
    source = args.dist / f"nashgamix-{app.version}.tar.gz"

    if not source.is_file() or not wheel.is_file():
        parser.error(f"Expected {wheel.name} and {source.name} in {args.dist}")

    verify_wheel(wheel, app)

    with TemporaryDirectory() as temp:
        work = Path(temp)

        subprocess.run(
            [
                sys.executable,
                "-m",
                "PyInstaller",
                "--workpath",
                work / "build",
                "--distpath",
                output,
                TOOLS / "windows.spec",
            ],
            check=True,
        )

        smoke_test(output / f"NashGamiX-{app.version}-windows-x64.exe", app.version, work)

    shutil.copyfile(TOOLS.parent / "LICENSE", output / "LICENSE.txt")
    shutil.copy(wheel, output)
    shutil.copy(source, output)

    files = sorted(output.iterdir())

    with (output / "SHA256SUMS.txt").open("x", encoding="ascii", newline="\n") as checksums:
        for path in files:
            with path.open("rb") as file:
                digest = hashlib.file_digest(file, "sha256").hexdigest()

            checksums.write(f"{digest}  {path.name}\n")


if __name__ == "__main__":
    main()
