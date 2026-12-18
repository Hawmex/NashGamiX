"""Freeze the installed wheel and the generic x64 build of CBC."""

import sys
from importlib.metadata import distribution
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

sys.path.insert(0, SPECPATH)

from windows_notices import write_notices

app = distribution("nashgamix")
cbc = distribution("cbcbox").locate_file("cbcbox/cbc_dist")
license_file = Path(SPECPATH).parent / "LICENSE"

data = [
    (str(license_file), "."),
    (str(cbc / "bin"), "cbcbox/cbc_dist/bin"),
    (str(cbc / "share/doc"), "cbcbox/cbc_dist/share/doc"),
    *collect_data_files("nashgamix"),
    *copy_metadata("nashgamix"),
]

analysis = Analysis(
    [str(app.locate_file("nashgamix/__main__.py"))],
    binaries=collect_dynamic_libs("z3"),
    datas=data,
    hiddenimports=["cbcbox"],
)

# The wheel installer can record an absolute path on the build machine.
assets = [
    entry
    for entry in analysis.datas
    if Path(entry[0]).name not in {"direct_url.json", "uv_cache.json"}
]

write_notices(Path(DISTPATH), analysis.pure, analysis.binaries)

EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    analysis.binaries,
    assets,
    name=f"NashGamiX-{app.version}-windows-x64",
    console=True,
    upx=False,
    icon="NONE",
)
