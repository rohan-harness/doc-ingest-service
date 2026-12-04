"""Runtime configuration.

Values are resolved from the process environment. Nothing here has a usable
default for a real deployment: the service is expected to run next to a secrets
backend and several managed backends, and it refuses to start if the wiring is
incomplete. Names are intentionally backend-neutral so the same image can be
pointed at different environments by the platform layer.
"""

import os


class ConfigError(RuntimeError):
    pass


def _req(name: str) -> str:
    v = os.environ.get(name)
    if v is None or v == "":
        raise ConfigError(f"missing required setting: {name}")
    return v


def _opt(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    return v if (v is not None and v != "") else default


class Settings:
    def __init__(self) -> None:
        # --- secrets backend (resolved before any other dependency) ---
        self.kv_addr = _req("SVC_KV_ADDR")
        self.kv_token = _req("SVC_KV_TOKEN")
        self.kv_mount = _opt("SVC_KV_MOUNT", "kv")
        self.kv_path = _opt("SVC_KV_PATH", "doc-ingest/runtime")

        # --- object store (blob originals) ---
        self.blob_bucket = _req("BLOB_BUCKET")
        self.blob_project = _opt("BLOB_PROJECT")
        self.blob_url_ttl = int(_opt("BLOB_URL_TTL", "300"))

        # --- async job bus ---
        self.bus_project = _req("BUS_PROJECT")
        self.bus_topic = _opt("BUS_TOPIC", "ingest-jobs")
        # Push subscription authentication: both the expected OIDC audience and
        # the service account email used by the push subscription are required.
        # Without these the push endpoint cannot authenticate its caller.
        self.bus_push_audience = _req("BUS_PUSH_AUD")  # expected OIDC audience
        self.bus_push_sa = _req("BUS_PUSH_SA")  # expected OIDC email

        # --- metadata store ---
        self.meta_dsn = _req("META_DSN")

        # --- cache / coordination ---
        self.cache_url = _req("CACHE_URL")

        # --- shared transfer area (managed NFS mount for rendered previews) ---
        self.xfer_mount = _req("XFER_MOUNT")

        # --- token issuance ---
        self.token_ttl = int(_opt("SVC_TOKEN_TTL", "3600"))
        self.token_issuer = _opt("SVC_TOKEN_ISS", "doc-ingest")


def load() -> "Settings":
    return Settings()
