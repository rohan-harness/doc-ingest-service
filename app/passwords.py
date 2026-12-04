"""Password verification for session issuance.

Stored hashes use a compact self-describing format so cost parameters can
evolve without a schema change:

    scrypt-N-r-p-salt_b64-hash_b64 (dollar separated)

Verification is constant-time. On a miss (unknown user, NULL pw_hash, or
malformed stored hash) the caller still runs dummy_verify so that the
timing of a failed login does not reveal whether the email exists.
"""

import base64
import hashlib
import hmac
import os

# Interactive-login cost parameters. N must be a power of two.
_SCRYPT_N = 1 << 15  # 32768
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_SALT_BYTES = 16
_SEP = "$"
# OpenSSL's default scrypt memory limit is 32 MiB which is below the memory
# required by (N=32768, r=8, p=1). Request a higher ceiling explicitly.
_SCRYPT_MAXMEM = 128 * 1024 * 1024

# Precomputed hash of an unguessable value so dummy_verify does real work.
_DUMMY_HASH = None


def _b64e(raw):
    return base64.b64encode(raw).decode("ascii")


def _b64d(seg):
    return base64.b64decode(seg.encode("ascii"))


def hash_password(password):
    """Hash a password for storage. Used by provisioning tooling."""
    salt = os.urandom(_SALT_BYTES)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
        maxmem=_SCRYPT_MAXMEM,
    )
    return _SEP.join(
        [
            "scrypt",
            str(_SCRYPT_N),
            str(_SCRYPT_R),
            str(_SCRYPT_P),
            _b64e(salt),
            _b64e(derived),
        ]
    )


def verify_password(password, stored):
    """Return True iff password matches stored.

    A None or malformed stored value returns False without raising.
    """
    if not stored or not isinstance(stored, str):
        return False
    try:
        parts = stored.split(_SEP)
        if len(parts) != 6 or parts[0] != "scrypt":
            return False
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = _b64d(parts[4])
        expected = _b64d(parts[5])
    except (ValueError, TypeError):
        return False
    try:
        candidate = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected) or _SCRYPT_DKLEN,
            maxmem=_SCRYPT_MAXMEM,
        )
    except (ValueError, OverflowError):
        return False
    return hmac.compare_digest(candidate, expected)


def dummy_verify(password):
    """Run a verification against a fixed throwaway hash.

    Called on the miss branches (unknown email, NULL / malformed pw_hash) so
    that an attacker cannot distinguish them from a wrong-password response
    by timing.
    """
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        # Compute once per process. The password here is random and discarded.
        _DUMMY_HASH = hash_password(base64.b64encode(os.urandom(24)).decode("ascii"))
    verify_password(password, _DUMMY_HASH)
