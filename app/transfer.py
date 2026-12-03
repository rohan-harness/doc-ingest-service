"""Shared transfer area (managed NFS / Filestore mount).

Rendered previews and thumbnails produced by the async workers are written to a
shared filesystem that every replica mounts at the same path. Serving a preview
means reading the rendered artifact back out of that mount for a given document.
"""

import os


class TransferArea:
    def __init__(self, mount: str) -> None:
        self._mount = mount

    def _doc_dir(self, tenant_id: str, doc_id: str) -> str:
        return os.path.join(self._mount, tenant_id, doc_id)

    def _safe_child_path(self, tenant_id: str, doc_id: str, name: str) -> str:
        directory = self._doc_dir(tenant_id, doc_id)
        candidate = os.path.realpath(os.path.join(directory, name))
        base = os.path.realpath(directory)
        try:
            if os.path.commonpath([candidate, base]) != base:
                raise FileNotFoundError(name)
        except ValueError:
            raise FileNotFoundError(name)
        return candidate

    def write_preview(self, tenant_id: str, doc_id: str, name: str, data: bytes) -> None:
        directory = self._doc_dir(tenant_id, doc_id)
        os.makedirs(directory, exist_ok=True)
        path = self._safe_child_path(tenant_id, doc_id, name)
        with open(path, "wb") as handle:
            handle.write(data)

    def read_preview(self, tenant_id: str, doc_id: str, name: str) -> bytes:
        path = self._safe_child_path(tenant_id, doc_id, name)
        with open(path, "rb") as handle:
            return handle.read()
