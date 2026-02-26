#!/usr/bin/env python3
"""
Generate Supersonic user password hash and salt.

Algorithm (matches AESEncryptionUtil.encrypt):
- salt = SHA-256(username)[:16], stored as Base64 string
- key = PBKDF2-HMAC-SHA256(password, salt, iterations=65536, dklen=32)
- AES/CBC/PKCS5Padding with IV="supersonic@bicom"
- ciphertext = Base64(IV + AES-CBC(password))
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
from typing import Tuple

from Crypto.Cipher import AES
from Crypto.Protocol.KDF import PBKDF2
from Crypto.Hash import SHA256

IV = b"supersonic@bicom"
ITERATIONS = 65536
KEY_LENGTH = 32


def _pkcs7_pad(data: bytes, block_size: int = 16) -> bytes:
    pad_len = block_size - (len(data) % block_size)
    return data + bytes([pad_len]) * pad_len


def generate_salt(username: str) -> bytes:
    digest = hashlib.sha256(username.encode("utf-8")).digest()
    return digest[:16]


def encrypt_password(password: str, salt: bytes) -> str:
    key = PBKDF2(
        password=str(password.encode("utf-8")),
        salt=salt,
        dkLen=KEY_LENGTH,
        count=ITERATIONS,
        hmac_hash_module=SHA256,
    )
    cipher = AES.new(key, AES.MODE_CBC, IV)
    padded = _pkcs7_pad(password.encode("utf-8"))
    encrypted = cipher.encrypt(padded)
    combined = IV + encrypted
    return base64.b64encode(combined).decode("utf-8")


def encrypt_user_password(username: str, password: str) -> Tuple[str, str]:
    salt = generate_salt(username)
    salt_b64 = base64.b64encode(salt).decode("utf-8")
    encrypted = encrypt_password(password, salt)
    return salt_b64, encrypted


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 2:
        print("Usage: encrypt_user_password.py <username> <password>")
        return 2
    username, password = args
    salt_b64, encrypted = encrypt_user_password(username, password)
    output = {"username": username, "salt": salt_b64, "password": encrypted}
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
