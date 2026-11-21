"""Windows job assignment is atomic with CreateProcess, including monitor death.

No create-suspended/assign/resume window, inherited job handle, or shell. The
server invokes only installed code; Job Objects are not a hostile-code sandbox.
"""

import ctypes as C
import os
import subprocess
from ctypes import wintypes as W
from pathlib import Path
from typing import Any

from fea_backend.errors import BackendError

SIZE = C.c_size_t
HANDLE = W.HANDLE


class BasicLimits(C.Structure):
    _fields_ = [
        ("process_time", C.c_longlong),
        ("job_time", C.c_longlong),
        ("flags", W.DWORD),
        ("minimum", SIZE),
        ("maximum", SIZE),
        ("active_limit", W.DWORD),
        ("affinity", SIZE),
        ("priority", W.DWORD),
        ("scheduling", W.DWORD),
    ]


class IOCounters(C.Structure):
    _fields_ = [
        (name, C.c_ulonglong)
        for name in (
            "read_ops",
            "write_ops",
            "other_ops",
            "read_bytes",
            "write_bytes",
            "other_bytes",
        )
    ]


class ExtendedLimits(C.Structure):
    _fields_ = [
        ("basic", BasicLimits),
        ("io", IOCounters),
        ("process_memory", SIZE),
        ("job_memory", SIZE),
        ("peak_process_memory", SIZE),
        ("peak_job_memory", SIZE),
    ]


class Accounting(C.Structure):
    _fields_ = [
        ("user", C.c_longlong),
        ("kernel", C.c_longlong),
        ("period_user", C.c_longlong),
        ("period_kernel", C.c_longlong),
        ("page_faults", W.DWORD),
        ("total", W.DWORD),
        ("active", W.DWORD),
        ("terminated", W.DWORD),
    ]


class Startup(C.Structure):
    _fields_ = [
        ("cb", W.DWORD),
        ("reserved", W.LPWSTR),
        ("desktop", W.LPWSTR),
        ("title", W.LPWSTR),
        ("x", W.DWORD),
        ("y", W.DWORD),
        ("width", W.DWORD),
        ("height", W.DWORD),
        ("chars_x", W.DWORD),
        ("chars_y", W.DWORD),
        ("fill", W.DWORD),
        ("flags", W.DWORD),
        ("show", W.WORD),
        ("reserved_size", W.WORD),
        ("reserved_data", C.c_void_p),
        ("stdin", HANDLE),
        ("stdout", HANDLE),
        ("stderr", HANDLE),
    ]


class StartupEx(C.Structure):
    _fields_ = [("startup", Startup), ("attributes", C.c_void_p)]


class ProcessInfo(C.Structure):
    _fields_ = [("process", HANDLE), ("thread", HANDLE), ("pid", W.DWORD), ("tid", W.DWORD)]


def kernel() -> Any:
    # Loading kernel32 is lazy, so importing contracts/CLI remains portable.
    if os.name != "nt":
        raise BackendError("PROCESS_ISOLATION_UNAVAILABLE", "Windows Job Objects required")
    loader = getattr(C, "WinDLL", None)
    if loader is None:
        raise BackendError("PROCESS_ISOLATION_UNAVAILABLE", "Windows kernel loader unavailable")
    k = loader("kernel32", use_last_error=True)
    signatures = {
        "CreateJobObjectW": ([C.c_void_p, W.LPCWSTR], HANDLE),
        "SetInformationJobObject": ([HANDLE, C.c_int, C.c_void_p, W.DWORD], W.BOOL),
        "QueryInformationJobObject": ([HANDLE, C.c_int, C.c_void_p, W.DWORD, C.c_void_p], W.BOOL),
        "InitializeProcThreadAttributeList": (
            [C.c_void_p, W.DWORD, W.DWORD, C.POINTER(SIZE)],
            W.BOOL,
        ),
        "UpdateProcThreadAttribute": (
            [C.c_void_p, W.DWORD, SIZE, C.c_void_p, SIZE, C.c_void_p, C.c_void_p],
            W.BOOL,
        ),
        "DeleteProcThreadAttributeList": ([C.c_void_p], None),
        "CreateProcessW": (
            [
                W.LPCWSTR,
                W.LPWSTR,
                C.c_void_p,
                C.c_void_p,
                W.BOOL,
                W.DWORD,
                C.c_void_p,
                W.LPCWSTR,
                C.c_void_p,
                C.POINTER(ProcessInfo),
            ],
            W.BOOL,
        ),
        "GetExitCodeProcess": ([HANDLE, C.POINTER(W.DWORD)], W.BOOL),
        "WaitForSingleObject": ([HANDLE, W.DWORD], W.DWORD),
        "TerminateJobObject": ([HANDLE, W.UINT], W.BOOL),
        "CloseHandle": ([HANDLE], W.BOOL),
    }
    for name, (args, result) in signatures.items():
        function = getattr(k, name)
        function.argtypes, function.restype = args, result
    return k


def checked(value: Any) -> None:
    if not value:
        # Do not put command line, environment, filesystem paths or OS text in logs.
        raise BackendError("PROCESS_ISOLATION_FAILED", "Windows process isolation call failed")


