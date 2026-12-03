"""Object store adapter (Cloud Storage).

Original document bytes are encrypted in-process and uploaded under a
tenant-scoped object name. Reads are handed out as time-limited signed URLs so
clients fetch straight from the bucket without proxying bytes through here.
"""

import datetime

from google.cloud import storage
from google.oauth2 import service_account


class BlobStore:
    def __init__(self, settings, cipher, sa_json: str | None = None) -> None:
        self._cipher = cipher
        self._url_ttl = settings.blob_url_ttl
        if sa_json:
            import json

            creds = service_account.Credentials.from_service_account_info(
                json.loads(sa_json)
            )
            self._client = storage.Client(
                project=settings.blob_project, credentials=creds
            )
        else:
            self._client = storage.Client(project=settings.blob_project)
        self._bucket = self._client.bucket(settings.blob_bucket)

    def put(self, object_name: str, data: bytes) -> None:
        blob = self._bucket.blob(object_name)
        blob.upload_from_string(self._cipher.seal(data))

    def signed_url(self, object_name: str) -> str:
        blob = self._bucket.blob(object_name)
        return blob.generate_signed_url(
            version="v4",
            expiration=datetime.timedelta(seconds=self._url_ttl),
            method="GET",
        )
