"""One non-inheritable Windows job handle per slot, also for non-service workers."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_EXTENDED_LIMIT_INFORMATION = 9


class _Limits(ctypes.Structure):
    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION. Only LimitFlags is set.
    _fields_ = [
        ("per_process_time", ctypes.c_int64),
        ("per_job_time", ctypes.c_int64),
        ("flags", wintypes.DWORD),
        ("minimum_working_set", ctypes.c_size_t),
        ("maximum_working_set", ctypes.c_size_t),
        ("active_process_limit", wintypes.DWORD),
        ("affinity", ctypes.c_size_t),
        ("priority_class", wintypes.DWORD),
        ("scheduling_class", wintypes.DWORD),
        ("io_counters", ctypes.c_uint64 * 6),
        ("memory_limits_and_peaks", ctypes.c_size_t * 4),
    ]


_kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
_kernel.CreateJobObjectW.restype = wintypes.HANDLE
_kernel.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.POINTER(_Limits), wintypes.DWORD)
_kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
_kernel.CloseHandle.argtypes = (wintypes.HANDLE,)


class Job:
    def __init__(self, process_handle: int):
        handle = _kernel.CreateJobObjectW(None, None)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = _Limits(flags=_LIMIT_KILL_ON_JOB_CLOSE)
        if not _kernel.SetInformationJobObject(
            handle, _EXTENDED_LIMIT_INFORMATION, ctypes.byref(limits), ctypes.sizeof(limits)
        ) or not _kernel.AssignProcessToJobObject(handle, process_handle):
            error = ctypes.get_last_error()
            _kernel.CloseHandle(handle)
            raise ctypes.WinError(error)
        self._handle = handle

    def close(self) -> None:
        # The parent owns the only handle. Closing it terminates even grandchildren
        # whose direct parent has already exited.
        if not _kernel.CloseHandle(self._handle):
            raise ctypes.WinError(ctypes.get_last_error())
