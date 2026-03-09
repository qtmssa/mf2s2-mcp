#!/usr/bin/env python3
"""
Supersonic 登录密码加密（对齐前端 CryptoJS AES-ECB 实现）。
"""
from __future__ import annotations

from base64 import b64encode
import os
from typing import Iterable


DEFAULT_LOGIN_KEY = "supersonic@2024"


def pkcs7_pad(data: bytes, block_size: int = 16) -> bytes:
    pad_len = block_size - (len(data) % block_size)
    return data + bytes([pad_len]) * pad_len


def encrypt_login_password(password: str, key_text: str | None = None) -> str:
    if not password:
        return password
    resolved_key = key_text or os.environ.get("MF2S2_SUPERSONIC_LOGIN_KEY") or DEFAULT_LOGIN_KEY
    key_bytes = resolved_key.encode("utf-8")
    padded = pkcs7_pad(password.encode("utf-8"), 16)
    encrypted = _cryptojs_aes_ecb_encrypt(padded, key_bytes)
    return b64encode(encrypted).decode("utf-8")


def _cryptojs_aes_ecb_encrypt(data: bytes, key_bytes: bytes) -> bytes:
    key_words = _bytes_to_words(key_bytes)
    key_size = len(key_bytes) / 4.0
    key_schedule, n_rounds = _build_key_schedule(key_words, key_size)

    output = bytearray()
    for offset in range(0, len(data), 16):
        block = data[offset : offset + 16]
        words = _bytes_to_words(block)
        _encrypt_block(words, key_schedule, n_rounds)
        output.extend(_words_to_bytes(words))
    return bytes(output)


def _build_key_schedule(key_words: list[int], key_size: float) -> tuple[list[int], float]:
    n_rounds = key_size + 6
    ks_rows = int((n_rounds + 1) * 4)
    key_schedule: list[int] = []
    for ks_row in range(ks_rows):
        if ks_row < key_size:
            key_schedule.append(key_words[ks_row])
            continue
        t = key_schedule[ks_row - 1]
        if (ks_row % key_size) == 0:
            t = _rot_word(t)
            t = _sub_word(t)
            t ^= RCON[int(ks_row / key_size) | 0] << 24
        elif key_size > 6 and (ks_row % key_size) == 4:
            t = _sub_word(t)

        prev_index = ks_row - key_size
        prev_value = 0
        if _is_int(prev_index):
            idx = int(round(prev_index))
            if 0 <= idx < len(key_schedule):
                prev_value = key_schedule[idx]
        key_schedule.append(_u32(prev_value ^ t))
    return key_schedule, n_rounds


def _encrypt_block(words: list[int], key_schedule: list[int], n_rounds: float) -> None:
    s0 = _u32(words[0] ^ key_schedule[0])
    s1 = _u32(words[1] ^ key_schedule[1])
    s2 = _u32(words[2] ^ key_schedule[2])
    s3 = _u32(words[3] ^ key_schedule[3])
    ks_row = 4
    round_num = 1
    while round_num < n_rounds:
        t0 = (
            SUB_MIX_0[_rshift(s0, 24)]
            ^ SUB_MIX_1[(_rshift(s1, 16)) & 0xFF]
            ^ SUB_MIX_2[(_rshift(s2, 8)) & 0xFF]
            ^ SUB_MIX_3[s3 & 0xFF]
            ^ _ks(key_schedule, ks_row)
        )
        ks_row += 1
        t1 = (
            SUB_MIX_0[_rshift(s1, 24)]
            ^ SUB_MIX_1[(_rshift(s2, 16)) & 0xFF]
            ^ SUB_MIX_2[(_rshift(s3, 8)) & 0xFF]
            ^ SUB_MIX_3[s0 & 0xFF]
            ^ _ks(key_schedule, ks_row)
        )
        ks_row += 1
        t2 = (
            SUB_MIX_0[_rshift(s2, 24)]
            ^ SUB_MIX_1[(_rshift(s3, 16)) & 0xFF]
            ^ SUB_MIX_2[(_rshift(s0, 8)) & 0xFF]
            ^ SUB_MIX_3[s1 & 0xFF]
            ^ _ks(key_schedule, ks_row)
        )
        ks_row += 1
        t3 = (
            SUB_MIX_0[_rshift(s3, 24)]
            ^ SUB_MIX_1[(_rshift(s0, 16)) & 0xFF]
            ^ SUB_MIX_2[(_rshift(s1, 8)) & 0xFF]
            ^ SUB_MIX_3[s2 & 0xFF]
            ^ _ks(key_schedule, ks_row)
        )
        ks_row += 1
        s0 = _u32(t0)
        s1 = _u32(t1)
        s2 = _u32(t2)
        s3 = _u32(t3)
        round_num += 1

    t0 = (
        ((SBOX[_rshift(s0, 24)] << 24) | (SBOX[(_rshift(s1, 16)) & 0xFF] << 16)
         | (SBOX[(_rshift(s2, 8)) & 0xFF] << 8) | SBOX[s3 & 0xFF])
        ^ _ks(key_schedule, ks_row)
    )
    ks_row += 1
    t1 = (
        ((SBOX[_rshift(s1, 24)] << 24) | (SBOX[(_rshift(s2, 16)) & 0xFF] << 16)
         | (SBOX[(_rshift(s3, 8)) & 0xFF] << 8) | SBOX[s0 & 0xFF])
        ^ _ks(key_schedule, ks_row)
    )
    ks_row += 1
    t2 = (
        ((SBOX[_rshift(s2, 24)] << 24) | (SBOX[(_rshift(s3, 16)) & 0xFF] << 16)
         | (SBOX[(_rshift(s0, 8)) & 0xFF] << 8) | SBOX[s1 & 0xFF])
        ^ _ks(key_schedule, ks_row)
    )
    ks_row += 1
    t3 = (
        ((SBOX[_rshift(s3, 24)] << 24) | (SBOX[(_rshift(s0, 16)) & 0xFF] << 16)
         | (SBOX[(_rshift(s1, 8)) & 0xFF] << 8) | SBOX[s2 & 0xFF])
        ^ _ks(key_schedule, ks_row)
    )

    words[0] = _u32(t0)
    words[1] = _u32(t1)
    words[2] = _u32(t2)
    words[3] = _u32(t3)


