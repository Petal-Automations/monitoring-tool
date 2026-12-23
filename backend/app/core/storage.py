"""Private S3-compatible object storage. Nobody reaches an object without a signed address."""

import base64
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import IO, TYPE_CHECKING

import boto3
from boto3.exceptions import S3UploadFailedError
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import get_settings
from app.core.errors import ApiError

if TYPE_CHECKING:
    from botocore.response import StreamingBody
    from mypy_boto3_s3 import S3Client

# Every folder is named after an ID with 36 characters.
MIN_PREFIX = 37

StorageError = (BotoCoreError, ClientError, S3UploadFailedError)


def unavailable() -> ApiError:
    return ApiError(503, "storage_unavailable", "File storage is not available. Try again later.")


@dataclass(frozen=True)
class SignedUpload:
    url: str
    # The client has to send exactly these, because they are part of the signature.
    headers: dict[str, str]


@dataclass(frozen=True)
class StoredFile:
    key: str
    size: int
    changed_at: datetime
    content_type: str
    body: "StreamingBody"


class Storage:
    """Calls block, so async code has to run them in a thread. Signing needs no connection."""

    def __init__(self) -> None:
        s = get_settings()
        if s.s3_access_key is None or s.s3_secret_key is None:
            raise RuntimeError("object storage is not configured")
        self._bucket = s.s3_bucket
        access_key, secret_key = s.s3_access_key, s.s3_secret_key

        def client(endpoint: str | None) -> "S3Client":
            made: S3Client = boto3.client(
                "s3",
                endpoint_url=endpoint,
                region_name=s.s3_region,
                aws_access_key_id=access_key.get_secret_value(),
                aws_secret_access_key=secret_key.get_secret_value(),
                config=Config(
                    signature_version="s3v4",
                    s3={"addressing_style": "path"},
                    connect_timeout=5,
                    read_timeout=15,
                    retries={"max_attempts": 2},
                ),
            )
            return made

        self._client = client(s.s3_endpoint_url)
        # Signatures cover the host name, so they are made for the address that clients use.
        self._signer = client(s.s3_public_url or s.s3_endpoint_url)
        self._agent_signer = client(s.s3_agent_url) if s.s3_agent_url else self._signer

    def sign_upload(
        self, key: str, *, content_type: str, size: int, sha256: bytes, seconds: int
    ) -> SignedUpload:
        """An address for an agent that accepts exactly one content: this type, size and digest."""
        checksum = base64.b64encode(sha256).decode()
        url = self._agent_signer.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self._bucket,
                "Key": key,
                "ContentType": content_type,
                "ContentLength": size,
                "ChecksumSHA256": checksum,
            },
            ExpiresIn=seconds,
        )
        return SignedUpload(url, {"Content-Type": content_type, "x-amz-checksum-sha256": checksum})

    def put_file(self, key: str, path: Path, *, content_type: str) -> None:
        self._client.upload_file(
            str(path), self._bucket, key, ExtraArgs={"ContentType": content_type}
        )

    def put(self, key: str, content: IO[bytes], *, content_type: str) -> None:
        self._client.upload_fileobj(
            content, self._bucket, key, ExtraArgs={"ContentType": content_type}
        )

    def every_file(self) -> Iterator[StoredFile]:
        """For the backup. A file that is deleted in the meantime is left out."""
        pages = self._client.get_paginator("list_objects_v2").paginate(Bucket=self._bucket)
        for found in (found for page in pages for found in page.get("Contents", [])):
            try:
                answer = self._client.get_object(Bucket=self._bucket, Key=found["Key"])
            except self._client.exceptions.NoSuchKey:
                continue
            yield StoredFile(
                key=found["Key"],
                size=answer["ContentLength"],
                changed_at=answer["LastModified"],
                content_type=answer["ContentType"],
                body=answer["Body"],
            )

    def sign_download(self, key: str, *, seconds: int, file_name: str | None = None) -> str:
        """With a file name, a browser saves the object instead of opening it."""
        disposition = f'attachment; filename="{file_name}"' if file_name else "inline"
        return self._signer.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self._bucket,
                "Key": key,
                "ResponseCacheControl": "private, no-store",
                "ResponseContentDisposition": disposition,
            },
            ExpiresIn=seconds,
        )

    def read(self, key: str, *, limit: int) -> bytes | None:
        """The object, or None when there is none or it is larger than ``limit``."""
        try:
            response = self._client.get_object(Bucket=self._bucket, Key=key)
        except ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
                return None
            raise
        with response["Body"] as body:
            content = body.read(limit + 1)
        return content if len(content) <= limit else None

    def delete(self, keys: list[str]) -> None:
        """Delete objects. One that does not exist counts as deleted."""
        for start in range(0, len(keys), 1000):
            result = self._client.delete_objects(
                Bucket=self._bucket,
                Delete={"Objects": [{"Key": k} for k in keys[start : start + 1000]], "Quiet": True},
            )
            if errors := result.get("Errors"):
                raise ClientError(
                    {"Error": {"Code": errors[0].get("Code", ""), "Message": "not deleted"}},
                    "DeleteObjects",
                )

    def delete_folder(self, prefix: str) -> int:
        """Delete everything whose key begins with this, also what no row knows any more."""
        if len(prefix) < MIN_PREFIX or not prefix.endswith("/"):
            raise ValueError("this would delete the files of others")
        deleted = 0
        for page in self._client.get_paginator("list_objects_v2").paginate(
            Bucket=self._bucket, Prefix=prefix
        ):
            keys = [found["Key"] for found in page.get("Contents", [])]
            if keys:
                self.delete(keys)
                deleted += len(keys)
        return deleted

    def check(self) -> None:
        """Raise if the storage does not answer or the bucket is missing."""
        self._client.head_bucket(Bucket=self._bucket)

    def create_bucket(self) -> None:
        """For development and tests. Production gets its bucket from the infrastructure."""
        try:
            self._client.create_bucket(Bucket=self._bucket)
        except ClientError as error:
            if error.response["Error"]["Code"] not in (
                "BucketAlreadyOwnedByYou",
                "BucketAlreadyExists",
            ):
                raise


@lru_cache
def get_storage() -> Storage:
    return Storage()


def is_configured() -> bool:
    return get_settings().s3_access_key is not None
