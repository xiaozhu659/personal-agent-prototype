"""Windows current-user credential storage for local development runs."""

from __future__ import annotations

from collections.abc import Mapping
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import secrets
from typing import Protocol


APPLICATION_ENTROPY = b"DormAgent/deepseek-api-key/v1"
CREDENTIAL_DIRECTORY = Path("DormAgent") / "credentials"
CREDENTIAL_FILE_NAME = "deepseek_api_key.dpapi"
MAX_CREDENTIAL_FILE_BYTES = 64 * 1024
MIN_API_KEY_LENGTH = 16
MAX_API_KEY_LENGTH = 512
_CRYPTPROTECT_UI_FORBIDDEN = 0x1


class CredentialStoreError(RuntimeError):
    """A failure that is safe to print without exposing a credential."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


class CredentialCipher(Protocol):
    def protect(self, plaintext: bytes, entropy: bytes) -> bytes: ...

    def unprotect(self, ciphertext: bytes, entropy: bytes) -> bytes: ...


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def _input_blob(data: bytes) -> tuple[_DataBlob, ctypes.Array[ctypes.c_ubyte]]:
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    blob = _DataBlob(
        len(data),
        ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)),
    )
    return blob, buffer


class WindowsDpapiCipher:
    """Encrypt with DPAPI scoped to the current Windows account."""

    def __init__(self) -> None:
        if os.name != "nt":
            raise CredentialStoreError(
                "Windows DPAPI is unavailable on this operating system",
                code="DPAPI_UNAVAILABLE",
            )
        self._crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        self._protect = self._crypt32.CryptProtectData
        self._protect.argtypes = [
            ctypes.POINTER(_DataBlob),
            wintypes.LPCWSTR,
            ctypes.POINTER(_DataBlob),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_DataBlob),
        ]
        self._protect.restype = wintypes.BOOL

        self._unprotect = self._crypt32.CryptUnprotectData
        self._unprotect.argtypes = [
            ctypes.POINTER(_DataBlob),
            ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(_DataBlob),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_DataBlob),
        ]
        self._unprotect.restype = wintypes.BOOL

        self._local_free = self._kernel32.LocalFree
        self._local_free.argtypes = [wintypes.HLOCAL]
        self._local_free.restype = wintypes.HLOCAL

    def _run(
        self,
        operation: object,
        data: bytes,
        entropy: bytes,
        *,
        code: str,
    ) -> bytes:
        if not isinstance(data, bytes) or not isinstance(entropy, bytes):
            raise CredentialStoreError(
                "credential encryption input is invalid",
                code="CREDENTIAL_INVALID",
            )
        input_data, input_buffer = _input_blob(data)
        entropy_data, entropy_buffer = _input_blob(entropy)
        output_data = _DataBlob()
        try:
            success = operation(
                ctypes.byref(input_data),
                None,
                ctypes.byref(entropy_data),
                None,
                None,
                _CRYPTPROTECT_UI_FORBIDDEN,
                ctypes.byref(output_data),
            )
            if not success:
                error_number = ctypes.get_last_error()
                raise CredentialStoreError(
                    f"Windows DPAPI operation failed (error {error_number})",
                    code=code,
                )
            return ctypes.string_at(output_data.pbData, output_data.cbData)
        finally:
            if output_data.pbData:
                self._local_free(output_data.pbData)
            if input_buffer:
                ctypes.memset(input_buffer, 0, len(input_buffer))
            if entropy_buffer:
                ctypes.memset(entropy_buffer, 0, len(entropy_buffer))

    def protect(self, plaintext: bytes, entropy: bytes) -> bytes:
        try:
            return self._run(
                self._protect,
                plaintext,
                entropy,
                code="DPAPI_PROTECT_FAILED",
            )
        except CredentialStoreError:
            raise
        except Exception:
            raise CredentialStoreError(
                "Windows DPAPI encryption failed",
                code="DPAPI_PROTECT_FAILED",
            ) from None

    def unprotect(self, ciphertext: bytes, entropy: bytes) -> bytes:
        try:
            return self._run(
                self._unprotect,
                ciphertext,
                entropy,
                code="DPAPI_UNPROTECT_FAILED",
            )
        except CredentialStoreError:
            raise
        except Exception:
            raise CredentialStoreError(
                "Windows DPAPI decryption failed",
                code="DPAPI_UNPROTECT_FAILED",
            ) from None


def default_credential_path(
    environment: Mapping[str, str] | None = None,
) -> Path:
    env = os.environ if environment is None else environment
    local_appdata = env.get("LOCALAPPDATA", "").strip()
    if not local_appdata:
        raise CredentialStoreError(
            "LOCALAPPDATA is not available",
            code="CREDENTIAL_PATH_UNAVAILABLE",
        )
    return (
        Path(local_appdata).expanduser().resolve()
        / CREDENTIAL_DIRECTORY
        / CREDENTIAL_FILE_NAME
    )


def validate_api_key(api_key: str) -> str:
    if not isinstance(api_key, str):
        raise CredentialStoreError(
            "API key must be text",
            code="CREDENTIAL_INVALID",
        )
    if not MIN_API_KEY_LENGTH <= len(api_key) <= MAX_API_KEY_LENGTH:
        raise CredentialStoreError(
            "API key length is invalid",
            code="CREDENTIAL_INVALID",
        )
    if any(character < "!" or character > "~" for character in api_key):
        raise CredentialStoreError(
            "API key contains unsupported characters",
            code="CREDENTIAL_INVALID",
        )
    return api_key


class SavedCredentialStore:
    """Atomically save and load one DPAPI-protected credential."""

    def __init__(
        self,
        path: Path | None = None,
        *,
        cipher: CredentialCipher | None = None,
    ) -> None:
        self.path = (path or default_credential_path()).expanduser().resolve()
        self._cipher = cipher or WindowsDpapiCipher()

    def exists(self) -> bool:
        return self.path.is_file()

    def save(self, api_key: str) -> None:
        plaintext = validate_api_key(api_key).encode("ascii")
        try:
            protected = self._cipher.protect(plaintext, APPLICATION_ENTROPY)
        except CredentialStoreError:
            raise
        except Exception:
            raise CredentialStoreError(
                "credential encryption failed",
                code="CREDENTIAL_ENCRYPT_FAILED",
            ) from None
        finally:
            if plaintext:
                mutable = (ctypes.c_ubyte * len(plaintext)).from_buffer_copy(plaintext)
                ctypes.memset(mutable, 0, len(mutable))
        if not isinstance(protected, bytes) or not protected:
            raise CredentialStoreError(
                "credential encryption returned no data",
                code="CREDENTIAL_ENCRYPT_FAILED",
            )

        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temp = self.path.with_name(
            f".{self.path.name}.{os.getpid()}.{secrets.token_hex(8)}.tmp"
        )
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_BINARY"):
            flags |= os.O_BINARY
        descriptor: int | None = None
        try:
            descriptor = os.open(temp, flags, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = None
                handle.write(protected)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, self.path)
        except Exception:
            raise CredentialStoreError(
                "credential file could not be saved",
                code="CREDENTIAL_WRITE_FAILED",
            ) from None
        finally:
            if descriptor is not None:
                os.close(descriptor)
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass

    def load(self) -> str:
        if not self.path.is_file():
            raise CredentialStoreError(
                "saved credential was not found",
                code="CREDENTIAL_MISSING",
            )
        try:
            size = self.path.stat().st_size
            if not 0 < size <= MAX_CREDENTIAL_FILE_BYTES:
                raise CredentialStoreError(
                    "saved credential file size is invalid",
                    code="CREDENTIAL_CORRUPT",
                )
            protected = self.path.read_bytes()
            plaintext = self._cipher.unprotect(protected, APPLICATION_ENTROPY)
        except CredentialStoreError:
            raise
        except Exception:
            raise CredentialStoreError(
                "saved credential could not be decrypted",
                code="CREDENTIAL_DECRYPT_FAILED",
            ) from None
        if not isinstance(plaintext, bytes):
            raise CredentialStoreError(
                "saved credential decryption returned invalid data",
                code="CREDENTIAL_DECRYPT_FAILED",
            )
        try:
            return validate_api_key(plaintext.decode("ascii"))
        except (UnicodeDecodeError, CredentialStoreError):
            raise CredentialStoreError(
                "saved credential is invalid",
                code="CREDENTIAL_DECRYPT_FAILED",
            ) from None
        finally:
            if plaintext:
                mutable = (ctypes.c_ubyte * len(plaintext)).from_buffer_copy(plaintext)
                ctypes.memset(mutable, 0, len(mutable))

    def delete(self) -> bool:
        if not self.path.exists():
            return False
        try:
            self.path.unlink()
        except OSError:
            raise CredentialStoreError(
                "saved credential could not be deleted",
                code="CREDENTIAL_DELETE_FAILED",
            ) from None
        return True


__all__ = [
    "APPLICATION_ENTROPY",
    "CREDENTIAL_DIRECTORY",
    "CREDENTIAL_FILE_NAME",
    "CredentialCipher",
    "CredentialStoreError",
    "SavedCredentialStore",
    "WindowsDpapiCipher",
    "default_credential_path",
    "validate_api_key",
]
