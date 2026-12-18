"""Collect notices for the packages selected by PyInstaller without network access."""

import re
import sys
from importlib.metadata import distribution, packages_distributions
from pathlib import Path

NOTICE = re.compile(r"(license|licence|copying|notice|copyright)(\..*)?", re.IGNORECASE)


def notice_files(package):
    if package.name == "cbcbox":
        docs = package.locate_file("cbcbox/cbc_dist/share/doc")

        for component in sorted(docs.glob("coin-or-*")):
            for name in ("LICENSE", "AUTHORS"):
                if (component / name).is_file():
                    yield component / name

        return

    for path in sorted(package.files or []):
        if NOTICE.fullmatch(path.name) and "tests" not in path.parts:
            yield package.locate_file(path)


def write_notices(output, modules, binaries):
    mapping = packages_distributions()
    packages = set()

    for name, _, kind in (*modules, *binaries):
        if kind in {"PYMODULE", "EXTENSION"}:
            root = name.replace("\\", ".").split(".")[0]

            packages.update(mapping.get(root, ()))

    packages.discard("nashgamix")

    # Several projects ship the same licence. List all labels above one copy.
    notices = {}
    python = Path(sys.base_prefix) / "LICENSE.txt"
    notices[python.read_text(encoding="utf-8-sig").strip()] = [f"CPython {sys.version.split()[0]}"]

    for name in sorted(packages, key=str.lower):
        package = distribution(name)
        paths = list(notice_files(package))

        # Z3's Windows wheel omits the licence included in windows-notices.txt.
        if not paths and name != "z3-solver":
            raise ValueError(f"No licence found for {name} {package.version}")

        for path in paths:
            try:
                text = path.read_text(encoding="utf-8-sig")
            except UnicodeDecodeError:
                text = path.read_text(encoding="latin-1")

            relative = path.relative_to(package.locate_file(""))

            notices.setdefault(text.strip(), []).append(f"{name} {package.version} / {relative}")

    supplemental = Path(__file__).with_name("windows-notices.txt")

    with (output / "THIRD-PARTY-NOTICES.txt").open("w", encoding="utf-8", newline="\n") as file:
        file.write(supplemental.read_text(encoding="utf-8"))
        file.write(f"\nZ3 solver {distribution('z3-solver').version}\n")

        for text, labels in notices.items():
            file.write("\n" + "=" * 72 + "\n")
            file.write("\n".join(labels))
            file.write(f"\n\n{text}\n")
