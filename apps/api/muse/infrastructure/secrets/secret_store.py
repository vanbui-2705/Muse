from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
import sys
import threading
from dataclasses import dataclass
from typing import Literal, Protocol

from muse.domains.common import ConflictDomainError, ValidationDomainError
from muse.logging_utils import GLOBAL_REDACTOR

ProviderKey = Literal["meta", "tts", "youtube", "youtube_token", "notify", "pexels"]
SecretSource = Literal["secret_store", "env", "none"]

PROVIDER_ENV_VARS: dict[ProviderKey, tuple[str, ...]] = {
    "meta": ("MODEL_API_KEY", "MUSE_META_API_KEY", "MUSE_LLM_API_KEY"),
    "tts": ("MUSE_TTS_API_KEY",),
    "youtube": ("MUSE_YOUTUBE_CLIENT_SECRET",),
    "youtube_token": (),
    "notify": ("MUSE_NOTIFY_SECRET",),
    "pexels": ("MUSE_PEXELS_API_KEY",),
}


@dataclass(frozen=True)
class SecretStatus:
    provider: ProviderKey
    configured: bool
    source: SecretSource
    writable: bool


class SecretBackendPort(Protocol):
    def read(self, provider: ProviderKey) -> str | None: ...
    def write(self, provider: ProviderKey, secret: str) -> None: ...
    def delete(self, provider: ProviderKey) -> None: ...


