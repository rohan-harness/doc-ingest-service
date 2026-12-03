"""Secrets bootstrap.

All cryptographic material and downstream credentials live in the KV backend,
not in the environment. The environment only carries the address and the token
needed to reach that backend. If the backend is unreachable or the expected
keys are absent, the process must not come up in a half-configured state.
"""

import base64

import hvac


class SecretBundle:
    def __init__(self, data: dict) -> None:
        # signing material for issued session tokens
        self.jwt_rsa_private = data["jwt_rsa_private"].encode()
        self.jwt_rsa_public = data["jwt_rsa_public"].encode()
        # legacy symmetric secret, retained for older integrations
        self.jwt_hs_secret = data.get("jwt_hs_secret", "").encode()
        # blob envelope key (32 raw bytes, stored base64)
        self.blob_key = base64.b64decode(data["blob_key_b64"])
        # service-account json for the object store, if provided inline
        self.blob_sa_json = data.get("blob_sa_json")


def fetch(settings) -> "SecretBundle":
    client = hvac.Client(url=settings.kv_addr, token=settings.kv_token)
    if not client.is_authenticated():
        raise RuntimeError("secrets backend authentication failed")
    read = client.secrets.kv.v2.read_secret_version(
        path=settings.kv_path,
        mount_point=settings.kv_mount,
    )
    payload = read["data"]["data"]
    required = ("jwt_rsa_private", "jwt_rsa_public", "blob_key_b64")
    for key in required:
        if key not in payload:
            raise RuntimeError(f"secrets backend missing key: {key}")
    return SecretBundle(payload)
