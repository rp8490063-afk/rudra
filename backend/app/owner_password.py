import base64
import getpass
import hashlib
import hmac
import secrets
import sys


SCRYPT_N = 1 << 15
SCRYPT_R = 8
SCRYPT_P = 1
SALT_LENGTH = 16
HASH_LENGTH = 32
MAX_MEMORY = 64 * 1024 * 1024
MIN_PASSWORD_LENGTH = 20


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.b64decode(value + padding, altchars=b"-_", validate=True)


def _parse_hash(encoded_hash: str) -> tuple[bytes, bytes] | None:
    try:
        algorithm, n, r, p, salt, digest = encoded_hash.split("$")
        salt_bytes = _decode(salt)
        digest_bytes = _decode(digest)
    except (AttributeError, ValueError):
        return None

    if (
        algorithm != "scrypt"
        or n != str(SCRYPT_N)
        or r != str(SCRYPT_R)
        or p != str(SCRYPT_P)
        or len(salt_bytes) != SALT_LENGTH
        or len(digest_bytes) != HASH_LENGTH
    ):
        return None
    return salt_bytes, digest_bytes


def is_valid_password_hash(encoded_hash: str) -> bool:
    return _parse_hash(encoded_hash) is not None


def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Owner password must be at least {MIN_PASSWORD_LENGTH} characters.")
    salt = secrets.token_bytes(SALT_LENGTH)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=HASH_LENGTH,
        maxmem=MAX_MEMORY,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_encode(salt)}${_encode(digest)}"


def verify_password(password: str, encoded_hash: str) -> bool:
    parsed = _parse_hash(encoded_hash)
    if parsed is None:
        return False
    salt, expected_digest = parsed
    actual_digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=HASH_LENGTH,
        maxmem=MAX_MEMORY,
    )
    return hmac.compare_digest(actual_digest, expected_digest)


if __name__ == "__main__":
    password = getpass.getpass("Create owner password (at least 20 characters): ")
    confirmation = getpass.getpass("Confirm owner password: ")
    if len(password) < MIN_PASSWORD_LENGTH:
        print("Password must be at least 20 characters.", file=sys.stderr)
        raise SystemExit(2)
    if password != confirmation:
        print("Passwords do not match.", file=sys.stderr)
        raise SystemExit(2)
    print(f"ADMIN_PASSWORD_HASH={hash_password(password)}")
