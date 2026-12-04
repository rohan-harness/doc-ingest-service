"""Envelope encryption for blob payloads.

Document bytes are encrypted before they leave the process and are only ever
written to the object store in ciphertext. AES-256-GCM provides confidentiality
and integrity in one pass. Each seal draws a fresh 96-bit nonce from the OS
CSPRNG so that (key, nonce) pairs are not reused across replicas, restarts, or
tenants under the shared long-lived blob key.
"""

import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_NONCE_LEN = 12  # 96-bit GCM nonce


class BlobCipher:
    def __init__(self, key: bytes) -> None:
        if len(key) not in (16, 24, 32):
            raise ValueError("blob key must be 128/192/256-bit")
        self._aes = AESGCM(key)

    def seal(self, plaintext: bytes, aad: bytes = b"") -> bytes:
        # A random 96-bit nonce keeps the collision probability negligible for
        # well under 2^32 messages per key, and -- unlike a per-process
        # counter -- does not restart from a known value on redeploy or run in
        # lockstep across replicas sharing the same Vault key.
        nonce = os.urandom(_NONCE_LEN)
        ciphertext = self._aes.encrypt(nonce, plaintext, aad)
        return nonce + ciphertext

    def open(self, blob: bytes, aad: bytes = b"") -> bytes:
        nonce, ciphertext = blob[:_NONCE_LEN], blob[_NONCE_LEN:]
        return self._aes.decrypt(nonce, ciphertext, aad)
