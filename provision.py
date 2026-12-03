"""Local provisioning helper (moderate-setup branch).

Generates a signing key pair and a blob key and writes them, plus a placeholder
object-store service account, into the Vault dev server at the path the app
reads. Run once after `docker compose up` and before starting the app.

    python provision.py
"""

import base64
import os

import hvac

from app.auth import generate_keypair


def main() -> None:
    addr = os.environ.get("SVC_KV_ADDR", "http://127.0.0.1:8200")
    token = os.environ.get("SVC_KV_TOKEN", "dev-root-token")
    mount = os.environ.get("SVC_KV_MOUNT", "secret")
    path = os.environ.get("SVC_KV_PATH", "doc-ingest/runtime")

    private_pem, public_pem = generate_keypair()
    blob_key = os.urandom(32)

    client = hvac.Client(url=addr, token=token)
    client.secrets.kv.v2.create_or_update_secret(
        path=path,
        mount_point=mount,
        secret={
            "jwt_rsa_private": private_pem.decode(),
            "jwt_rsa_public": public_pem.decode(),
            "blob_key_b64": base64.b64encode(blob_key).decode(),
        },
    )
    print(f"provisioned secrets at {mount}/{path}")


if __name__ == "__main__":
    main()
