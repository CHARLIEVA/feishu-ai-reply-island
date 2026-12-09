"""Store model credentials as generic passwords in the macOS Keychain."""
from __future__ import annotations

import ctypes as c
import hashlib
import sys
from functools import lru_cache

_SERVICE = b"com.local.feishu-knowledge-island.openai"
_DUPLICATE = -25299
_REF = c.c_void_p


class KeychainError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _security():
    if sys.platform != "darwin":
        raise KeychainError("保存 API Key 需要 macOS 钥匙串。")
    security = c.CDLL("/System/Library/Frameworks/Security.framework/Security")
    security.SecKeychainFindGenericPassword.argtypes = [
        _REF, c.c_uint32, c.c_char_p, c.c_uint32, c.c_char_p,
        c.POINTER(c.c_uint32), c.POINTER(_REF), c.POINTER(_REF),
    ]
    security.SecKeychainAddGenericPassword.argtypes = [
        _REF, c.c_uint32, c.c_char_p, c.c_uint32, c.c_char_p, c.c_uint32, c.c_char_p, c.POINTER(_REF),
    ]
    security.SecKeychainItemModifyAttributesAndData.argtypes = [_REF, _REF, c.c_uint32, c.c_char_p]
    security.SecKeychainItemFreeContent.argtypes = [_REF, _REF]
    for name in (
        "SecKeychainFindGenericPassword", "SecKeychainAddGenericPassword",
        "SecKeychainItemModifyAttributesAndData", "SecKeychainItemFreeContent",
    ):
        getattr(security, name).restype = c.c_int32
    core = c.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    core.CFRelease.argtypes = [_REF]
    core.CFRelease.restype = None
    return security, core


def _identity(endpoint: str) -> tuple:
    account = hashlib.sha256(endpoint.encode("utf-8")).hexdigest().encode("ascii")
    return None, len(_SERVICE), _SERVICE, len(account), account


def read_api_key(endpoint: str) -> str:
    if sys.platform != "darwin":
        return ""
    security, _ = _security()
    size, data = c.c_uint32(), _REF()
    status = security.SecKeychainFindGenericPassword(*_identity(endpoint), c.byref(size), c.byref(data), None)
    if status != 0:
        return ""
    try:
        return c.string_at(data, size.value).decode("utf-8")
    finally:
        security.SecKeychainItemFreeContent(None, data)


def write_api_key(endpoint: str, key: str) -> None:
    security, core = _security()
    password = key.encode("utf-8")
    identity = _identity(endpoint)
    status = security.SecKeychainAddGenericPassword(*identity, len(password), password, None)
    if status == _DUPLICATE:
        item = _REF()
        status = security.SecKeychainFindGenericPassword(*identity, None, None, c.byref(item))
        if status == 0:
            try:
                status = security.SecKeychainItemModifyAttributesAndData(item, None, len(password), password)
            finally:
                core.CFRelease(item)
    if status != 0:
        raise KeychainError(f"无法写入 macOS 钥匙串（{status}）。请解锁钥匙串后重试。")