class WindowsJob:
    """Owns the sole job handle. close() kills all descendants, even after root exit."""

    def __init__(
        self,
        argv: tuple[str, ...],
        cwd: Path,
        environment: dict[str, str],
        memory_bytes: int,
        cpu_seconds: float,
        process_limit: int = 8,
    ) -> None:
        if not argv or memory_bytes < 1 or cpu_seconds <= 0 or process_limit < 1:
            raise ValueError("Positive process limits and command required")
        self.k = kernel()
        import msvcrt

        file_handle = getattr(msvcrt, "get_osfhandle", None)
        if file_handle is None:
            raise BackendError(
                "PROCESS_ISOLATION_UNAVAILABLE", "Windows handle conversion unavailable"
            )
        self.job = self.k.CreateJobObjectW(None, None)
        checked(self.job)
        self.process: Any = None
        self.pid = 0
        self.stdout = -1
        self.stderr = -1
        descriptors: list[int] = []
        attributes: Any = None
        initialized = False
        try:
            limits = ExtendedLimits()
            limits.basic.flags = 0x2000 | 0x200 | 0x4 | 0x8 | 0x400
            limits.basic.job_time = max(1, int(cpu_seconds * 10_000_000))
            limits.basic.active_limit = process_limit
            limits.job_memory = memory_bytes
            checked(self.k.SetInformationJobObject(self.job, 9, C.byref(limits), C.sizeof(limits)))
            out_r, out_w = os.pipe()
            descriptors.extend((out_r, out_w))
            err_r, err_w = os.pipe()
            descriptors.extend((err_r, err_w))
            null = os.open(os.devnull, os.O_RDONLY)
            descriptors.append(null)
            for fd in (null, out_w, err_w):
                os.set_inheritable(fd, True)
            inherited = (HANDLE * 3)(*(file_handle(fd) for fd in (null, out_w, err_w)))
            jobs = (HANDLE * 1)(self.job)
            size = SIZE()
            self.k.InitializeProcThreadAttributeList(None, 2, 0, C.byref(size))
            attributes = C.create_string_buffer(size.value)
            checked(self.k.InitializeProcThreadAttributeList(attributes, 2, 0, C.byref(size)))
            initialized = True
            checked(
                self.k.UpdateProcThreadAttribute(
                    attributes, 0, 0x00020002, inherited, C.sizeof(inherited), None, None
                )
            )
            checked(
                self.k.UpdateProcThreadAttribute(
                    attributes, 0, 0x0002000D, jobs, C.sizeof(jobs), None, None
                )
            )
            startup = StartupEx()
            startup.startup.cb = C.sizeof(startup)
            startup.startup.flags = 0x100  # STARTF_USESTDHANDLES
            startup.startup.stdin, startup.startup.stdout, startup.startup.stderr = inherited
            startup.attributes = C.cast(attributes, C.c_void_p)
            info = ProcessInfo()
            command = C.create_unicode_buffer(subprocess.list2cmdline(argv))
            block = C.create_unicode_buffer(
                "\0".join(
                    f"{key}={value}"
                    for key, value in sorted(environment.items(), key=lambda kv: kv[0].upper())
                )
                + "\0\0"
            )
            checked(
                self.k.CreateProcessW(
                    argv[0],
                    command,
                    None,
                    None,
                    True,
                    0x00080000 | 0x00000400 | 0x08000000,
                    block,
                    str(cwd),
                    C.byref(startup),
                    C.byref(info),
                )
            )
            self.process, self.pid = info.process, int(info.pid)
            self.k.CloseHandle(info.thread)
            self.stdout, self.stderr = out_r, err_r
            descriptors.remove(out_r)
            descriptors.remove(err_r)
        except BaseException:
            self.close()
            raise
        finally:
            if initialized:
                self.k.DeleteProcThreadAttributeList(attributes)
            for fd in descriptors:
                os.close(fd)

    def poll(self) -> int | None:
        if not self.process:
            raise RuntimeError("Process handle closed")
        wait = self.k.WaitForSingleObject(self.process, 0)
        if wait == 0x102:
            return None
        checked(wait == 0)
        code = W.DWORD()
        checked(self.k.GetExitCodeProcess(self.process, C.byref(code)))
        return int(code.value)

    def measurements(self) -> tuple[int, int, int]:
        accounting, limits = Accounting(), ExtendedLimits()
        checked(
            self.k.QueryInformationJobObject(
                self.job, 1, C.byref(accounting), C.sizeof(accounting), None
            )
        )
        checked(
            self.k.QueryInformationJobObject(self.job, 9, C.byref(limits), C.sizeof(limits), None)
        )
        return (
            (int(accounting.user) + int(accounting.kernel)) // 10_000,
            int(limits.peak_job_memory),
            int(accounting.active),
        )

    def terminate_tree(self) -> None:
        if self.job:
            checked(self.k.TerminateJobObject(self.job, 0xFEA))

    def close(self) -> None:
        if self.job:
            self.k.CloseHandle(self.job)
            self.job = None
        if self.process:
            self.k.CloseHandle(self.process)
            self.process = None
        for name in ("stdout", "stderr"):
            fd = getattr(self, name)
            if fd >= 0:
                os.close(fd)
                setattr(self, name, -1)
