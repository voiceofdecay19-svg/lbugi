import json
import os
import tempfile
from pathlib import Path


class CredentialStore:
    """Keep provider keys in memory; persist them encrypted with Windows DPAPI."""

    def __init__(self, path=None):
        self._values = {}
        self._path = None
        self._windows = os.name == "nt"
        if self._windows:
            app_data = Path(os.environ.get("APPDATA", Path.home()))
            self._path = Path(path) if path else app_data / "HEXED" / "credentials.bin"
            if self._path.exists():
                self._values = json.loads(self._unprotect(self._path.read_bytes()).decode("utf-8"))

    def get(self, provider):
        return self._values.get(provider, "")

    def has(self, provider):
        return bool(self.get(provider))

    def set(self, provider, value):
        value = value.strip()
        if len(value) > 8192:
            raise ValueError("API keys must be 8192 characters or fewer.")
        if value:
            self._values[provider] = value
        else:
            self._values.pop(provider, None)
        if self._windows:
            self._save()

    def _save(self):
        self._path.parent.mkdir(parents=True, exist_ok=True)
        encrypted = self._protect(
            json.dumps(self._values, separators=(",", ":")).encode("utf-8")
        )
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=self._path.parent, prefix=".credentials-", delete=False
            ) as file:
                temporary = Path(file.name)
                file.write(encrypted)
            os.replace(temporary, self._path)
        finally:
            if temporary and temporary.exists():
                temporary.unlink()

    @staticmethod
    def _data_blob(data):
        import ctypes
        from ctypes import wintypes

        buffer = ctypes.create_string_buffer(data)
        blob = (wintypes.DWORD, ctypes.POINTER(ctypes.c_ubyte))
        class DataBlob(ctypes.Structure):
            _fields_ = [("cbData", blob[0]), ("pbData", blob[1])]

        result = DataBlob(
            len(data),
            ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)),
        )
        return DataBlob, buffer, result

    @classmethod
    def _protect(cls, data):
        import ctypes
        from ctypes import wintypes

        DataBlob, source_buffer, source = cls._data_blob(data)
        output = DataBlob()
        crypt32 = ctypes.WinDLL("Crypt32.dll", use_last_error=True)
        protect = crypt32.CryptProtectData
        protect.argtypes = [
            ctypes.POINTER(DataBlob), wintypes.LPCWSTR, ctypes.POINTER(DataBlob),
            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DataBlob),
        ]
        protect.restype = wintypes.BOOL
        if not protect(ctypes.byref(source), "HEXED API credentials", None, None, None, 1, ctypes.byref(output)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return ctypes.string_at(output.pbData, output.cbData)
        finally:
            _local_free(output.pbData)

    @classmethod
    def _unprotect(cls, data):
        import ctypes
        from ctypes import wintypes

        DataBlob, source_buffer, source = cls._data_blob(data)
        output = DataBlob()
        crypt32 = ctypes.WinDLL("Crypt32.dll", use_last_error=True)
        unprotect = crypt32.CryptUnprotectData
        unprotect.argtypes = [
            ctypes.POINTER(DataBlob), ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(DataBlob), ctypes.c_void_p, ctypes.c_void_p,
            wintypes.DWORD, ctypes.POINTER(DataBlob),
        ]
        unprotect.restype = wintypes.BOOL
        if not unprotect(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return ctypes.string_at(output.pbData, output.cbData)
        finally:
            _local_free(output.pbData)


def _local_free(pointer):
    import ctypes

    local_free = ctypes.WinDLL("Kernel32.dll").LocalFree
    local_free.argtypes = [ctypes.c_void_p]
    local_free.restype = ctypes.c_void_p
    local_free(pointer)
