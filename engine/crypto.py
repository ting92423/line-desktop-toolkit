"""LINE 頁面加解密；只使用 Windows 內建 BCrypt。"""
import ctypes
import hashlib
import struct
from ctypes import byref, c_ulong, c_void_p, create_string_buffer, wintypes

PAGE = 4096
MODULI = (0x7FFFFFC7, 0x7FFFFF07)
MAGIC = b"SQLite format 3\0"
PAD = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")


def md5(data):
    return hashlib.md5(data).digest()


def rc4(key, data):
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) & 255
        s[i], s[j] = s[j], s[i]
    i = j = 0
    output = bytearray()
    for byte in data:
        i = (i + 1) & 255
        j = (j + s[i]) & 255
        s[i], s[j] = s[j], s[i]
        output.append(byte ^ s[(s[i] + s[j]) & 255])
    return bytes(output)


OWNER = md5(PAD)
for _ in range(50):
    OWNER = md5(OWNER)


def base_key(passphrase):
    value = passphrase
    for round_number in range(20):
        value = rc4(bytes(byte ^ round_number for byte in OWNER), value)
    digest = md5(passphrase + value)
    for _ in range(50):
        digest = md5(digest)
    return digest[:16]


def page_key(base, number):
    return md5(base + struct.pack("<I", number) + b"sAlT")


def page_iv(number, modulus):
    value = number + 1
    pieces = bytearray()
    for _ in range(4):
        quotient = value // 52774
        value = 40692 * (value - 52774 * quotient) - 3791 * quotient
        if value < 0:
            value += modulus
        pieces.extend(struct.pack("<I", value & 0xFFFFFFFF))
    return md5(pieces)


_bcrypt = ctypes.WinDLL("bcrypt")
for _name in ("BCryptOpenAlgorithmProvider", "BCryptSetProperty", "BCryptGenerateSymmetricKey",
              "BCryptDecrypt", "BCryptEncrypt", "BCryptDestroyKey", "BCryptCloseAlgorithmProvider"):
    getattr(_bcrypt, _name).restype = ctypes.c_long
_bcrypt.BCryptOpenAlgorithmProvider.argtypes = [ctypes.POINTER(c_void_p), wintypes.LPCWSTR, wintypes.LPCWSTR, c_ulong]
_bcrypt.BCryptSetProperty.argtypes = [c_void_p, wintypes.LPCWSTR, ctypes.c_char_p, c_ulong, c_ulong]
_bcrypt.BCryptGenerateSymmetricKey.argtypes = [c_void_p, ctypes.POINTER(c_void_p), c_void_p, c_ulong,
                                                ctypes.c_char_p, c_ulong, c_ulong]
_crypt_args = [c_void_p, ctypes.c_char_p, c_ulong, c_void_p, c_void_p, c_ulong,
               c_void_p, c_ulong, ctypes.POINTER(c_ulong), c_ulong]
_bcrypt.BCryptDecrypt.argtypes = _crypt_args
_bcrypt.BCryptEncrypt.argtypes = _crypt_args
_bcrypt.BCryptDestroyKey.argtypes = [c_void_p]
_bcrypt.BCryptCloseAlgorithmProvider.argtypes = [c_void_p, c_ulong]
_algorithm = c_void_p()
if _bcrypt.BCryptOpenAlgorithmProvider(byref(_algorithm), "AES", None, 0):
    raise RuntimeError("aes_unavailable")
_mode = "ChainingModeCBC\0".encode("utf-16-le")
if _bcrypt.BCryptSetProperty(_algorithm, "ChainingMode", _mode, len(_mode), 0):
    raise RuntimeError("aes_unavailable")


def cbc(key, iv, data, encrypt=False):
    if len(data) % 16:
        raise ValueError("invalid_block_length")
    handle = c_void_p()
    if _bcrypt.BCryptGenerateSymmetricKey(_algorithm, byref(handle), None, 0, key, 16, 0):
        raise RuntimeError("aes_failed")
    try:
        iv_buffer = create_string_buffer(iv, 16)
        output = create_string_buffer(len(data))
        length = c_ulong()
        operation = _bcrypt.BCryptEncrypt if encrypt else _bcrypt.BCryptDecrypt
        if operation(handle, data, len(data), None, iv_buffer, 16, output, len(data), byref(length), 0):
            raise RuntimeError("aes_failed")
        return output.raw[:length.value]
    finally:
        _bcrypt.BCryptDestroyKey(handle)


def matches_passphrase(candidate, head):
    if len(candidate) != 32 or any(ch not in b"0123456789abcdefABCDEF" for ch in candidate):
        return False
    key = page_key(base_key(candidate), 1)
    return any(cbc(key, page_iv(1, mod), MAGIC, True)[:8] == head[:8] for mod in MODULI)


def valid_btree(page, offset=0):
    if len(page) != PAGE or offset >= PAGE:
        return False
    kind = page[offset]
    if kind not in (2, 5, 10, 13):
        return False
    head = 12 if kind in (2, 5) else 8
    count = int.from_bytes(page[offset + 3:offset + 5], "big")
    start = int.from_bytes(page[offset + 5:offset + 7], "big") or 65536
    array_end = offset + head + 2 * count
    if array_end > PAGE or start > PAGE or (count and start < array_end):
        return False
    return all(start <= int.from_bytes(page[offset + head + 2*i:offset + head + 2*i + 2], "big") < PAGE
               for i in range(count))


def decrypt_page(base, raw, number, limit):
    if len(raw) != PAGE:
        raise ValueError("invalid_page")
    key = page_key(base, number)
    if number == 1:
        stream = raw[8:16] + raw[24:PAGE]
        for modulus in MODULI:
            plain = MAGIC + cbc(key, page_iv(1, modulus), stream)
            if valid_btree(plain, 100):
                return plain
        raise ValueError("invalid_page")
    tries = []
    for modulus in MODULI:
        plain = cbc(key, page_iv(number, modulus), raw)
        if valid_btree(plain):
            return plain
        tries.append(plain)
    for plain in tries:
        if int.from_bytes(plain[:4], "big") <= limit:
            return plain
    raise ValueError("invalid_page")
