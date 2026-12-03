"""Restore the two BDG2 inputs at the revision recorded in data/download_record.json."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from urllib.request import Request, urlopen


def checksum(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def restore_inputs():
    data = Path(__file__).resolve().parent / "data"
    record = json.loads((data / "download_record.json").read_text(encoding="utf-8"))
    base = "https://media.githubusercontent.com/media/buds-lab/building-data-genome-project-2"
    for name in ("metadata", "electricity"):
        destination = data / f"{name}.csv"
        expected = record[f"{name}_sha256"]
        if destination.exists():
            if checksum(destination) != expected:
                raise SystemExit(f"Checksum mismatch for {destination}. Move the existing file aside before restoring it.")
        else:
            url = f"{base}/{record['source_commit']}/{record[f'{name}_source_path']}"
            request = Request(url, headers={"User-Agent": "CDS568-Group1/1.0"})
            with tempfile.NamedTemporaryFile(dir=data, delete=False) as tmp:
                temporary = Path(tmp.name)
            try:
                with urlopen(request, timeout=90) as remote, temporary.open("wb") as out:
                    shutil.copyfileobj(remote, out)
                if checksum(temporary) != expected:
                    raise SystemExit(f"Downloaded {name} does not match its recorded SHA-256.")
                os.replace(temporary, destination)
            finally:
                temporary.unlink(missing_ok=True)
        print(f"Verified {destination.name}  {expected}")


if __name__ == "__main__":
    restore_inputs()
