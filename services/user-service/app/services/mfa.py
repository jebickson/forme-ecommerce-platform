import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime

from cryptography.fernet import Fernet, InvalidToken

from app.config import settings
from app.models import AdminMFA


def _key(purpose: bytes) -> bytes:
    root = settings.admin_mfa_key.get_secret_value() or settings.secret_key
    return hmac.new(root.encode(), b"jebicksonshop:admin-mfa:v1:" + purpose, hashlib.sha256).digest()


def _cipher() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(_key(b"encryption")))


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii")


def encrypt_secret(secret: str) -> str:
    return _cipher().encrypt(secret.encode("ascii")).decode("ascii")


def _totp(secret: str, step: int, digits: int = 6) -> str:
    # RFC 4226/6238 dynamic truncation with SHA-1 and a 30-second counter.
    digest = hmac.new(base64.b32decode(secret), step.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 15
    value = int.from_bytes(digest[offset:offset + 4], "big") & 0x7fff_ffff
    return str(value % (10 ** digits)).zfill(digits)


def _recovery_digest(record: AdminMFA, code: str) -> str:
    return hmac.new(_key(b"recovery"), record.user_id.bytes + code.encode("ascii"), hashlib.sha256).hexdigest()


def issue_recovery_codes(record: AdminMFA) -> list[str]:
    codes = [secrets.token_hex(10) for _ in range(8)]
    record.recovery_digests = [_recovery_digest(record, code) for code in codes]
    return codes


def verify_code(record: AdminMFA, code: str, *, allow_recovery: bool = True) -> bool:
    # Caller locks this record until the authentication or management transaction commits.
    if code.isascii() and len(code) == 6 and code.isdigit():
        try:
            secret = _cipher().decrypt(record.encrypted_secret.encode("ascii")).decode("ascii")
        except InvalidToken:
            return False
        step = int(datetime.now(UTC).timestamp()) // 30
        for candidate in (step, step - 1, step + 1):
            if record.last_totp_step is not None and candidate <= record.last_totp_step:
                continue
            if hmac.compare_digest(code, _totp(secret, candidate)):
                record.last_totp_step = candidate
                return True
        return False
    if not allow_recovery or len(code) != 20 or any(letter not in "0123456789abcdefABCDEF" for letter in code):
        return False
    digest = _recovery_digest(record, code.lower())
    for index, saved in enumerate(record.recovery_digests):
        if hmac.compare_digest(digest, saved):
            record.recovery_digests = record.recovery_digests[:index] + record.recovery_digests[index + 1:]
            return True
    return False
