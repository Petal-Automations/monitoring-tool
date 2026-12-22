"""Copy all files between the private storage and a tar archive.

python -m app.core.file_backup export > files.tar
python -m app.core.file_backup import < files.tar
"""

import shutil
import sys
import tarfile
import tempfile
from typing import IO, cast

from app.core.storage import get_storage

TYPE = "WORKPULSE.content_type"


def export(target: IO[bytes]) -> int:
    count = 0
    with tarfile.open(fileobj=target, mode="w|", format=tarfile.PAX_FORMAT) as archive:
        for file in get_storage().every_file():
            entry = tarfile.TarInfo(file.key)
            entry.size, entry.mtime = file.size, int(file.changed_at.timestamp())
            entry.pax_headers = {TYPE: file.content_type}
            with file.body as body:
                archive.addfile(entry, cast(IO[bytes], body))
            count += 1
    return count


def restore(source: IO[bytes]) -> int:
    count = 0
    storage = get_storage()
    with tarfile.open(fileobj=source, mode="r|") as archive:
        for entry in archive:
            content = archive.extractfile(entry)
            if content is None:
                raise SystemExit(f"{entry.name} is not a file")
            # The upload has to go back in the content, which a stream cannot.
            with tempfile.SpooledTemporaryFile(max_size=8_000_000) as whole:
                shutil.copyfileobj(content, whole)
                whole.seek(0)
                storage.put(entry.name, whole, content_type=entry.pax_headers[TYPE])
            count += 1
    return count


def main() -> None:
    match sys.argv[1:]:
        case ["export"]:
            count = export(sys.stdout.buffer)
        case ["import"]:
            get_storage().create_bucket()
            count = restore(sys.stdin.buffer)
        case _:
            raise SystemExit(__doc__)
    print(f"{count} files", file=sys.stderr)


if __name__ == "__main__":
    main()
