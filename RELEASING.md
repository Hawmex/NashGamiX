# Releasing NashGamiX

PyPI hosts the Python package installed by `pip`. GitHub Releases distributes the Windows
executable. The executable runs the terminal menu, accepts the same CLI arguments
and opens the local editor with `--gui`. The Python wheel also provides the API.

Use PowerShell 7.4+ from `package/` in a clean checkout of the tested commit.
Use a fresh shell with no `PYTHONPATH`. The commands below target Windows x64
and CPython 3.13. The package supports Python 3.12 and later. Run each block in
order, stop on errors and keep the same shell for the variables. Only sections
4 and 5 send files or tags to public services.

## 1. Prepare and test

For each new version, update `project.version` in `pyproject.toml` and the
source-tree fallback in `src/nashgamix/cli.py`. Commit both changes before
tagging. Review existing release workflows so that pushing a tag cannot cause
a second upload. Confirm you can publish `nashgamix` on the target indexes.

~~~powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$version = py -3.13 -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])"
$tag = "v$version"
$dist = Join-Path $PWD.Path "dist\$version"
if (Test-Path $dist) { throw "Use a fresh build directory. Already exists at $dist" }
New-Item -ItemType Directory -Path $dist | Out-Null
$work = Join-Path $env:TEMP "nashgamix-$([guid]::NewGuid())"
py -3.13 -m venv "$work\test"
$test = "$work\test\Scripts\python.exe"
& $test -m pip install --upgrade pip
& $test -m pip install ".[test]" build twine
& $test -m pip check
& $test -m ruff check .
& $test -m ruff format --check .
& $test -m pytest -q -W error
& $test -m nashgamix --version
~~~

Repeat the tests in a separate Python 3.12 environment. The backend tests
expand with the installed solvers. For a paper release, run the following
from the full checkout and review any regenerated files before tagging.

~~~powershell
& $test tests\compare_sympy.py --repeats 3
$env:PATH = "$work\test\Scripts;$env:PATH"
& $test ..\paper\scripts\run-appendix-a.py
typst compile ..\paper\main.typ "$work\NashGamiX.pdf"
git diff -- ..\paper
~~~

## 2. Build the two PyPI distributions

