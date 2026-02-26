#!/usr/bin/env python3
"""
用于加密数据库密码，输出 Base64 编码的 AES-ECB 加密字符串。
"""
from base64 import b64encode
import os
from Crypto.Cipher import AES

DEFAULT_HEX_KEY = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"

def pkcs7_pad(data: bytes, block_size: int = 16) -> bytes:
    pad_len = block_size - (len(data) % block_size)
    return data + bytes([pad_len]) * pad_len

def encrypt_password(password: str, hex_key: str | None = None) -> str:
    resolved_key = hex_key or os.environ.get("MF2S2_SUPERSONIC_DB_HEX_KEY") or DEFAULT_HEX_KEY
    key = bytes.fromhex(resolved_key)
    cipher = AES.new(key, AES.MODE_ECB)
    padded = pkcs7_pad(password.encode("utf-8"))
    encrypted = cipher.encrypt(padded)
    return b64encode(encrypted).decode("utf-8")

if __name__ == "__main__":
    print(encrypt_password("your_password_here"))