def _bytes_to_words(data: bytes) -> list[int]:
    words: list[int] = []
    for idx in range(0, len(data), 4):
        word = 0
        for i in range(4):
            word <<= 8
            if idx + i < len(data):
                word |= data[idx + i]
        words.append(_u32(word))
    return words


def _words_to_bytes(words: Iterable[int]) -> bytes:
    out = bytearray()
    for word in words:
        out.extend(
            [
                (word >> 24) & 0xFF,
                (word >> 16) & 0xFF,
                (word >> 8) & 0xFF,
                word & 0xFF,
            ]
        )
    return bytes(out)


def _u32(value: int) -> int:
    return value & 0xFFFFFFFF


def _rshift(value: int, bits: int) -> int:
    return (value & 0xFFFFFFFF) >> bits


def _rot_word(word: int) -> int:
    return _u32((word << 8) | _rshift(word, 24))


def _sub_word(word: int) -> int:
    return (
        (SBOX[_rshift(word, 24)] << 24)
        | (SBOX[(_rshift(word, 16)) & 0xFF] << 16)
        | (SBOX[(_rshift(word, 8)) & 0xFF] << 8)
        | SBOX[word & 0xFF]
    )


def _is_int(value: float) -> bool:
    return abs(value - round(value)) < 1e-9


def _ks(key_schedule: list[int], index: int) -> int:
    if 0 <= index < len(key_schedule):
        return key_schedule[index]
    return 0


SBOX: list[int] = [0] * 256
SUB_MIX_0: list[int] = [0] * 256
SUB_MIX_1: list[int] = [0] * 256
SUB_MIX_2: list[int] = [0] * 256
SUB_MIX_3: list[int] = [0] * 256


def _build_tables() -> None:
    d = [0] * 256
    for i in range(256):
        if i < 128:
            d[i] = i << 1
        else:
            d[i] = (i << 1) ^ 0x11B

    x = 0
    xi = 0
    for _ in range(256):
        sx = xi ^ (xi << 1) ^ (xi << 2) ^ (xi << 3) ^ (xi << 4)
        sx = ((sx >> 8) ^ (sx & 0xFF) ^ 0x63) & 0xFF
        SBOX[x] = sx

        x2 = d[x]
        x4 = d[x2]
        x8 = d[x4]

        t = (d[sx] * 0x101) ^ (sx * 0x1010100)
        SUB_MIX_0[x] = _u32((t << 24) | _rshift(t, 8))
        SUB_MIX_1[x] = _u32((t << 16) | _rshift(t, 16))
        SUB_MIX_2[x] = _u32((t << 8) | _rshift(t, 24))
        SUB_MIX_3[x] = _u32(t)

        if not x:
            x = xi = 1
        else:
            x = x2 ^ d[d[d[x8 ^ x2]]]
            xi ^= d[d[xi]]


RCON = [0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36]


_build_tables()


if __name__ == "__main__":
    print(encrypt_login_password("123456"))