[Build](https://build.pypa.io/en/stable/) creates a source archive and builds
the wheel from it. [Twine](https://twine.readthedocs.io/en/stable/#twine-check)
checks metadata and README rendering. Install the wheel in a separate
environment to catch missing examples or web assets.

~~~powershell
$wheel = "$dist\nashgamix-$version-py3-none-any.whl"
$source = "$dist\nashgamix-$version.tar.gz"
& $test -m build --outdir $dist
& $test -m twine check --strict $wheel $source
py -3.13 -m venv "$work\wheel"
$installed = "$work\wheel\Scripts\python.exe"
& $installed -m pip install $wheel
& $installed -m pip install --no-deps --force-reinstall --no-index --find-links $dist "nashgamix==$version"
& $installed -m pip check
& $installed -m nashgamix --version
& $installed -m nashgamix --list-examples
& $installed -m nashgamix --example morra --solver matrix --verify --no-input
~~~

The second install selects the local wheel by name so its metadata omits
the machine-specific file URL. Expect seven examples and a passing verification. Use
the exact same two files for TestPyPI and PyPI. Never upload `dist/*` because
this directory also holds Windows files.

## 3. Build and verify Windows x64

Use the clean wheel environment on Windows. The commands below assume the
standard Windows `venv` directory layout. The following
[PyInstaller](https://pyinstaller.org/en/stable/usage.html) build keeps the
console for the CLI and packages the web assets, games, Z3 libraries, generic
CBC distribution and licence files. A clean environment avoids bundling
unrelated optional solvers. The launcher calls
[freeze_support](https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html#multi-processing)
before parsing arguments so the solver and PDF worker processes start correctly.

~~~powershell
& $installed -m pip install "pyinstaller==6.22.3"
$stem = "NashGamiX-$version-windows-x64"
$exe = "$dist\$stem.exe"
$cbc = & $installed -c "from pathlib import Path; import cbcbox; print(Path(cbcbox.__file__).parent / 'cbc_dist')"
$opts = @(
    '--onefile', '--console', '--noupx', '--noconfirm', '--icon', 'NONE'
    '--name', $stem
    '--specpath', "$work\freeze"
    '--workpath', "$work\freeze\work"
    '--distpath', $dist
    '--copy-metadata', 'nashgamix'
    '--add-data', "$($PWD.Path)\LICENSE:."
    '--collect-data', 'nashgamix'
    '--collect-binaries', 'z3'
    '--hidden-import', 'cbcbox'
    '--add-data', "$cbc\bin:cbcbox/cbc_dist/bin"
    '--add-data', "$cbc\share\doc:cbcbox/cbc_dist/share/doc"
    'src\nashgamix\__main__.py'
)
& $installed -m PyInstaller @opts
& $exe --version
& $exe --list-examples
& $exe --list-backends
& $exe --example morra --solver bimatrix --no-input --verify
& $exe --example morra --solver matrix --no-input --verify
& $exe --example morra --solver tensor --no-input --verify -o "$work\morra.pdf"
& $exe --gui
~~~

Test the executable alone on a clean Windows x64 machine or a fresh folder
without Python or external solvers on the search path. Confirm CBC appears,
solve Morra with all three solvers, export text and PDF and close the local
server with Ctrl+C. Launch without arguments to test the terminal menu.
If you sign the executable, sign it before the final test and checksums.

Save `THIRD-PARTY-NOTICES.txt` in `$dist` for the actual dependency versions.
Record the installed packages with `& $installed -m pip list` and review
their redistribution terms and any source availability obligations for Python,
the bundled wheels and native libraries, including CBC and its runtime DLLs.
Keep the NashGamiX licence separate. For 0.1.1 the Windows build used
PuLP 4.3.1 and cbcbox 2.929. Check the directory layout again after upgrades.

~~~powershell
$notices = "$dist\THIRD-PARTY-NOTICES.txt"
$license = "$dist\LICENSE.txt"
Copy-Item -LiteralPath .\LICENSE -Destination $license
$assets = @($exe, $wheel, $source, $license, $notices)
$hashes = "$dist\SHA256SUMS.txt"
Get-FileHash -Algorithm SHA256 -LiteralPath $assets | ForEach-Object {
    '{0}  {1}' -f $_.Hash.ToLowerInvariant(), (Split-Path $_.Path -Leaf)
} | Set-Content -Encoding ascii -LiteralPath $hashes
Get-Content $hashes
~~~

## 4. Publish to PyPI

The commands below are public uploads. [TestPyPI](https://packaging.python.org/en/latest/guides/using-testpypi/)
has separate accounts and tokens. Use the correct [API token](https://pypi.org/help/#apitoken)
at each hidden password prompt, including the `pypi-` prefix. Prefer a
project-scoped token once the project exists. Never put tokens in commands,
source files or logs.

~~~powershell
& $test -m twine upload --repository testpypi --username __token__ $wheel $source
~~~

Check both hashes and the rendered description on TestPyPI. Install the exact
test wheel with dependencies already installed from PyPI, keeping the indexes
separate.

~~~powershell
& $installed -m pip install --index-url https://test.pypi.org/simple/ --only-binary=:all: --no-deps --force-reinstall "nashgamix==$version"
& $installed -m pip check
& $installed -m nashgamix --example morra --solver matrix --verify --no-input
~~~

After approval, use the production token. Verify the resulting page, both
hashes and an installation from PyPI. [PyPI filenames cannot be reused](https://docs.pypi.org/publishing/troubleshooting/).
For a corrected release, choose a new version and rebuild.

~~~powershell
& $test -m twine upload --repository pypi --username __token__ $wheel $source
py -3.13 -m venv "$work\public"
$public = "$work\public\Scripts\python.exe"
& $public -m pip install --index-url https://pypi.org/simple/ "nashgamix==$version"
& $public -m pip check
& $public -m nashgamix --version
~~~

For CI, [Trusted Publishing](https://docs.pypi.org/trusted-publishers/)
can replace the manual Twine uploads. Configure the repository, workflow and
environment on each index, pass the tested distributions to the release job
and grant `id-token: write` only to that job. Use a protected production
environment. Choose one upload method for each index.

## 5. Publish the Windows build on GitHub

Use the repository clone containing the tested commit and an authenticated
[GitHub CLI](https://cli.github.com/manual/gh_release_create). Check the remote,
the intended commit and the working tree. Replace `OWNER/REPOSITORY` below.
If an existing workflow publishes from tags, follow it instead of creating
a second release.

~~~powershell
$repo = 'OWNER/REPOSITORY'
gh auth status
git remote get-url origin
git status --short
git log -1 --oneline
$commit = git rev-parse --verify HEAD
git ls-remote --tags origin "refs/tags/$tag"
~~~

Run this block only for a new tag. Review and push the tested commit first.

~~~powershell
git tag -a $tag $commit -m "NashGamiX $version"
git push origin "refs/tags/$tag"
~~~

Verify the remote tag points to the tested commit. Create a draft and review
the release notes. Include the Windows architecture, how to launch the editor,
the bundled CBC backend and the signature status. Download the draft assets
and compare their hashes before publishing.

~~~powershell
git fetch origin "refs/tags/$tag"
$tagCommit = git rev-parse --verify 'FETCH_HEAD^{commit}'
if (!$commit -or $tagCommit -ne $commit) { throw 'Unexpected release commit' }
gh release create $tag @assets $hashes --repo $repo --verify-tag --draft --title "NashGamiX $version" --generate-notes
gh release view $tag --repo $repo --web
~~~

After reviewing the draft, [publish it](https://cli.github.com/manual/gh_release_edit).

~~~powershell
gh release edit $tag --repo $repo --draft=false
~~~

## Hosting the GUI

The executable already serves the editor on `127.0.0.1`. The current
server checks the local host and origin, spawns native solver processes
and stores PDF previews in memory. A static upload would leave the editor
without its API. A future [Vercel Python](https://vercel.com/docs/functions/runtimes/python)
deployment would need a request handler, portable solver binaries, shared
expiring preview storage, resource limits and appropriate access controls.
Keep the local checks in place for the distributed desktop version.
