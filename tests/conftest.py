"""Test bootstrap: stub out off-path external SDKs and set required env vars
so ``app`` imports cleanly without a live Vault / GCS / Postgres / Redis.

None of these stubs touch the authorization code under test; they only make
``build_app()`` assemble offline so the real ``preview`` handler, the real
``TransferArea``, and the real ``Deps`` dataclass are importable.
"""

import base64
import os
import sys
import tempfile
import types


def _install_stub(modname, attrs):
    mod = types.ModuleType(modname)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules[modname] = mod
    return mod


class _AnyClient:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, _):
        return _AnyClient()

    def __call__(self, *a, **k):
        return _AnyClient()


class _KVv2:
    def read_secret_version(self, path=None, mount_point=None):
        return {
            "data": {
                "data": {
                    "jwt_rsa_private": _TEST_PRIV.decode(),
                    "jwt_rsa_public": _TEST_PUB.decode(),
                    "blob_key_b64": base64.b64encode(b"\x00" * 32).decode(),
                }
            }
        }


class _KV:
    v2 = _KVv2()


class _Secrets:
    kv = _KV()


class _VaultClient:
    def __init__(self, *a, **k):
        self.secrets = _Secrets()

    def is_authenticated(self):
        return True


def _generate_keypair():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    pub = key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return priv, pub


_TEST_PRIV, _TEST_PUB = _generate_keypair()

# --- google.cloud / google.oauth2 off-path stubs ---
_google = types.ModuleType("google")
_google.__path__ = []
_gcloud = types.ModuleType("google.cloud")
_gcloud.__path__ = []
_storage = _install_stub("google.cloud.storage", {"Client": _AnyClient})
_pubsub = _install_stub("google.cloud.pubsub_v1", {"PublisherClient": _AnyClient})
_oauth2 = types.ModuleType("google.oauth2")
_oauth2.__path__ = []
_svc = _install_stub("google.oauth2.service_account", {"Credentials": _AnyClient})
_gcloud.storage = _storage
_gcloud.pubsub_v1 = _pubsub
_google.cloud = _gcloud
_google.oauth2 = _oauth2
sys.modules["google"] = _google
sys.modules["google.cloud"] = _gcloud
sys.modules["google.oauth2"] = _oauth2

# --- hvac off-path stub ---
_install_stub("hvac", {"Client": _VaultClient})

# --- required env vars so config.load() succeeds ---
_XFER_MOUNT = tempfile.mkdtemp(prefix="xfer_test_")
os.environ.setdefault("SVC_KV_ADDR", "http://127.0.0.1:0")
os.environ.setdefault("SVC_KV_TOKEN", "x")
os.environ.setdefault("BLOB_BUCKET", "b")
os.environ.setdefault("BUS_PROJECT", "p")
os.environ.setdefault("META_DSN", "postgresql://u@127.0.0.1/db")
os.environ.setdefault("CACHE_URL", "redis://127.0.0.1:6379/0")
os.environ.setdefault("XFER_MOUNT", _XFER_MOUNT)
