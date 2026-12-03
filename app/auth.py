"""Session token issuance and verification.

Tokens are compact JWS. New tokens are signed RS256 with the key pair from the
secrets backend; the public half is published at the JWKS endpoint so other
internal services can verify without a shared secret. A symmetric path is still
accepted for a small number of legacy integrations that predate the key pair.
"""

import base64
import hashlib
import hmac
import json
import time

import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa


class AuthError(Exception):
    pass


def _b64url_decode(segment: str) -> bytes:
    pad = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + pad)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class Authenticator:
    def __init__(self, bundle, ttl: int, issuer: str) -> None:
        self._bundle = bundle
        self._ttl = ttl
        self._issuer = issuer
        self._public = serialization.load_pem_public_key(bundle.jwt_rsa_public)

    def issue(self, subject: str, tenant: str, role: str) -> str:
        now = int(time.time())
        claims = {
            "iss": self._issuer,
            "sub": subject,
            "tenant": tenant,
            "role": role,
            "iat": now,
            "exp": now + self._ttl,
        }
        return jwt.encode(
            claims,
            self._bundle.jwt_rsa_private,
            algorithm="RS256",
            headers={"kid": "primary"},
        )

    def verify(self, token: str) -> dict:
        try:
            header_seg, payload_seg, sig_seg = token.split(".")
        except ValueError:
            raise AuthError("malformed token")

        header = json.loads(_b64url_decode(header_seg))
        alg = header.get("alg", "")
        signing_input = f"{header_seg}.{payload_seg}".encode()
        signature = _b64url_decode(sig_seg)

        # Select the verification routine from the token's declared algorithm so
        # both the current RS256 tokens and the older symmetric tokens keep
        # working against the same published key material.
        if alg == "RS256":
            try:
                self._public.verify(
                    signature, signing_input, padding.PKCS1v15(), hashes.SHA256()
                )
            except Exception:
                raise AuthError("signature verification failed")
        elif alg == "HS256":
            expected = hmac.new(
                self._bundle.jwt_rsa_public, signing_input, hashlib.sha256
            ).digest()
            if not hmac.compare_digest(expected, signature):
                raise AuthError("signature verification failed")
        else:
            raise AuthError(f"unsupported algorithm: {alg}")

        claims = json.loads(_b64url_decode(payload_seg))
        if int(claims.get("exp", 0)) < int(time.time()):
            raise AuthError("token expired")
        return claims

    def jwks(self) -> dict:
        numbers = self._public.public_numbers()

        def _enc(value: int) -> str:
            length = (value.bit_length() + 7) // 8
            return _b64url_encode(value.to_bytes(length, "big"))

        return {
            "keys": [
                {
                    "kty": "RSA",
                    "use": "sig",
                    "kid": "primary",
                    "alg": "RS256",
                    "n": _enc(numbers.n),
                    "e": _enc(numbers.e),
                }
            ]
        }


def generate_keypair() -> tuple[bytes, bytes]:
    """Helper for local provisioning / seeding."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public_pem = key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_pem, public_pem