class InMemorySecretBackend:
    """Hermetic in-memory secret backend for unit/integration tests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data: dict[ProviderKey, str] = {}

    def read(self, provider: ProviderKey) -> str | None:
        with self._lock:
            return self._data.get(provider)

    def write(self, provider: ProviderKey, secret: str) -> None:
        with self._lock:
            self._data[provider] = secret

    def delete(self, provider: ProviderKey) -> None:
        with self._lock:
            self._data.pop(provider, None)


# --- Native Win32 Credential Manager via ctypes (zero external wheel requirement) ---
_CRED_TYPE_GENERIC = 1
_CRED_PERSIST_LOCAL_MACHINE = 2
_ERROR_NOT_FOUND = 1168


class _CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]


class Win32CredManSecretBackend:
    """Stores provider secrets in Windows Credential Manager outside SQLite and files."""

    def __init__(self, namespace: str = "MuseAI") -> None:
        if sys.platform != "win32":
            raise RuntimeError("Win32CredManSecretBackend is only supported on Windows.")
        self._namespace = namespace
        self._advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

        self._CredWriteW = self._advapi32.CredWriteW
        self._CredWriteW.argtypes = [ctypes.POINTER(_CREDENTIALW), wintypes.DWORD]
        self._CredWriteW.restype = wintypes.BOOL

        self._CredReadW = self._advapi32.CredReadW
        self._CredReadW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.POINTER(ctypes.POINTER(_CREDENTIALW)),
        ]
        self._CredReadW.restype = wintypes.BOOL

        self._CredDeleteW = self._advapi32.CredDeleteW
        self._CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        self._CredDeleteW.restype = wintypes.BOOL

        self._CredFree = self._advapi32.CredFree
        self._CredFree.argtypes = [ctypes.c_void_p]
        self._CredFree.restype = None

    def _target(self, provider: ProviderKey) -> str:
        return f"{self._namespace}/{provider}"

    def read(self, provider: ProviderKey) -> str | None:
        pcred = ctypes.POINTER(_CREDENTIALW)()
        ok = self._CredReadW(self._target(provider), _CRED_TYPE_GENERIC, 0, ctypes.byref(pcred))
        if not ok:
            err = ctypes.get_last_error()
            if err == _ERROR_NOT_FOUND:
                return None
            raise OSError(err, f"CredReadW failed for {provider}")
        try:
            cred = pcred.contents
            if cred.CredentialBlobSize == 0 or not cred.CredentialBlob:
                return None
            raw = ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)
            return raw.decode("utf-16-le")
        finally:
            self._CredFree(pcred)

    def write(self, provider: ProviderKey, secret: str) -> None:
        encoded = secret.encode("utf-16-le")
        blob = (ctypes.c_ubyte * len(encoded)).from_buffer_copy(encoded)
        cred = _CREDENTIALW()
        cred.Flags = 0
        cred.Type = _CRED_TYPE_GENERIC
        cred.TargetName = self._target(provider)
        cred.Comment = "Muse AI local server-side provider credential"
        cred.CredentialBlobSize = len(encoded)
        cred.CredentialBlob = ctypes.cast(blob, ctypes.POINTER(ctypes.c_ubyte))
        cred.Persist = _CRED_PERSIST_LOCAL_MACHINE
        cred.UserName = provider
        ok = self._CredWriteW(ctypes.byref(cred), 0)
        if not ok:
            err = ctypes.get_last_error()
            raise OSError(err, f"CredWriteW failed for {provider}")

    def delete(self, provider: ProviderKey) -> None:
        ok = self._CredDeleteW(self._target(provider), _CRED_TYPE_GENERIC, 0)
        if not ok:
            err = ctypes.get_last_error()
            if err == _ERROR_NOT_FOUND:
                return
            raise OSError(err, f"CredDeleteW failed for {provider}")


class SecretStoreService:
    """Server-side secret access enforcing write-only semantics and automatic log redaction.

    Priority per SPEC_20 §2.2:
    1. Managed server-side secret_store (if present).
    2. Process environment variables (if set when secret_store is empty, marked source='env', writable=False
       when locked_by_env=True, or writable=True if backend supports overriding; per SPEC_20 §2.2 & §2.3,
       when configured strictly via env without secret_store entry and env_lock is active, returns 409).
    """

    def __init__(
        self,
        backend: SecretBackendPort,
        *,
        env_override: dict[str, str] | None = None,
    ) -> None:
        self._backend = backend
        self._env = env_override

    def _read_env(self, provider: ProviderKey) -> str | None:
        env_map = self._env if self._env is not None else os.environ
        for key in PROVIDER_ENV_VARS[provider]:
            val = env_map.get(key, "").strip()
            if val:
                GLOBAL_REDACTOR.register(val)
                return val
        return None

    def get_secret(self, provider: ProviderKey) -> str | None:
        stored = self._backend.read(provider)
        if stored:
            GLOBAL_REDACTOR.register(stored)
            return stored
        return self._read_env(provider)

    def get_status(self, provider: ProviderKey) -> SecretStatus:
        stored = self._backend.read(provider)
        if stored:
            GLOBAL_REDACTOR.register(stored)
            return SecretStatus(provider=provider, configured=True, source="secret_store", writable=True)
        env_val = self._read_env(provider)
        if env_val:
            return SecretStatus(provider=provider, configured=True, source="env", writable=False)
        return SecretStatus(provider=provider, configured=False, source="none", writable=True)

    def set_secret(self, provider: ProviderKey, secret: str) -> SecretStatus:
        cleaned = secret.strip()
        if not cleaned:
            raise ValidationDomainError("empty_secret", "Secret value must not be empty.")
        if len(cleaned) > 4096:
            raise ValidationDomainError("secret_too_long", "Secret exceeds maximum allowed length (4096).")
        current = self.get_status(provider)
        if not current.writable:
            raise ConflictDomainError(
                "secret_locked_by_env",
                f"Provider '{provider}' credential is currently supplied via server environment variable (writable=false).",
            )
        GLOBAL_REDACTOR.register(cleaned)
        self._backend.write(provider, cleaned)
        return SecretStatus(provider=provider, configured=True, source="secret_store", writable=True)

    def delete_secret(self, provider: ProviderKey) -> SecretStatus:
        current = self.get_status(provider)
        if current.source == "env" and not current.writable:
            raise ConflictDomainError(
                "secret_locked_by_env",
                f"Provider '{provider}' credential comes from server environment variable and cannot be deleted via UI.",
            )
        self._backend.delete(provider)
        return self.get_status(provider)
