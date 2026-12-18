"""Check the two published distributions and smoke-test the wheel from the index."""

import argparse
import hashlib
import json
import subprocess
import sys
import time
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

FILE_HOSTS = {
    "test.pypi.org": "test-files.pythonhosted.org",
    "pypi.org": "files.pythonhosted.org",
}


def fetch_wheel(host, version, wheel, hashes):
    """Allow for index propagation, but never install mismatched files."""

    endpoint = f"https://{host}/pypi/nashgamix/{version}/json"

    for attempt in range(12):
        if attempt:
            time.sleep(5)

        try:
            with urlopen(endpoint, timeout=15) as response:
                release = json.load(response)

            if release["info"]["version"] != version:
                raise ValueError(f"{host} returned the wrong release.")

            files = {item["filename"]: item for item in release["urls"]}

            for name in hashes.keys() & files.keys():
                item = files[name]

                if item["yanked"] or item["digests"]["sha256"] != hashes[name]:
                    raise ValueError(f"{host} has a yanked or mismatched file: {name}")

            if not hashes.keys() <= files.keys():
                continue

            url = files[wheel]["url"]
            parts = urlsplit(url)

            if parts.scheme != "https" or parts.netloc != FILE_HOSTS[host]:
                raise ValueError(f"Unexpected wheel URL from {host}.")

            with urlopen(url, timeout=30) as response:
                data = response.read()

            if hashlib.sha256(data).hexdigest() != hashes[wheel]:
                raise ValueError(f"Downloaded wheel differs from the build: {wheel}")

            return data
        except HTTPError as error:
            if error.code not in {404, 429} and error.code < 500:
                raise
        except (URLError, TimeoutError):
            continue

    raise TimeoutError(f"Could not retrieve both distributions for {version} from {host}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument("host", choices=FILE_HOSTS)

    args = parser.parse_args()
    version = tomllib.loads(Path("pyproject.toml").read_text("utf-8"))["project"]["version"]
    wheel = f"nashgamix-{version}-py3-none-any.whl"
    hashes = {}

    for name in (wheel, f"nashgamix-{version}.tar.gz"):
        with (Path("dist") / name).open("rb") as file:
            hashes[name] = hashlib.file_digest(file, "sha256").hexdigest()

    with TemporaryDirectory() as directory:
        path = Path(directory) / wheel

        path.write_bytes(fetch_wheel(args.host, version, wheel, hashes))

        def run(*args):
            subprocess.run([sys.executable, "-m", *args], cwd=directory, check=True)

        run("pip", "install", "--index-url", "https://pypi.org/simple/", str(path))
        run("pip", "check")
        run("nashgamix", "--version")
        run("nashgamix", "--example", "morra", "--solver", "matrix", "--verify", "--no-input")


if __name__ == "__main__":
    main()
