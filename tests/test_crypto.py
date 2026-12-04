"""Regression tests for the AES-GCM nonce source used by BlobCipher.

These assert the fix for the nonce-reuse finding: seal() now draws a fresh
96-bit nonce from os.urandom per call, so the same (key, nonce) pair is not
produced across replicas, restarts, or repeated seals.
"""

import os
import struct

from app.crypto import BlobCipher


_KEY = b"\x11" * 32


def test_seal_does_not_reuse_counter_nonce() -> None:
    # Attack reproduction: on the vulnerable code, two fresh BlobCipher
    # instances (modelling replicas or a restart under the shared Vault key)
    # both emit nonce 0x000000000000000000000001 for the first seal, then
    # ...02, etc. Assert that is no longer the case.
    vulnerable_first_nonce = b"\x00\x00\x00\x00" + struct.pack(">Q", 1)

    c1 = BlobCipher(_KEY)
    c2 = BlobCipher(_KEY)
    plaintext = b"A" * 32

    blob1 = c1.seal(plaintext)
    blob2 = c2.seal(plaintext)
    nonce1 = blob1[:12]
    nonce2 = blob2[:12]

    assert nonce1 != vulnerable_first_nonce
    assert nonce2 != vulnerable_first_nonce
    assert nonce1 != nonce2
    # Known-plaintext XOR attack across replicas: on the old code, the
    # ciphertext bodies would be identical because the key stream is the same.
    assert blob1[12:] != blob2[12:]


def test_seals_within_one_instance_use_distinct_random_nonces() -> None:
    cipher = BlobCipher(_KEY)
    nonces = {cipher.seal(b"payload")[:12] for _ in range(256)}
    # No duplicates (random 96-bit collision would be astronomical).
    assert len(nonces) == 256
    # None of them have the fixed 4-byte zero prefix of the counter nonce.
    assert not any(n.startswith(b"\x00\x00\x00\x00") for n in nonces)


def test_seal_open_roundtrip_preserves_plaintext_and_aad() -> None:
    cipher = BlobCipher(_KEY)
    plaintext = os.urandom(1024)
    aad = b"tenantA/doc_x/original"

    blob = cipher.seal(plaintext, aad)
    assert len(blob) == 12 + len(plaintext) + 16  # nonce || ct || 16-byte tag
    assert cipher.open(blob, aad) == plaintext

    # Default empty AAD still works end to end.
    blob2 = cipher.seal(plaintext)
    assert cipher.open(blob2) == plaintext
