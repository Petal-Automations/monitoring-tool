"""Encrypt backups, keep them in a bucket of their own, and bring them back.

python -m app.worker.backup send database.dump    encrypt and store a file under the current time
python -m app.worker.backup send-files            the same for all screenshots and reports
python -m app.worker.backup prune                 delete what is older than WP_BACKUP_KEEP_DAYS
python -m app.worker.backup list
python -m app.worker.backup fetch KEY TARGET      needs the private key in WP_BACKUP_IDENTITY

Files are encrypted with age (https://age-encryption.org). The server knows only the public key, so
that someone who takes over the server cannot read old backups.
"""

import re
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING

import boto3
import pyrage
from botocore.config import Config
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

NAME = re.compile(r"^workpulse/(\d{4}-\d\d-\d\dT\d\d-\d\d-\d\dZ)/[\w.-]+\.age$")
TIME = "%Y-%m-%dT%H-%M-%SZ"


class BackupSettings(BaseSettings):
    """Apart from the other settings: only the backup job knows this bucket."""

    model_config = SettingsConfigDict(env_prefix="WP_BACKUP_", env_ignore_empty=True)

    bucket: str
    endpoint_url: str | None = None
    region: str = "us-east-1"
    access_key: SecretStr
    secret_key: SecretStr
    # The public key, which begins with age1.
    recipient: str | None = None
    identity: SecretStr | None = None
    keep_days: int = Field(default=30, ge=1, le=3650)


class Backups:
    def __init__(self) -> None:
        self.settings = BackupSettings()

    @cached_property
    def client(self) -> "S3Client":
        s = self.settings
        client: S3Client = boto3.client(
            "s3",
            endpoint_url=s.endpoint_url,
            region_name=s.region,
            aws_access_key_id=s.access_key.get_secret_value(),
            aws_secret_access_key=s.secret_key.get_secret_value(),
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )
        return client

    def send(self, file: Path, now: datetime) -> str:
        if self.settings.recipient is None:
            raise SystemExit("WP_BACKUP_RECIPIENT is missing")
        if file.stat().st_size == 0:
            raise SystemExit(f"{file} is empty")
        recipient = pyrage.x25519.Recipient.from_str(self.settings.recipient)
        key = f"workpulse/{now.strftime(TIME)}/{file.name}.age"
        with tempfile.TemporaryDirectory(dir=file.parent) as folder:
            encrypted = Path(folder) / "encrypted"
            pyrage.encrypt_file(str(file), str(encrypted), [recipient])
            self.client.upload_file(str(encrypted), self.settings.bucket, key)
            stored = self.client.head_object(Bucket=self.settings.bucket, Key=key)
            if stored["ContentLength"] != encrypted.stat().st_size:
                raise SystemExit(f"{key} was not stored completely")
        return key

    def keys(self) -> dict[str, datetime]:
        """The backups of this program, and nothing else that is in the bucket."""
        found = {}
        pages = self.client.get_paginator("list_objects_v2")
        for page in pages.paginate(Bucket=self.settings.bucket, Prefix="workpulse/"):
            for entry in page.get("Contents", []):
                if match := NAME.match(entry["Key"]):
                    found[entry["Key"]] = datetime.strptime(match[1], TIME).replace(tzinfo=UTC)
        return found

    def prune(self, now: datetime) -> list[str]:
        """Delete old backups, but never the newest one, even if it is the last for a long time."""
        found = self.keys()
        limit = now - timedelta(days=self.settings.keep_days)
        newest = {
            max((k for k in found if k.endswith(f"/{name}")), key=lambda k: found[k])
            for name in {key.rpartition("/")[2] for key in found}
        }
        old = [key for key, made in found.items() if made < limit and key not in newest]
        for key in old:
            self.client.delete_object(Bucket=self.settings.bucket, Key=key)
        return old

    def fetch(self, key: str, target: Path) -> None:
        if self.settings.identity is None:
            raise SystemExit("WP_BACKUP_IDENTITY is missing")
        identity = pyrage.x25519.Identity.from_str(self.settings.identity.get_secret_value())
        with tempfile.TemporaryDirectory(dir=target.parent) as folder:
            encrypted = Path(folder) / "encrypted"
            self.client.download_file(self.settings.bucket, key, str(encrypted))
            pyrage.decrypt_file(str(encrypted), str(target), [identity])


def send_files(backups: Backups, now: datetime) -> str:
    from app.core.file_backup import export

    with tempfile.TemporaryDirectory() as folder:
        archive = Path(folder) / "files.tar"
        with archive.open("wb") as target:
            export(target)
        return backups.send(archive, now)


def main() -> None:
    backups, now = Backups(), datetime.now(UTC)
    match sys.argv[1:]:
        case ["send", file]:
            lines = [backups.send(Path(file), now)]
        case ["send-files"]:
            lines = [send_files(backups, now)]
        case ["prune"]:
            lines = backups.prune(now)
        case ["list"]:
            lines = sorted(backups.keys())
        case ["fetch", key, target]:
            backups.fetch(key, Path(target))
            lines = [target]
        case _:
            raise SystemExit(__doc__)
    sys.stdout.writelines(f"{line}\n" for line in lines)


if __name__ == "__main__":
    main()
