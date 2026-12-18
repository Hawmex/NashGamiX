# Releasing NashGamiX

Run the commands below from the **package repository**. Its root contains
`pyproject.toml`, `tools/` and [`.github/workflows/release.yml`](.github/workflows/release.yml).
The paper is a separate repository. No release job reads or changes it.

| Trigger | Result |
| --- | --- |
| **Actions → Release → Run workflow** | Build, test and retain downloadable artifacts. No publication, even if you select a tag. |
| Push a tag such as `v0.1.1` | Run all checks, publish to TestPyPI, verify, publish to PyPI, verify again, then create the GitHub Release. |

## Before the first tag

1. Commit the workflow and package files on the default branch. The workflow
   filename registered with both [trusted publishers](https://docs.pypi.org/trusted-publishers/using-a-publisher/)
   must be `release.yml`. Use the package repository owner and name, with the
   environment `testpypi` on TestPyPI and `pypi` on PyPI.
2. Allow release tags under both environments' deployment rules. Restrict who
   can create or change `v*` tags. For a human checkpoint after TestPyPI,
   configure required reviewers for `pypi`. Without an approval rule, successful
   tag builds proceed automatically.
3. Run **Release** manually from the default branch. Download `release-assets`
   from the run, extract it, and try the executable with `--gui`. This also
   checks that your repository allows the pinned actions.

Only the two publishing jobs can request OpenID Connect tokens. They use the
[PyPA publishing action](https://github.com/pypa/gh-action-pypi-publish)
with the existing environments. No PyPI password or API token is needed.
The final job uses GitHub's built-in token with `contents: write`.

## Publish a version

Set `project.version` in `pyproject.toml` to a new canonical public version.
Commit and push the reviewed changes before tagging. For the initial `0.1.1`
release, verify the current commit and push only its annotated tag.

~~~sh
git status --short
git log -1 --oneline
git tag -a v0.1.1 -m "NashGamiX 0.1.1"
git push origin refs/tags/v0.1.1
~~~

Use the matching tag for each later version. A mismatch fails before upload.
A tag such as `v0.2.0rc1` **also publishes to both indexes** and marks the
GitHub Release as a prerelease. Use a manual run for a rehearsal.

## What the workflow checks

1. Build the source distribution and its wheel once. Run strict Twine checks
   and save both files as `python-dist`.
2. Install the wheel with its test dependencies on Ubuntu and Windows with
   Python 3.12 and 3.13. Run dependency checks, Ruff, pytest, and a CLI solve
   outside the checkout. Compare exact methods on Ubuntu with Python 3.13.
3. In parallel, freeze the same wheel on Windows x64 with Python 3.13.
   Check its version, bundled CBC, all three solvers and PDF export.
4. After each upload, compare both SHA-256 digests against the
   [index release metadata](https://docs.pypi.org/api/json/). Download the
   wheel, check its bytes before installation, resolve dependencies from
   PyPI, and run a verified Morra example in a fresh job.
5. Check the asset hashes and the tag's commit. [Create the GitHub Release](https://cli.github.com/manual/gh_release_create)
   with generated notes, the wheel, source distribution, unsigned Windows x64
   executable, `LICENSE.txt`, `THIRD-PARTY-NOTICES.txt` and `SHA256SUMS.txt`.

If a verification or GitHub Release job fails, inspect the logs and use
**Re-run failed jobs** to keep successful uploads intact. If an upload failed
partway, inspect the index before retrying. Never move a published tag or
reuse an uploaded filename for different bytes. For a corrected build,
increment the version and create a fresh tag.

## Reproduce the build locally

Use a clean checkout, an empty `dist/` directory and an active Python 3.13
virtual environment. These commands create local files only.

~~~sh
python -m pip install build twine ".[test]"
python -m ruff check .
python -m ruff format --check .
python -m pytest -q -W error
python tests/compare_sympy.py --repeats 3
python -m build
python -m twine check --strict dist/*
~~~

For the Windows build, use PowerShell and a separate x64 environment. The
`release/` directory must be empty or absent. The wheel and source archive
must come from the same build.

~~~powershell
py -3.13 -m venv .venv-freeze
$python = ".\.venv-freeze\Scripts\python.exe"
& $python -m pip install -r tools/windows-requirements.txt (Get-Item dist/*.whl).FullName
& $python -m pip check
& $python tools/build_windows.py dist release
Get-FileHash release/*.exe -Algorithm SHA256
& (Get-Item release/*.exe).FullName --gui
~~~

Compare the displayed digest with `release/SHA256SUMS.txt`. Running the
executable without arguments opens the terminal menu. Review the bundled
licenses when changing the freeze dependencies or the CBC build.

## Appendix A

The paper preserves the initial release's game files, CLI invocations and
outputs. Future package releases leave that snapshot alone. To reproduce it
deliberately, activate an environment with the initial release installed and
run `python ../paper/scripts/run-appendix-a.py` from the package repository.
This rewrites the snapshot in the sibling `paper/` checkout. Review its diff
and compile `main.typ` there before committing any changes to the paper.
