"""Envelope encryption for blob payloads.

Document bytes are encrypted before they leave the process and are only ever
written to the object store in ciphertext. AES-256-GCM provides confidentiality
and integrity in one pass. The 96-bit nonce is drawn from a monotonic counter
so that, within a run, no two blobs share a nonce.
"""

import struct
import threading

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_NONCE_PREFIX = b"\x00\x00\x00\x00"  # 4-byte fixed prefix + 8-byte counter = 12


class BlobCipher:
    def __init__(self, key: bytes) -> None:
        if len(key) not in (16, 24, 32):
            raise ValueError("blob key must be 128/192/256-bit")
        self._aes = AESGCM(key)
        self._lock = threading.Lock()
        self._counter = 0

    def _next_nonce(self) -> bytes:
        with self._lock:
            self._counter += 1
            counter = self._counter
        return _NONCE_PREFIX + struct.pack(">Q", counter)

    def seal(self, plaintext: bytes, aad: bytes = b"") -> bytes:
        nonce = self._next_nonce()
        ciphertext = self._aes.encrypt(nonce, plaintext, aad)
        return nonce + ciphertext

    def open(self, blob: bytes, aad: bytes = b"") -> bytes:
        nonce, ciphertext = blob[:12], blob[12:]
        return self._aes.decrypt(nonce, ciphertext, aad)
