"""
Izolyatsiyalangan kod ijro muhiti (Sandbox Runner).

Har bir til uchun past darajadagi "ishga tushirish" funksiyalari shu yerda.
Baholash (test keyslar, formatlar, etalon bilan solishtirish) mantig'i
`apps.sandbox.grading` modulida joylashgan.

Xavfsizlik qatlamlari (defence in depth):
1. Toza muhit o'zgaruvchilari (.env, SECRET_KEY, DB parollari uzatilmaydi).
2. Windows: Job Object (xotira, jarayonlar soni, UI cheklovlari). Jarayon
   SUSPENDED holatda yaratiladi, Job'ga biriktirilgandan keyingina ishga tushadi
   (biriktirishdan oldin bola jarayon yaratib qochib qolish imkoni yo'q).
   Linux/macOS: setrlimit (RLIMIT_AS, RLIMIT_CPU, RLIMIT_FSIZE, RLIMIT_CORE).
3. Python: audit hook - sandbox papkasidan tashqarida yozish/o'chirish/
   ro'yxatlash, tarmoq, yangi jarayon, ctypes/_winapi/winreg va gc orqali
   introspeksiya taqiqlangan.
4. Node.js: rasmiy `--permission` rejimi (fayl tizimiga yozish, child_process,
   worker, native addon taqiqlangan) + modul darajasidagi qo'riqchi.
5. Go: importlar oq ro'yxati (os/exec, net, syscall, unsafe, ... taqiqlangan),
   CGO o'chirilgan.
6. C++: faqat <standart> sarlavhalar, preprotsessordan keyingi kodda xavfli
   identifikatorlar (fopen, system, ofstream, asm, LoadLibrary...) taqiqlangan.
   Java: JVM Security Manager (JDK<=23) + API nomlari oq/qora ro'yxati.
   Ikkalasi ham SANDBOX_ALLOW_NATIVE=True bo'lgandagina ishlaydi.
7. SQL: xotiradagi alohida baza, faqat SELECT/WITH, vaqt va qatorlar chegarasi.

MUHIM: Production uchun eng ishonchli yechim - ijro serverini alohida,
huquqlari cheklangan foydalanuvchi va tarmoqsiz konteynerda ishga tushirish.
"""
import os
import sys
import time
import subprocess
import tempfile
import sqlite3
import shutil
import re
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Sequence
from django.conf import settings


@dataclass
class ExecutionResult:
    status: str
    is_passed: bool
    stdout: str = ""
    stderr: str = ""
    compiler_output: str = ""
    execution_time_ms: int = 0
    table_columns: List[str] = field(default_factory=list)
    table_rows: List[List[Any]] = field(default_factory=list)
    error_message: str = ""


def _cfg(name: str, default):
    return getattr(settings, name, default)


def _timeout_default() -> int:
    return int(_cfg('EXECUTION_TIMEOUT_SECONDS', 4))


def _max_output() -> int:
    return int(_cfg('MAX_OUTPUT_BYTES', 65536))


def _max_memory_mb() -> int:
    return int(_cfg('MAX_MEMORY_MB', 128))


def cpp_standard() -> str:
    """C++ standarti (GCC 13+ da c++23 to'liq qo'llab-quvvatlanadi)."""
    std = str(_cfg('CPP_STANDARD', 'c++23')).strip().lower()
    return std if re.fullmatch(r'(gnu|c)\+\+(17|20|23|26)', std) else 'c++23'


_VERSION_CACHE: Dict[str, str] = {}


def runtime_version(lang: str) -> str:
    """Serverdagi haqiqiy ijro muhiti versiyasi (masalan: '3.13.15', 'v24.22.0'). Topilmasa ''."""
    if lang in _VERSION_CACHE:
        return _VERSION_CACHE[lang]
    version = ''
    try:
        def out(cmd):
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15, env=get_clean_env())
            return (r.stdout or '') + (r.stderr or '')
        if lang == 'python':
            version = out([python_interpreter(), '-c', 'import platform;print(platform.python_version())']).strip()
        elif lang == 'javascript' and find_node_runtime():
            version = out([find_node_runtime(), '--version']).strip().lstrip('v')
        elif lang == 'go' and find_go_compiler():
            m = re.search(r'go(\d+\.\d+(?:\.\d+)?)', out([find_go_compiler(), 'version']))
            version = m.group(1) if m else ''
        elif lang == 'cpp' and find_cpp_compiler():
            version = out([find_cpp_compiler(), '-dumpfullversion']).strip()
        elif lang == 'java' and find_java_tools()[1]:
            m = re.search(r'version "([\d.]+)', out([find_java_tools()[1], '-version']))
            version = m.group(1) if m else ''
        elif lang == 'sql':
            version = sqlite3.sqlite_version
    except (OSError, subprocess.SubprocessError):
        version = ''
    version = version.splitlines()[0][:30] if version else ''
    _VERSION_CACHE[lang] = version
    return version


def native_runtimes_allowed() -> bool:
    """C++/Java kabi to'liq izolyatsiya qilib bo'lmaydigan tillarga ruxsat."""
    return bool(_cfg('SANDBOX_ALLOW_NATIVE', False))


# Sanitized minimal environment (No secrets, no DB passwords, no .env)
def get_clean_env(extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    allowed_keys = ['PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'COMSPEC', 'PATHEXT', 'LANG']
    env = {k: os.environ[k] for k in allowed_keys if k in os.environ}
    env['PYTHONIOENCODING'] = 'utf-8'
    if extra:
        env.update(extra)
    return env


def _truncate(text: str, limit: Optional[int] = None) -> str:
    limit = limit or _max_output()
    if text and len(text.encode('utf-8', errors='replace')) > limit:
        return text[:limit] + "\n... [Chiqish hajmi chegarasidan oshdi va qisqartirildi]"
    return text or ""


# -------------------------------------------------------------
# WINDOWS JOB OBJECT RESOURCE LIMITER
# -------------------------------------------------------------
class JobObjectSandbox:
    """Windows Job Object or Process Resource Limiter"""
    def __init__(self, memory_mb: int = 128, max_processes: int = 2):
        self.handle = None
        self.is_active = False
        if os.name == 'nt':
            try:
                import ctypes
                from ctypes import wintypes
                kernel32 = ctypes.windll.kernel32
                hJob = kernel32.CreateJobObjectW(None, None)
                if hJob:
                    JobObjectExtendedLimitInformation = 9
                    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
                    JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
                    JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008

                    class IO_COUNTERS(ctypes.Structure):
                        _fields_ = [
                            ('ReadOperationCount', ctypes.c_uint64),
                            ('WriteOperationCount', ctypes.c_uint64),
                            ('OtherOperationCount', ctypes.c_uint64),
                            ('ReadTransferCount', ctypes.c_uint64),
                            ('WriteTransferCount', ctypes.c_uint64),
                            ('OtherTransferCount', ctypes.c_uint64),
                        ]

                    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
                        _fields_ = [
                            ('PerProcessUserTimeLimit', ctypes.c_int64),
                            ('PerJobUserTimeLimit', ctypes.c_int64),
                            ('LimitFlags', wintypes.DWORD),
                            ('MinimumWorkingSetSize', ctypes.c_size_t),
                            ('MaximumWorkingSetSize', ctypes.c_size_t),
                            ('ActiveProcessLimit', wintypes.DWORD),
                            ('Affinity', ctypes.c_size_t),
                            ('PriorityClass', wintypes.DWORD),
                            ('SchedulingClass', wintypes.DWORD),
                        ]

                    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
                        _fields_ = [
                            ('BasicLimitInformation', JOBOBJECT_BASIC_LIMIT_INFORMATION),
                            ('IoInfo', IO_COUNTERS),
                            ('ProcessMemoryLimit', ctypes.c_size_t),
                            ('JobMemoryLimit', ctypes.c_size_t),
                            ('PeakProcessMemoryLimit', ctypes.c_size_t),
                            ('PeakJobMemoryLimit', ctypes.c_size_t),
                        ]

                    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
                    info.BasicLimitInformation.LimitFlags = (
                        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE |
                        JOB_OBJECT_LIMIT_PROCESS_MEMORY |
                        JOB_OBJECT_LIMIT_ACTIVE_PROCESS
                    )
                    info.BasicLimitInformation.ActiveProcessLimit = max_processes
                    info.ProcessMemoryLimit = memory_mb * 1024 * 1024
                    res = kernel32.SetInformationJobObject(
                        hJob,
                        JobObjectExtendedLimitInformation,
                        ctypes.byref(info),
                        ctypes.sizeof(info)
                    )
                    if res:
                        # OS darajasida UI, ish stoli va desktop handle cheklovlarini biriktirish
                        try:
                            class JOBOBJECT_BASIC_UI_RESTRICTIONS(ctypes.Structure):
                                _fields_ = [('UIRestrictionsClass', wintypes.DWORD)]
                            
                            ui_info = JOBOBJECT_BASIC_UI_RESTRICTIONS()
                            ui_info.UIRestrictionsClass = (
                                0x00000001 | # JOB_OBJECT_UILIMIT_HANDLES
                                0x00000002 | # JOB_OBJECT_UILIMIT_READCLIPBOARD
                                0x00000004 | # JOB_OBJECT_UILIMIT_WRITECLIPBOARD
                                0x00000020 | # JOB_OBJECT_UILIMIT_GLOBALATOMS
                                0x00000040 | # JOB_OBJECT_UILIMIT_DESKTOP
                                0x00000080   # JOB_OBJECT_UILIMIT_EXITWINDOWS
                            )
                            kernel32.SetInformationJobObject(
                                hJob,
                                4, # JobObjectBasicUIRestrictions
                                ctypes.byref(ui_info),
                                ctypes.sizeof(ui_info)
                            )
                        except Exception:
                            pass
                        self.handle = hJob
                        self.is_active = True
            except Exception:
                self.is_active = False

    def assign_process(self, proc: subprocess.Popen) -> bool:
        if os.name == 'nt':
            if not self.handle or not self.is_active:
                return False
            try:
                import ctypes
                kernel32 = ctypes.windll.kernel32
                return bool(kernel32.AssignProcessToJobObject(self.handle, int(proc._handle)))
            except Exception:
                return False
        return True

    def close(self):
        if os.name == 'nt' and self.handle:
            try:
                import ctypes
                ctypes.windll.kernel32.CloseHandle(self.handle)
            except Exception:
                pass
            self.handle = None


# -------------------------------------------------------------
# PROCESS RUNNER (umumiy)
# -------------------------------------------------------------
CREATE_SUSPENDED = 0x00000004
CREATE_NO_WINDOW = 0x08000000


def _resume_process(proc: subprocess.Popen) -> bool:
    """SUSPENDED holatda yaratilgan Windows jarayonini davom ettiradi."""
    try:
        import ctypes
        ntdll = ctypes.windll.ntdll
        return ntdll.NtResumeProcess(int(proc._handle)) == 0
    except Exception:
        return False


def _posix_limits(memory_mb: int, cpu_seconds: int):
    """Linux/macOS: bola jarayonga resurs limitlarini o'rnatadi (preexec_fn)."""
    def _apply():
        import resource
        mem = memory_mb * 1024 * 1024
        for res_name, value in (
            ('RLIMIT_AS', mem),
            ('RLIMIT_CPU', cpu_seconds),
            ('RLIMIT_FSIZE', 10 * 1024 * 1024),
            ('RLIMIT_CORE', 0),
        ):
            res = getattr(resource, res_name, None)
            if res is None:
                continue
            try:
                resource.setrlimit(res, (value, value))
            except (ValueError, OSError):
                pass
        try:
            os.setsid()
        except OSError:
            pass
    return _apply


@dataclass
class ProcessOutcome:
    ok_started: bool
    timed_out: bool = False
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""
    elapsed_ms: int = 0
    error: str = ""


def run_sandboxed_process(cmd: Sequence[str], *, stdin_data: str = "", cwd: str, timeout: float,
                          memory_mb: int, max_processes: int = 1,
                          env: Optional[Dict[str, str]] = None) -> ProcessOutcome:
    """
    Buyruqni cheklangan muhitda bajaradi.
    Windows'da Job Object biriktirilmasa, jarayon umuman ishga tushmaydi.
    """
    env = env if env is not None else get_clean_env()
    popen_kwargs = dict(
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        cwd=cwd, env=env, text=True, encoding='utf-8', errors='replace',
    )
    job = None
    if os.name == 'nt':
        job = JobObjectSandbox(memory_mb=memory_mb, max_processes=max_processes)
        if not job.is_active:
            return ProcessOutcome(ok_started=False, error=(
                "Xavfsiz ajratilgan ijro muhiti (OS Job Object) faollashtirilmadi. "
                "Kod xavfsizlik talablari sababli bajarilmadi."))
        popen_kwargs['creationflags'] = CREATE_SUSPENDED | CREATE_NO_WINDOW
    else:
        popen_kwargs['preexec_fn'] = _posix_limits(memory_mb, int(timeout) + 1)

    try:
        start = time.perf_counter()
        try:
            proc = subprocess.Popen(list(cmd), **popen_kwargs)
        except (OSError, ValueError) as exc:
            return ProcessOutcome(ok_started=False, error=f"Jarayonni ishga tushirib bo'lmadi: {exc}")

        if job is not None:
            if not job.assign_process(proc) or not _resume_process(proc):
                proc.kill()
                proc.communicate()
                return ProcessOutcome(ok_started=False, error=(
                    "Jarayonni xavfsiz Job Object muhitiga biriktirib bo'lmadi. "
                    "Kod xavfsizlik maqsadida to'xtatildi."))
        try:
            stdout, stderr = proc.communicate(input=stdin_data or "", timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.communicate(timeout=2)
            except Exception:
                pass
            return ProcessOutcome(ok_started=True, timed_out=True,
                                  elapsed_ms=int(timeout * 1000))
        elapsed = int((time.perf_counter() - start) * 1000)
        return ProcessOutcome(ok_started=True, returncode=proc.returncode,
                              stdout=_truncate(stdout), stderr=_truncate(stderr, 16384),
                              elapsed_ms=elapsed)
    finally:
        if job is not None:
            job.close()


def _memory_exceeded(outcome: ProcessOutcome) -> bool:
    err = (outcome.stderr or '')
    return 'MemoryError' in err or 'bad_alloc' in err or 'out of memory' in err.lower()


def _outcome_to_result(outcome: ProcessOutcome, timeout: float, *, compiler_output: str = "",
                       security_marker: str = "Xavfsizlik qoidasi") -> ExecutionResult:
    if not outcome.ok_started:
        return ExecutionResult(status="runtime_unavailable", is_passed=False, error_message=outcome.error)
    if outcome.timed_out:
        return ExecutionResult(status="time_limit_exceeded", is_passed=False,
                               compiler_output=compiler_output,
                               error_message=f"Belgilangan vaqt chegarasidan oshdi ({int(timeout)} soniya). "
                                             f"Cheksiz sikl yoki juda sekin algoritm bo'lishi mumkin.",
                               execution_time_ms=outcome.elapsed_ms)
    if outcome.returncode != 0:
        if _memory_exceeded(outcome):
            return ExecutionResult(status="memory_limit_exceeded", is_passed=False,
                                   stdout=outcome.stdout.strip(), stderr=outcome.stderr.strip(),
                                   compiler_output=compiler_output,
                                   error_message=f"Xotira chegarasidan oshdi ({_max_memory_mb()} MB).",
                                   execution_time_ms=outcome.elapsed_ms)
        msg = "Bajarilish vaqtida xatolik yuz berdi"
        if security_marker and security_marker in (outcome.stderr or ''):
            msg = "Xavfsizlik cheklovi buzildi: ruxsat berilmagan fayl, tarmoq, modul yoki buyruq chaqirildi."
        return ExecutionResult(status="runtime_error", is_passed=False,
                               stdout=outcome.stdout.strip(), stderr=outcome.stderr.strip(),
                               compiler_output=compiler_output, error_message=msg,
                               execution_time_ms=outcome.elapsed_ms)
    return ExecutionResult(status="accepted", is_passed=True,
                           stdout=outcome.stdout.strip(), stderr=outcome.stderr.strip(),
                           compiler_output=compiler_output, execution_time_ms=outcome.elapsed_ms)


# -------------------------------------------------------------
# 1. PYTHON RUNNER (AUDIT HOOK + JOB OBJECT / RLIMIT)
# -------------------------------------------------------------
# Eslatma: shablon ichida {{ va }} ishlatilmaydi - qiymatlar __PLACEHOLDER__ orqali qo'yiladi.
PYTHON_GUARD_TEMPLATE = r'''# -*- coding: utf-8 -*-
import sys, os, io, contextlib, inspect

def _install_guard(sandbox_dir, read_only_roots):
    import os as _os
    from os import path as _p
    sandbox_dir = _p.normcase(_p.realpath(sandbox_dir))
    read_only_roots = tuple(_p.normcase(_p.realpath(r)) for r in read_only_roots)
    secret_names = ('.env', '.sqlite3', '.db', 'secret', 'id_rsa', '.pem', '.key')
    blocked_modules = frozenset((
        'ctypes', '_ctypes', '_winapi', 'winreg', '_winreg', 'msvcrt', 'socket', '_socket',
        'ssl', '_ssl', 'subprocess', '_posixsubprocess', 'multiprocessing', '_multiprocessing',
        'mmap', 'pty', 'fcntl', 'resource', 'webbrowser', 'tkinter', '_tkinter', 'turtle',
        'ftplib', 'smtplib', 'telnetlib', 'urllib.request', 'http.client', 'http.server',
        'asyncio', 'select', 'selectors', '_overlapped', '_testcapi', '_interpreters',
        '_xxsubinterpreters', 'faulthandler',
    ))
    deny_prefixes = ('socket.', 'ctypes.', '_winapi.', 'winreg.', 'msvcrt.', 'gc.', 'subprocess.',
                     'urllib.', 'webbrowser.', 'sys.remote_exec', 'cpython.remove_audit_hook')
    deny_events = frozenset((
        'os.system', 'os.exec', 'os.spawn', 'os.posix_spawn', 'os.fork', 'os.forkpty',
        'os.startfile', 'os.kill', 'os.killpg', 'os.putenv', 'os.unsetenv', 'os.chdir',
        'os.add_dll_directory', 'os.chown', 'os.lchown', 'os.chflags', 'os.lchflags',
        'os.setxattr', 'os.removexattr', 'shutil.rmtree', 'shutil.chown', 'shutil.make_archive',
        'shutil.unpack_archive', 'sys.setprofile', 'sys.settrace', 'sys._current_frames',
        'function.__new__', 'code.__new__', 'cpython._PySys_ClearAuditHooks',
        'sqlite3.enable_load_extension', 'sqlite3.load_extension',
    ))
    path_mutating = frozenset((
        'os.remove', 'os.rename', 'os.rmdir', 'os.mkdir', 'os.chmod', 'os.link', 'os.symlink',
        'os.truncate', 'os.utime', 'shutil.copyfile', 'shutil.copymode', 'shutil.copystat',
        'shutil.copytree', 'shutil.move',
    ))
    path_listing = frozenset(('os.listdir', 'os.scandir', 'glob.glob', 'glob.glob/2', 'os.walk'))
    write_flags = getattr(_os, 'O_WRONLY', 1) | getattr(_os, 'O_RDWR', 2) | getattr(_os, 'O_APPEND', 8) \
        | getattr(_os, 'O_CREAT', 0x100) | getattr(_os, 'O_TRUNC', 0x200)

    def _deny(msg):
        raise PermissionError("Xavfsizlik qoidasi: " + msg)

    def _norm(target):
        if isinstance(target, int):
            return None
        if isinstance(target, bytes):
            target = target.decode('utf-8', 'replace')
        if hasattr(target, '__fspath__'):
            target = target.__fspath__()
        if not isinstance(target, str):
            _deny("noma'lum fayl yo'li turi")
        return _p.normcase(_p.realpath(target))

    def _inside(path, root):
        return path == root or path.startswith(root + _p.sep)

    def _check_secret(path):
        base = _p.basename(path)
        for s in secret_names:
            if s in base:
                _deny("maxfiy faylga kirish taqiqlangan")

    def hook(event, args):
        if event == 'import':
            name = args[0] if args else ''
            if isinstance(name, str):
                top = name.split('.')[0]
                if top in blocked_modules or name in blocked_modules:
                    _deny("'" + name + "' modulini ishlatish taqiqlangan")
            return
        if event in ('open', 'io.open', 'os.open'):
            target = args[0] if args else None
            path = _norm(target)
            if path is None:
                return
            _check_secret(path)
            if _inside(path, sandbox_dir):
                return
            mode = args[1] if len(args) > 1 else 'r'
            flags = args[2] if len(args) > 2 else 0
            writing = (isinstance(mode, str) and any(c in mode for c in 'wax+')) or \
                      (isinstance(flags, int) and (flags & write_flags))
            if writing:
                _deny("ish papkasidan tashqariga yozish taqiqlangan")
            for root in read_only_roots:
                if _inside(path, root):
                    return
            _deny("loyiha yoki tizim fayllariga kirish taqiqlangan")
        if event == 'sqlite3.connect':
            db = args[0] if args else ':memory:'
            if db in (':memory:', '', b':memory:'):
                return
            path = _norm(db)
            if path is not None and not _inside(path, sandbox_dir):
                _deny("faqat xotiradagi (:memory:) SQLite bazasiga ruxsat etiladi")
            return
        if event in deny_events or event.startswith(deny_prefixes):
            _deny("'" + event + "' amali taqiqlangan")
        if event in path_listing:
            a = args[0] if args else None
            if a is None or isinstance(a, int):
                return
            path = _norm(a)
            if path is None or _inside(path, sandbox_dir):
                return
            for root in read_only_roots:
                if _inside(path, root):
                    return
            _deny("ish papkasidan tashqaridagi papkalarni ko'rish taqiqlangan")
        if event in path_mutating:
            for a in args[:2]:
                if a is None or isinstance(a, int):
                    continue
                if isinstance(a, (str, bytes)) or hasattr(a, '__fspath__'):
                    path = _norm(a)
                    if path is not None and not _inside(path, sandbox_dir):
                        _deny("ish papkasidan tashqaridagi fayllar bilan ishlash taqiqlangan")

    sys.addaudithook(hook)


_SANDBOX_DIR = __SANDBOX_DIR__
_FN_NAME = __FN_NAME__
_FN_ARGS = __FN_ARGS__

with open(_SANDBOX_DIR + os.sep + 'solution.py', 'r', encoding='utf-8') as _f:
    _user_code = _f.read()
_compiled = compile(_user_code, 'solution.py', 'exec')

if _FN_NAME:
    _ns = {'__name__': '__solution__', '__builtins__': __builtins__}
    _buf = io.StringIO()
    _install_guard(_SANDBOX_DIR, [sys.base_prefix, sys.prefix])
    del _install_guard
    with contextlib.redirect_stdout(_buf):
        exec(_compiled, _ns)
    _fn = _ns.get(_FN_NAME)
    if not callable(_fn):
        sys.stderr.write("Funksiya topilmadi: " + _FN_NAME + "\n")
        sys.exit(3)
    try:
        _params = [p for p in inspect.signature(_fn).parameters.values()
                   if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
        _has_var = any(p.kind == p.VAR_POSITIONAL for p in inspect.signature(_fn).parameters.values())
    except (TypeError, ValueError):
        _params, _has_var = [], True
    if _has_var:
        _call = list(_FN_ARGS)
    elif len(_params) == 1 and len(_FN_ARGS) > 1:
        _call = [list(_FN_ARGS)]
    else:
        _call = list(_FN_ARGS)[:len(_params)]
    with contextlib.redirect_stdout(_buf):
        _ret = _fn(*_call)
    sys.stdout.write(str(_ret))
else:
    _install_guard(_SANDBOX_DIR, [sys.base_prefix, sys.prefix])
    del _install_guard
    exec(_compiled, {'__name__': '__main__', '__builtins__': __builtins__})
'''

MAX_CODE_CHARS = 30000


def python_interpreter() -> str:
    """
    Talaba kodi uchun interpretator. Windows venv'dagi python.exe aslida "launcher" bo'lib,
    haqiqiy interpretatorni bola jarayon sifatida ochadi - bu Job Object'dagi jarayonlar
    limitini (1 ta) buzadi. Shu sabab asosiy (base) interpretator ishlatiladi.
    """
    custom = _cfg('SANDBOX_PYTHON_PATH', '')
    if custom and os.path.exists(custom):
        return custom
    base = getattr(sys, '_base_executable', '') or sys.executable
    return base if os.path.exists(base) else sys.executable


def run_python_code(code: str, stdin_data: str = "", timeout_seconds: Optional[int] = None,
                    function_name: str = "", function_args: Optional[list] = None) -> ExecutionResult:
    """
    Python kodini himoyalangan jarayonda bajaradi.
    function_name berilsa: kod import qilinadi, funksiya function_args bilan chaqiriladi va
    qaytarilgan qiymat str() ko'rinishida stdout ga chiqariladi (funksiya ichidagi print'lar yashiriladi).
    """
    if len(code or '') > MAX_CODE_CHARS:
        return ExecutionResult(status="runtime_error", is_passed=False,
                               error_message=f"Kod hajmi juda katta (maksimal {MAX_CODE_CHARS} belgi).")
    timeout = timeout_seconds or _timeout_default()
    temp_dir = tempfile.mkdtemp(prefix="pysphere_sec_py_")
    try:
        with open(os.path.join(temp_dir, "solution.py"), "w", encoding="utf-8") as f:
            f.write(code)
        guard = (PYTHON_GUARD_TEMPLATE
                 .replace('__SANDBOX_DIR__', repr(os.path.realpath(temp_dir)))
                 .replace('__FN_NAME__', repr(function_name or ''))
                 .replace('__FN_ARGS__', repr(list(function_args or []))))
        guard_path = os.path.join(temp_dir, "guard_runner.py")
        with open(guard_path, "w", encoding="utf-8") as f:
            f.write(guard)
        outcome = run_sandboxed_process(
            [python_interpreter(), "-I", "-B", guard_path],
            stdin_data=stdin_data, cwd=temp_dir, timeout=timeout,
            memory_mb=_max_memory_mb(), max_processes=1,
        )
        result = _outcome_to_result(outcome, timeout)
        if outcome.ok_started and outcome.returncode == 3 and function_name:
            result.status = "wrong_answer"
            result.error_message = f"Kodingizda '{function_name}' nomli funksiya topilmadi."
        if result.stderr:
            result.stderr = _clean_python_traceback(result.stderr)
        return result
    except Exception as e:
        return ExecutionResult(status="runtime_unavailable", is_passed=False,
                               error_message=f"Himoyalangan ijro muhitini ishga tushirib bo'lmadi: {e}")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _clean_python_traceback(stderr: str) -> str:
    """Talabaga ichki guard fayl qatorlarini ko'rsatmaydi - faqat solution.py qatorlari qoladi."""
    lines = stderr.splitlines()
    cleaned = []
    skip_next = False
    for line in lines:
        if skip_next:
            skip_next = False
            continue
        if 'guard_runner.py' in line or 'contextlib.py' in line:
            skip_next = True
            continue
        if line.strip().startswith('PermissionError: Xavfsizlik qoidasi'):
            line = line.replace('PermissionError: ', '')
        cleaned.append(line)
    return "\n".join(cleaned).strip()


def run_python_function_equivalence_test(student_code: str, reference_code: str, fn_name: str,
                                         stdin_data: str = "", expected_output: str = "") -> ExecutionResult:
    """
    Orqaga moslik uchun: talaba funksiyasi va etalon funksiyasi ALOHIDA jarayonlarda
    bir xil argumentlar bilan chaqiriladi va natijalar solishtiriladi.
    (Avvalgi versiyada ikkalasi bitta jarayonda ishlagani uchun talaba etalonni
    "buzib" qo'yishi mumkin edi.)
    """
    args = parse_stdin_to_args(stdin_data)
    stu = run_python_code(student_code, stdin_data="", function_name=fn_name, function_args=args)
    if stu.status != 'accepted':
        return stu
    target = (expected_output or '').strip()
    if (reference_code or '').strip():
        ref = run_python_code(reference_code, stdin_data="", function_name=fn_name, function_args=args)
        if ref.status == 'accepted':
            target = ref.stdout.strip()
    if target and normalize_text(stu.stdout) != normalize_text(target):
        return ExecutionResult(status="wrong_answer", is_passed=False, stdout=stu.stdout,
                               error_message=f"Funksiya qaytargan qiymat ({stu.stdout}) kutilgan natijaga ({target}) mos kelmadi.",
                               execution_time_ms=stu.execution_time_ms)
    return stu


def parse_stdin_to_args(stdin_str: str) -> List[Any]:
    """Stdin satrlarini funksiya argumentlariga aylantiradi (faqat literal qiymatlar)."""
    import ast
    raw = (stdin_str or "").strip()
    if not raw:
        return []
    lines = [l.strip() for l in raw.replace('\r\n', '\n').split('\n') if l.strip()]

    def _lit(s):
        try:
            return ast.literal_eval(s)
        except Exception:
            return s

    if len(lines) == 1:
        try:
            val = ast.literal_eval(lines[0])
            return list(val) if isinstance(val, tuple) else [val]
        except Exception:
            return [_lit(p) for p in lines[0].split()]
    return [_lit(l) for l in lines]


# Orqaga moslik uchun eski nom
_parse_stdin_to_args = parse_stdin_to_args


# -------------------------------------------------------------
# 2. C++ RUNNER (faqat SANDBOX_ALLOW_NATIVE=True bo'lganda)
# -------------------------------------------------------------
# Himoya: (1) #include faqat <standart_sarlavha>, #line/#embed/_Pragma taqiqlangan;
# (2) kod g++ -E bilan preprotsessordan o'tkaziladi va FAQAT talaba yozgan qismdagi
#     identifikatorlar tekshiriladi - makros/##/satr ulash orqali aylanib o'tib bo'lmaydi;
# (3) Job Object: xotira, vaqt, bitta jarayon.
def _search_install_dirs(patterns: Sequence[str]) -> Optional[str]:
    import glob
    for pattern in patterns:
        hits = sorted(glob.glob(os.path.expandvars(pattern)), reverse=True)
        if hits:
            return hits[0]
    return None


def find_cpp_compiler() -> Optional[str]:
    custom_path = _cfg('CPP_COMPILER_PATH', '')
    if custom_path and os.path.exists(custom_path):
        return custom_path
    for candidate in ['g++', 'clang++']:
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
    if os.name == 'nt':
        # winget / MSYS2 o'rnatmalari - server eski PATH bilan ishga tushgan bo'lsa ham topiladi
        return _search_install_dirs([
            r'%LOCALAPPDATA%\Microsoft\WinGet\Packages\BrechtSanders.WinLibs*\mingw64\bin\g++.exe',
            r'%ProgramFiles%\WinLibs\mingw64\bin\g++.exe',
            r'C:\msys64\ucrt64\bin\g++.exe',
            r'C:\msys64\mingw64\bin\g++.exe',
            r'C:\mingw64\bin\g++.exe',
        ])
    return None


_CPP_INCLUDE_RE = re.compile(r'^\s*#\s*include\s*(.*)$', re.M)
_CPP_SAFE_HEADER_RE = re.compile(r'^<[A-Za-z0-9_+]+(?:/[A-Za-z0-9_+.]+)*(?:\.h|\.hpp)?>$')
_CPP_BANNED_HEADERS = frozenset((
    'fstream', 'filesystem', 'windows.h', 'winsock.h', 'winsock2.h', 'ws2tcpip.h', 'wininet.h', 'urlmon.h',
    'unistd.h', 'io.h', 'direct.h', 'process.h', 'dlfcn.h', 'fcntl.h', 'shellapi.h', 'winbase.h',
    'processthreadsapi.h', 'fileapi.h', 'libloaderapi.h', 'memoryapi.h', 'thread', 'future',
))
_CPP_BANNED_DIRECTIVE_RE = re.compile(r'^\s*#\s*(line|embed|import|include_next|\d)', re.M)
CPP_FORBIDDEN_IDENTIFIERS = frozenset((
    # fayllar
    'fopen', 'fopen_s', '_wfopen', '_wfopen_s', 'freopen', 'freopen_s', '_wfreopen', '_fsopen', '_wfsopen',
    'fdopen', '_fdopen', 'open', '_open', '_wopen', '_sopen', '_sopen_s', 'creat', '_creat', 'tmpfile',
    'tmpfile_s', 'tmpnam', 'rename', '_wrename', 'unlink', '_unlink', '_wunlink', 'rmdir', '_rmdir', 'mkdir',
    '_mkdir', 'chdir', '_chdir', '_wremove', 'truncate', 'ftruncate', '_chsize',
    'ofstream', 'ifstream', 'fstream', 'basic_ofstream', 'basic_ifstream', 'basic_fstream', 'filebuf',
    'basic_filebuf', 'wofstream', 'wifstream', 'wfstream', 'filesystem',
    # jarayon / tizim
    'system', '_wsystem', 'popen', '_popen', '_wpopen', 'fork', 'vfork', 'execl', 'execle', 'execlp', 'execv',
    'execve', 'execvp', '_execl', '_execv', '_execvp', '_spawnl', '_spawnv', '_spawnvp', 'spawnl', 'spawnv',
    'CreateProcessA', 'CreateProcessW', 'CreateProcess', 'ShellExecuteA', 'ShellExecuteW', 'ShellExecute',
    'ShellExecuteExW', 'WinExec', 'CreateThread', '_beginthreadex', 'TerminateProcess', 'OpenProcess', 'kill',
    # fayl/xotira WinAPI
    'CreateFileA', 'CreateFileW', 'CreateFile', 'DeleteFileA', 'DeleteFileW', 'MoveFileA', 'MoveFileW',
    'MoveFileExW', 'CopyFileA', 'CopyFileW', 'WriteFile', 'ReadFile', 'FindFirstFileA', 'FindFirstFileW',
    'LoadLibraryA', 'LoadLibraryW', 'LoadLibrary', 'LoadLibraryExW', 'GetProcAddress', 'GetModuleHandleA',
    'GetModuleHandleW', 'VirtualAlloc', 'VirtualAllocEx', 'VirtualProtect', 'VirtualProtectEx',
    'WriteProcessMemory', 'NtCreateFile', 'dlopen', 'dlsym', 'mmap', 'mprotect', 'syscall', 'ptrace',
    # tarmoq
    'socket', 'connect', 'WSAStartup', 'getaddrinfo', 'gethostbyname', 'URLDownloadToFileA',
    'URLDownloadToFileW', 'InternetOpenA', 'InternetOpenW',
    # inline assembler
    'asm', '__asm', '__asm__', '_asm',
    '_Pragma', '__has_include', '__has_include_next', '__has_embed',
))


def _cpp_source_precheck(code: str) -> Optional[str]:
    if '??=' in code or '%:' in code:
        return "Trigraf / digraf direktivalari taqiqlangan."
    if _CPP_BANNED_DIRECTIVE_RE.search(code):
        return "#line, #embed, #include_next kabi direktivalar taqiqlangan."
    for m in _CPP_INCLUDE_RE.finditer(code):
        target = m.group(1).split('//')[0].strip()
        if not _CPP_SAFE_HEADER_RE.match(target) or '..' in target:
            return f"Faqat standart kutubxonalarni <...> ko'rinishida ulash mumkin (ruxsat etilmagan: {target[:60]})."
        name = target[1:-1].lower()
        if name in _CPP_BANNED_HEADERS or name.split('/')[-1] in _CPP_BANNED_HEADERS:
            return f"<{name}> kutubxonasi taqiqlangan (fayl tizimi, tarmoq yoki tizim chaqiruvlari)."
    if re.search(r'\b(?:_Pragma|__has_include|__has_embed)\b', code):
        return "_Pragma va __has_include taqiqlangan."
    return None


def _strip_cpp_literals(text: str) -> str:
    text = re.sub(r'R"([^ ()\\\t\n]{0,16})\((?:.|\n)*?\)\1"', '""', text)
    text = re.sub(r'"(?:\\.|[^"\\\n])*"', '""', text)
    return re.sub(r"'(?:\\.|[^'\\\n])*'", "''", text)


def _cpp_user_part(preprocessed: str, src_name: str) -> str:
    """g++ -E chiqishidan faqat talaba faylidan kelgan qatorlarni ajratadi."""
    keep, in_user = [], False
    marker = re.compile(r'^#\s+\d+\s+"((?:\\.|[^"\\])*)"')
    for line in preprocessed.splitlines():
        m = marker.match(line)
        if m:
            fname = m.group(1).replace('\\\\', '\\')
            in_user = os.path.basename(fname) == src_name
            continue
        if in_user:
            keep.append(line)
    return '\n'.join(keep)


def _cpp_call_arg_count(text: str, open_idx: int) -> int:
    depth, args, has_content = 0, 1, False
    for ch in text[open_idx:]:
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth -= 1
            if depth == 0:
                break
        elif ch == ',' and depth == 1:
            args += 1
        elif not ch.isspace() and depth >= 1:
            has_content = True
    return args if has_content else 0


def check_cpp_preprocessed(user_part: str) -> Optional[str]:
    text = _strip_cpp_literals(user_part)
    for m in re.finditer(r'[A-Za-z_]\w*', text):
        ident = m.group(0)
        if ident in CPP_FORBIDDEN_IDENTIFIERS:
            return f"Xavfsizlik qoidasi buzildi: «{ident}» (fayl tizimi, tarmoq, tizim buyrug'i yoki assembler) taqiqlangan."
        if ident == 'remove':
            # std::remove(begin, end, x) algoritmi ruxsat; C'ning remove("fayl") taqiqlangan
            rest = text[m.end():]
            paren = re.match(r'\s*(<[^;(){}]*>)?\s*\(', rest)
            if not paren or _cpp_call_arg_count(rest, rest.index('(')) < 2:
                return "Xavfsizlik qoidasi buzildi: fayl o'chirish (remove) taqiqlangan."
    return None


def check_cpp_security(code: str) -> Optional[str]:
    """Tez dastlabki tekshiruv (preprotsessorsiz). To'liq tekshiruv run_cpp_code ichida."""
    err = _cpp_source_precheck(code)
    if err:
        return f"Xavfsizlik qoidasi buzildi: {err}"
    return check_cpp_preprocessed(code)


def _native_disabled_result(lang_label: str) -> ExecutionResult:
    return ExecutionResult(
        status="runtime_unavailable", is_passed=False,
        error_message=(f"{lang_label} kodini bajarish server administratori tomonidan o'chirilgan "
                       f"(SANDBOX_ALLOW_NATIVE). Urinishlaringiz soniga ta'sir qilmaydi."))


def _clean_paths(text: str, temp_dir: str) -> str:
    return (text or '').replace(temp_dir + os.sep, '').replace(temp_dir, '')


def _compile_then_run(compile_cmd, run_cmd, *, temp_dir, stdin_data, timeout, compile_timeout=25,
                      compile_memory_mb=1024, compile_processes=64, run_memory_mb=None, run_processes=1,
                      env=None, lang_label="", stderr_filter=None) -> ExecutionResult:
    c = run_sandboxed_process(compile_cmd, cwd=temp_dir, timeout=compile_timeout,
                              memory_mb=compile_memory_mb, max_processes=compile_processes, env=env)
    if not c.ok_started:
        return ExecutionResult(status="runtime_unavailable", is_passed=False, error_message=c.error)
    if c.timed_out:
        return ExecutionResult(status="time_limit_exceeded", is_passed=False,
                               error_message=f"{lang_label} kompilyatsiyasi vaqt chegarasidan oshdi ({compile_timeout} soniya)")
    if c.returncode != 0:
        msg = _clean_paths((c.stderr or c.stdout).strip(), temp_dir)
        return ExecutionResult(status="compilation_error", is_passed=False, compiler_output=msg[:8000],
                               error_message="Kompilyatsiya jarayonida xatolik yuz berdi")
    r = run_sandboxed_process(run_cmd, stdin_data=stdin_data, cwd=temp_dir, timeout=timeout,
                              memory_mb=run_memory_mb or _max_memory_mb(), max_processes=run_processes, env=env)
    if stderr_filter:
        r.stderr = stderr_filter(r.stderr)
    r.stderr = _clean_paths(r.stderr, temp_dir)
    return _outcome_to_result(r, timeout, compiler_output="Kompilyatsiya muvaffaqiyatli yakunlandi.")


def _cpp_env(compiler: str) -> Dict[str, str]:
    bin_dir = os.path.dirname(compiler)
    env = get_clean_env()
    env['PATH'] = bin_dir + os.pathsep + env.get('PATH', '')
    return env


def run_cpp_code(code: str, stdin_data: str = "", timeout_seconds: Optional[int] = None) -> ExecutionResult:
    if not native_runtimes_allowed():
        return _native_disabled_result("C++")
    compiler = find_cpp_compiler()
    if not compiler:
        return ExecutionResult(status="runtime_unavailable", is_passed=False,
                               error_message="C++ ijro muhiti (g++ yoki clang++) serverda o'rnatilmagan. "
                                             "Urinishlaringiz soniga ta'sir qilmaydi.")
    pre_err = _cpp_source_precheck(code)
    if pre_err:
        return ExecutionResult(status="runtime_error", is_passed=False,
                               error_message=f"Xavfsizlik qoidasi buzildi: {pre_err}")
    timeout = timeout_seconds or _timeout_default()
    temp_dir = tempfile.mkdtemp(prefix="pysphere_sec_cpp_")
    env = _cpp_env(compiler)
    try:
        src_name = "solution.cpp"
        exe = os.path.join(temp_dir, "solution.exe" if os.name == 'nt' else "solution")
        with open(os.path.join(temp_dir, src_name), "w", encoding="utf-8") as f:
            f.write(code)
        # 1-bosqich: preprotsessor - talaba kodidagi haqiqiy identifikatorlarni tekshirish
        # Natija faylga yoziladi: stdout chiqish chegarasi (64KB) bilan kesiladi va talaba kodi
        # (eng oxirida joylashgan) tekshiruvdan chetda qolib ketardi.
        pp_file = os.path.join(temp_dir, "solution.ii")
        pp = run_sandboxed_process([compiler, f"-std={cpp_standard()}", "-E", "-o", "solution.ii", src_name], cwd=temp_dir,
                                   timeout=20, memory_mb=1024, max_processes=16, env=env)
        if not pp.ok_started:
            return ExecutionResult(status="runtime_unavailable", is_passed=False, error_message=pp.error)
        if pp.timed_out:
            return ExecutionResult(status="time_limit_exceeded", is_passed=False,
                                   error_message="C++ preprotsessori vaqt chegarasidan oshdi.")
        if pp.returncode != 0:
            return ExecutionResult(status="compilation_error", is_passed=False,
                                   compiler_output=_clean_paths(pp.stderr.strip(), temp_dir)[:8000],
                                   error_message="Kompilyatsiya jarayonida xatolik yuz berdi")
        try:
            with open(pp_file, encoding="utf-8", errors="replace") as f:
                user_part = _cpp_user_part(f.read(), src_name)
            os.remove(pp_file)
        except OSError:
            return ExecutionResult(status="runtime_error", is_passed=False,
                                   error_message="C++ kodini xavfsizlik tekshiruvidan o'tkazib bo'lmadi.")
        if not user_part.strip():
            return ExecutionResult(status="runtime_error", is_passed=False,
                                   error_message="C++ kodini xavfsizlik tekshiruvidan o'tkazib bo'lmadi.")
        sec_err = check_cpp_preprocessed(user_part)
        if sec_err:
            return ExecutionResult(status="runtime_error", is_passed=False, error_message=sec_err)
        # 2-bosqich: kompilyatsiya (statik - DLL izlash muammosi va DLL almashtirish xavfi yo'q)
        compile_cmd = [compiler, "-O2", f"-std={cpp_standard()}", "-pipe", "-o", exe, src_name]
        if os.name == 'nt':
            compile_cmd.insert(1, "-static")
        return _compile_then_run(compile_cmd, [exe], temp_dir=temp_dir, stdin_data=stdin_data,
                                 timeout=timeout, env=env, lang_label="C++")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


# -------------------------------------------------------------
# 3. JAVA RUNNER (faqat SANDBOX_ALLOW_NATIVE=True bo'lganda)
# -------------------------------------------------------------
# Himoya: (1) JDK <= 23 da JVM Security Manager standart siyosat bilan yoqiladi - fayl yozish,
# tarmoq, jarayon yaratish JVM darajasida bloklanadi; (2) \uXXXX escape taqiqlangan (aks holda
# kalit so'zlarni yashirish mumkin), izoh/satrlardan tozalangan kodda xavfli API nomlari
# tekshiriladi; (3) javac -proc:none (annotation processor ishlamaydi); (4) Job Object.
def find_java_tools():
    javac, java = shutil.which('javac'), shutil.which('java')
    if javac and java:
        return javac, java
    home = os.environ.get('JAVA_HOME', '')
    candidates = [home] if home else []
    if os.name == 'nt':
        found = _search_install_dirs([
            r'%ProgramFiles%\Microsoft\jdk-*', r'%ProgramFiles%\Eclipse Adoptium\jdk-*',
            r'%ProgramFiles%\Java\jdk-*', r'%ProgramFiles%\Zulu\zulu-*',
        ])
        if found:
            candidates.append(found)
    for base in candidates:
        ext = '.exe' if os.name == 'nt' else ''
        jc, j = os.path.join(base, 'bin', 'javac' + ext), os.path.join(base, 'bin', 'java' + ext)
        if os.path.exists(jc) and os.path.exists(j):
            return jc, j
    return None, None


_JAVA_MAJOR_CACHE: Dict[str, int] = {}


def _java_major_version(java: str) -> int:
    if java in _JAVA_MAJOR_CACHE:
        return _JAVA_MAJOR_CACHE[java]
    major = 0
    try:
        out = subprocess.run([java, '-version'], capture_output=True, text=True, timeout=15,
                             env=get_clean_env()).stderr
        m = re.search(r'version "(\d+)(?:\.(\d+))?', out)
        if m:
            major = int(m.group(1))
            if major == 1 and m.group(2):
                major = int(m.group(2))
    except (OSError, subprocess.SubprocessError):
        major = 0
    _JAVA_MAJOR_CACHE[java] = major
    return major


JAVA_FORBIDDEN_TOKENS = (
    # java.lang ichidagi (import talab qilmaydigan) xavfli API'lar va java.io fayl sinflari.
    # java.nio / java.net / java.lang.reflect kabi paketlar paket tekshiruvida bloklanadi.
    'Runtime', 'ProcessBuilder', 'ProcessHandle', 'ClassLoader', 'forName', 'getClass',
    'getMethod', 'getMethods', 'getDeclaredMethod', 'getDeclaredMethods', 'getDeclaredField', 'getField',
    'getDeclaredConstructor', 'getConstructor', 'setAccessible', 'MethodHandles', 'SecurityManager',
    'setSecurityManager', 'File', 'FileOutputStream', 'FileInputStream', 'FileWriter', 'FileReader',
    'RandomAccessFile', 'FileDescriptor', 'Thread', 'ThreadGroup', 'loadLibrary', 'setProperty',
    'getenv', 'ModuleLayer', 'StackWalker',
)
_JAVA_ALLOWED_PACKAGES = (
    'java.util', 'java.math', 'java.text', 'java.time', 'java.util.function', 'java.util.stream',
    'java.util.regex', 'java.lang.Math', 'java.lang.StringBuilder', 'java.lang.String', 'java.lang.Integer',
    'java.lang.Long', 'java.lang.Double', 'java.lang.Character', 'java.io.BufferedReader',
    'java.io.InputStreamReader', 'java.io.IOException', 'java.io.PrintWriter', 'java.io.BufferedWriter',
    'java.io.OutputStreamWriter', 'java.io.PrintStream', 'java.io.StreamTokenizer', 'java.io.InputStream',
    'java.io.DataInputStream', 'java.io.UncheckedIOException',
)


def _strip_java_comments_and_strings(code: str) -> str:
    code = re.sub(r'/\*.*?\*/', ' ', code, flags=re.S)
    code = re.sub(r'//[^\n]*', ' ', code)
    code = re.sub(r'"""(?:.|\n)*?"""', '""', code)
    code = re.sub(r'"(?:\\.|[^"\\\n])*"', '""', code)
    return re.sub(r"'(?:\\.|[^'\\\n])*'", "''", code)


def check_java_security(code: str) -> Optional[str]:
    if re.search(r'\\u+[0-9a-fA-F]{4}', code):
        return "Xavfsizlik qoidasi buzildi: \\uXXXX ko'rinishidagi unicode escape'lar taqiqlangan."
    clean = _strip_java_comments_and_strings(code)
    compact = re.sub(r'\s*\.\s*', '.', clean)
    for m in re.finditer(r'(?<![\w$.])(?:java|javax|jdk|sun|com\.sun)\.[\w.]*', compact):
        name = m.group(0).rstrip('.*')
        if name in ('java.io', 'java.lang'):   # import java.io.*; - xavfli sinflar nomi bo'yicha bloklanadi
            continue
        if not any(name == p or name.startswith(p + '.') for p in _JAVA_ALLOWED_PACKAGES):
            return f"Xavfsizlik qoidasi buzildi: «{name}» paketi taqiqlangan."
    tokens = set(re.findall(r'[A-Za-z_$][\w$]*', clean))
    for bad in JAVA_FORBIDDEN_TOKENS:
        if bad in tokens:
            return f"Xavfsizlik qoidasi buzildi: «{bad}» (fayl, tarmoq, jarayon, oqim yoki reflection) taqiqlangan."
    if re.search(r'\bpublic\s+class\s+(?!Solution\b)\w+', clean):
        return "Asosiy sinf nomi «Solution» bo'lishi kerak: public class Solution { ... }"
    return None


def _java_stderr_filter(text: str) -> str:
    lines = [l for l in (text or '').splitlines()
             if not l.startswith('WARNING: A command line option has enabled the Security Manager')
             and not l.startswith('WARNING: The Security Manager is deprecated')
             and not l.startswith('Picked up JAVA_TOOL_OPTIONS')]
    return '\n'.join(lines)


def run_java_code(code: str, stdin_data: str = "", timeout_seconds: Optional[int] = None) -> ExecutionResult:
    if not native_runtimes_allowed():
        return _native_disabled_result("Java")
    javac, java = find_java_tools()
    if not javac or not java:
        return ExecutionResult(status="runtime_unavailable", is_passed=False,
                               error_message="Java ijro muhiti (JDK / javac) serverda o'rnatilmagan. "
                                             "Urinishlaringiz soniga ta'sir qilmaydi.")
    sec_err = check_java_security(code)
    if sec_err:
        return ExecutionResult(status="runtime_error", is_passed=False, error_message=sec_err)
    timeout = timeout_seconds or _timeout_default()
    temp_dir = tempfile.mkdtemp(prefix="pysphere_sec_java_")
    try:
        with open(os.path.join(temp_dir, "Solution.java"), "w", encoding="utf-8") as f:
            f.write(code)
        run_cmd = [java, "-Xmx256m", "-Xss64m", "-XX:+UseSerialGC", "-XX:TieredStopAtLevel=1",
                   "-XX:-UsePerfData", "-Dfile.encoding=UTF-8", "-Dstdout.encoding=UTF-8"]
        if 0 < _java_major_version(java) < 24:
            run_cmd += ["-Djava.security.manager=default"]
        run_cmd += ["-cp", ".", "Solution"]
        return _compile_then_run(
            [javac, "-J-Xmx512m", "-proc:none", "-encoding", "UTF-8", "-nowarn", "Solution.java"], run_cmd,
            temp_dir=temp_dir, stdin_data=stdin_data, timeout=timeout + 2,
            compile_processes=8, run_memory_mb=768, run_processes=1,
            lang_label="Java", stderr_filter=_java_stderr_filter)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


# -------------------------------------------------------------
# 3.1. GO RUNNER (importlar oq ro'yxati + CGO o'chirilgan)
# -------------------------------------------------------------
GO_ALLOWED_IMPORTS = frozenset((
    'fmt', 'strings', 'strconv', 'math', 'math/big', 'math/bits', 'math/rand', 'math/rand/v2',
    'math/cmplx', 'sort', 'slices', 'maps', 'cmp', 'bufio', 'os', 'io', 'unicode',
    'unicode/utf8', 'bytes', 'errors', 'container/heap', 'container/list', 'container/ring',
    'time', 'regexp', 'text/tabwriter', 'iter',
))
# `os` paketidan faqat standart oqimlar va chiqish ruxsat etiladi
GO_ALLOWED_OS_MEMBERS = frozenset(('Stdin', 'Stdout', 'Stderr', 'Exit', 'Args', 'EOF'))


def find_go_compiler() -> Optional[str]:
    custom_path = _cfg('GO_COMPILER_PATH', '')
    if custom_path and os.path.exists(custom_path):
        return custom_path
    return shutil.which('go')


def _strip_go_comments_and_strings(code: str) -> str:
    code = re.sub(r'/\*.*?\*/', ' ', code, flags=re.S)
    code = re.sub(r'//[^\n]*', ' ', code)
    code = re.sub(r'`[^`]*`', '""', code, flags=re.S)
    code = re.sub(r'"(?:\\.|[^"\\\n])*"', '""', code)
    return code


def check_go_security(code: str) -> Optional[str]:
    if re.search(r'go:(linkname|cgo_|embed)', code):
        return "Xavfsizlik qoidasi buzildi: maxsus kompilyator direktivalari taqiqlangan."
    imports = []
    for block in re.findall(r'\bimport\s*\((.*?)\)', code, flags=re.S):
        imports += re.findall(r'(?:(\w+|\.|_)\s+)?"([^"]+)"', block)
    imports += re.findall(r'\bimport\s+(?:(\w+|\.|_)\s+)?"([^"]+)"', code)
    for alias, path in imports:
        if path not in GO_ALLOWED_IMPORTS:
            return (f"Xavfsizlik qoidasi buzildi: \"{path}\" paketini ishlatish taqiqlangan. "
                    f"Ruxsat etilgan paketlar: fmt, strings, strconv, math, sort, bufio, os (faqat Stdin/Stdout) va h.k.")
        if path == 'os' and alias:
            return "Xavfsizlik qoidasi buzildi: \"os\" paketini taxallus (alias) bilan import qilish taqiqlangan."
    stripped = _strip_go_comments_and_strings(code)
    for member in re.findall(r'\bos\s*\.\s*(\w+)', stripped):
        if member not in GO_ALLOWED_OS_MEMBERS:
            return f"Xavfsizlik qoidasi buzildi: os.{member} taqiqlangan (faqat os.Stdin/os.Stdout/os.Exit ruxsat etilgan)."
    if re.search(r'\.env\b|db\.sqlite3', code):
        return "Xavfsizlik qoidasi buzildi: maxfiy fayllarga murojaat taqiqlangan."
    return None


def _go_cache_dir() -> str:
    path = os.path.join(tempfile.gettempdir(), 'pysphere_go_cache')
    os.makedirs(path, exist_ok=True)
    return path


def run_go_code(code: str, stdin_data: str = "", timeout_seconds: Optional[int] = None) -> ExecutionResult:
    compiler = find_go_compiler()
    if not compiler:
        return ExecutionResult(status="runtime_unavailable", is_passed=False,
                               error_message="Go ijro muhiti serverda o'rnatilmagan. Urinishlaringiz soniga ta'sir qilmaydi.")
    if len(code or '') > MAX_CODE_CHARS:
        return ExecutionResult(status="runtime_error", is_passed=False,
                               error_message=f"Kod hajmi juda katta (maksimal {MAX_CODE_CHARS} belgi).")
    sec_err = check_go_security(code)
    if sec_err:
        return ExecutionResult(status="runtime_error", is_passed=False, error_message=sec_err)
    timeout = timeout_seconds or _timeout_default()
    temp_dir = tempfile.mkdtemp(prefix="pysphere_sec_go_")
    cache = _go_cache_dir()
    env = get_clean_env({
        'GOCACHE': os.path.join(cache, 'build'), 'GOPATH': os.path.join(cache, 'gopath'),
        'GOMODCACHE': os.path.join(cache, 'mod'), 'GOTMPDIR': temp_dir, 'GOENV': 'off',
        'GOTOOLCHAIN': 'local', 'GOPROXY': 'off', 'GOFLAGS': '-mod=mod', 'GOTELEMETRY': 'off',
        'CGO_ENABLED': '0', 'GO111MODULE': 'off', 'GOWORK': 'off',
    })
    try:
        src = os.path.join(temp_dir, "main.go")
        exe = os.path.join(temp_dir, "solution.exe" if os.name == 'nt' else "solution")
        with open(src, "w", encoding="utf-8") as f:
            f.write(code)
        res = _compile_then_run([compiler, "build", "-p", "2", "-trimpath", "-o", exe, src], [exe],
                                temp_dir=temp_dir, stdin_data=stdin_data, timeout=timeout,
                                compile_timeout=40, env=env, lang_label="Go", run_memory_mb=256)
        return res
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


# -------------------------------------------------------------
# 3.5. JAVASCRIPT (NODE.JS) RUNNER (--permission + guard)
# -------------------------------------------------------------
def find_node_runtime() -> Optional[str]:
    custom_path = _cfg('NODE_RUNTIME_PATH', '')
    if custom_path and os.path.exists(custom_path):
        return custom_path
    return shutil.which('node')


def check_js_security(code: str) -> Optional[str]:
    dangerous_patterns = [
        (r'''require\s*\(\s*['"](?:node:)?(child_process|net|http|https|http2|dgram|dns|tls|cluster|worker_threads|vm|inspector)['"]\s*\)''', "Tarmoq yoki tizim modulini chaqirish"),
        (r'''from\s+['"](?:node:)?(child_process|net|http|https|http2|dgram|dns|tls|cluster|worker_threads|vm|fs)['"]''', "Tashqi tizim modulini import qilish"),
        (r'\.env\b', "Maxfiy konfiguratsiya (.env) fayliga murojaat"),
        (r'db\.sqlite3\b', "Asosiy ma'lumotlar bazasi fayliga murojaat"),
    ]
    for pattern, reason in dangerous_patterns:
        if re.search(pattern, code, re.IGNORECASE):
            return f"Xavfsizlik qoidasi buzildi: {reason} taqiqlangan."
    return None


NODE_GUARD_TEMPLATE = r"""
'use strict';
const Module = require('module');
const origLoad = Module._load;
const fsReal = require('fs');
const path = require('path');

let _stdinText = '';
try { _stdinText = fsReal.readFileSync(0, 'utf8'); } catch (e) { _stdinText = ''; }
const _stdinLines = _stdinText.replace(/\r\n/g, '\n').split('\n');
let _stdinIdx = 0;
const STDIN = _stdinText.trim();
const readLine = () => (_stdinIdx < _stdinLines.length ? _stdinLines[_stdinIdx++] : '');

const BLOCKED_MODULES = new Set([
  'child_process', 'net', 'http', 'https', 'http2', 'dgram', 'dns', 'tls', 'cluster',
  'worker_threads', 'vm', 'inspector', 'os', 'v8', 'perf_hooks', 'module', 'repl', 'process',
  'trace_events', 'wasi', 'sqlite', 'diagnostics_channel'
]);
const safeFs = Object.freeze({
  readFileSync(target, enc) {
    if (target === 0 || target === '/dev/stdin') {
      return enc ? _stdinText : Buffer.from(_stdinText, 'utf8');
    }
    throw new Error("Xavfsizlik qoidasi: tashqi fayllarni o'qish taqiqlangan.");
  }
});
const userCode = fsReal.readFileSync(path.join(__dirname, 'solution.js'), 'utf8');

// require() va dinamik import() ikkalasini ham ushlaydigan rasmiy hook (Node 22.15+/23.5+)
if (typeof Module.registerHooks === 'function') {
  Module.registerHooks({
    resolve(specifier, context, nextResolve) {
      const clean = String(specifier).replace(/^node:/, '');
      if (BLOCKED_MODULES.has(clean) || clean === 'fs' || clean === 'fs/promises') {
        if (clean === 'fs' || clean === 'fs/promises') {
          return nextResolve(specifier, context);
        }
        throw new Error(`Xavfsizlik qoidasi: '${clean}' modulini chaqirish taqiqlangan.`);
      }
      return nextResolve(specifier, context);
    }
  });
}
Module._load = function(request, parent, isMain) {
  const cleanReq = String(request).replace(/^node:/, '');
  if (BLOCKED_MODULES.has(cleanReq)) {
    throw new Error(`Xavfsizlik qoidasi: '${cleanReq}' modulini chaqirish taqiqlangan.`);
  }
  if (cleanReq === 'fs' || cleanReq === 'fs/promises') return safeFs;
  return origLoad.apply(this, arguments);
};
for (const g of ['fetch', 'WebSocket', 'EventSource', 'XMLHttpRequest']) {
  try { delete globalThis[g]; } catch (e) {}
}
try { Object.defineProperty(process, 'env', { value: Object.freeze({}), writable: false }); } catch (e) {}
const _deny = (name) => () => { throw new Error(`Xavfsizlik qoidasi: process.${name} taqiqlangan.`); };
for (const name of ['kill', 'dlopen', 'binding', '_linkedBinding', 'chdir', 'abort', 'setuid', 'setgid',
                    'initgroups', 'setgroups', 'umask', 'reallyExit', '_kill', 'loadEnvFile', 'getBuiltinModule']) {
  try { Object.defineProperty(process, name, { value: _deny(name), writable: false, configurable: false }); } catch (e) {}
}
try { Object.defineProperty(process, 'mainModule', { value: undefined, writable: false, configurable: false }); } catch (e) {}

const fn = new Function('require', 'console', 'STDIN', 'readLine', 'process', userCode);
const safeProcess = Object.freeze({
  stdout: process.stdout, stderr: process.stderr, exit: (c) => process.exit(c),
  argv: [], env: {}, platform: 'sandbox'
});
fn((mod) => Module._load(mod, module, false), console, STDIN, readLine, safeProcess);
"""


def run_javascript_code(code: str, stdin_data: str = "", timeout_seconds: Optional[int] = None) -> ExecutionResult:
    if len(code or '') > MAX_CODE_CHARS:
        return ExecutionResult(status="runtime_error", is_passed=False,
                               error_message=f"Kod hajmi juda katta (maksimal {MAX_CODE_CHARS} belgi).")
    sec_err = check_js_security(code)
    if sec_err:
        return ExecutionResult(status="runtime_error", is_passed=False, error_message=sec_err)
    node_bin = find_node_runtime()
    if not node_bin:
        return ExecutionResult(status="runtime_unavailable", is_passed=False,
                               error_message="JavaScript (Node.js) ijro muhiti serverda o'rnatilmagan. "
                                             "Urinishlaringiz soniga ta'sir qilmaydi.")
    timeout = timeout_seconds or _timeout_default()
    temp_dir = tempfile.mkdtemp(prefix="pysphere_js_")
    try:
        with open(os.path.join(temp_dir, "solution.js"), "w", encoding="utf-8") as f:
            f.write(code)
        guard_path = os.path.join(temp_dir, "guard.js")
        with open(guard_path, "w", encoding="utf-8") as f:
            f.write(NODE_GUARD_TEMPLATE)
        cmd = [node_bin, "--permission", f"--allow-fs-read={temp_dir}",
               "--max-old-space-size=128", "--disallow-code-generation-from-strings", guard_path]
        # --disallow-code-generation-from-strings guard'ning o'zidagi new Function'ni ham to'xtatadi,
        # shuning uchun uni ishlatmaymiz: talaba kodi new Function orqali faqat guard ichida yaratiladi.
        cmd.remove("--disallow-code-generation-from-strings")
        outcome = run_sandboxed_process(cmd, stdin_data=stdin_data, cwd=temp_dir, timeout=timeout + 1,
                                        memory_mb=512, max_processes=1)
        result = _outcome_to_result(outcome, timeout)
        if result.stderr:
            result.stderr = result.stderr.replace(temp_dir + os.sep, '').replace(temp_dir, '')
            if 'ERR_ACCESS_DENIED' in result.stderr:
                result.error_message = "Xavfsizlik cheklovi: ruxsat etilmagan fayl yoki tizim resursiga murojaat qilindi."
            elif 'SyntaxError' in result.stderr and result.status == 'runtime_error':
                result.status = 'compilation_error'
                result.compiler_output = result.stderr
                result.error_message = "JavaScript sintaksis xatosi."
        return result
    except Exception as e:
        return ExecutionResult(status="runtime_unavailable", is_passed=False,
                               error_message=f"JavaScript ijro tizimi xatosi: {e}")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


# -------------------------------------------------------------
# 4. SQL RUNNER (Izolyatsiyalangan namunaviy baza: school.db)
# -------------------------------------------------------------
SAMPLE_SQL_INIT = """
CREATE TABLE students (
    student_id INTEGER PRIMARY KEY,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    gender TEXT,
    city TEXT,
    birth_date TEXT,
    enrolled_date TEXT
);

CREATE TABLE teachers (
    teacher_id INTEGER PRIMARY KEY,
    full_name TEXT NOT NULL,
    subject TEXT,
    hired_date TEXT,
    salary INTEGER
);

CREATE TABLE courses (
    course_id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT,
    credits INTEGER,
    price INTEGER
);

CREATE TABLE enrollments (
    enrollment_id INTEGER PRIMARY KEY,
    student_id INTEGER,
    course_id INTEGER,
    teacher_id INTEGER,
    enrolled_at TEXT,
    grade INTEGER,
    status TEXT
);

-- Namunaviy ma'lumotlar
INSERT INTO students VALUES 
(1, 'Madina', 'Rahimova', 'F', 'Tashkent', '2004-05-12', '2022-09-01'),
(2, 'Rustam', 'Toshev', 'M', 'Tashkent', '2003-11-20', '2022-09-01'),
(3, 'Aziza', 'Saidova', 'F', 'Tashkent', '2004-02-15', '2022-09-01'),
(4, 'Jasur', 'Aliyev', 'M', 'Samarkand', '2003-08-10', '2022-09-01'),
(5, 'Aziza', 'Karimova', 'F', 'Tashkent', '2004-07-22', '2022-09-01'),
(6, 'Zulfiya', 'Karimova', 'F', 'Tashkent', '2003-12-05', '2022-09-01'),
(7, 'Bekzod', 'Ergashev', 'M', 'Bukhara', '2004-04-18', '2022-09-01'),
(8, 'Dilshod', 'Nurmatov', 'M', 'Fergana', '2003-09-30', '2022-09-01');

INSERT INTO teachers VALUES
(1, 'Anvar Qosimov', 'Python', '2020-03-01', 12000000),
(2, 'Nodira Xoliqova', 'SQL', '2019-09-15', 14000000),
(3, 'Sardor Rahmonov', 'Machine Learning', '2021-01-10', 16000000);

INSERT INTO courses VALUES
(101, 'Python Asoslari', 'Programming', 4, 1500000),
(102, 'SQL va Ma''lumotlar Bazasi', 'Data', 3, 1200000),
(103, 'Machine Learning', 'AI', 5, 2000000);

INSERT INTO enrollments VALUES
(1, 1, 101, 1, '2022-09-05', 92, 'completed'),
(2, 1, 102, 2, '2022-10-01', 88, 'completed'),
(3, 2, 101, 1, '2022-09-05', 75, 'completed'),
(4, 2, 102, 2, '2022-10-01', 95, 'completed'),
(5, 3, 102, 2, '2022-10-01', 90, 'completed'),
(6, 4, 101, 1, '2022-09-05', 65, 'in_progress'),
(7, 5, 102, 2, '2022-10-01', 82, 'completed'),
(8, 6, 102, 2, '2022-10-01', 91, 'completed');
"""

SQL_MAX_ROWS = 500


def run_sql_query(query: str, timeout_seconds: int = 4) -> ExecutionResult:
    """SQL so'rovini xotiradagi yangi namunaviy bazada bajaradi (vaqt va qatorlar chegarasi bilan)."""
    if len(query or '') > 20000:
        return ExecutionResult(status="runtime_error", is_passed=False, error_message="So'rov juda uzun.")
    start_time = time.perf_counter()
    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript(SAMPLE_SQL_INIT)
        uncommented = re.sub(r'--.*?$', '', query or '', flags=re.MULTILINE)
        uncommented = re.sub(r'/\*.*?\*/', '', uncommented, flags=re.DOTALL)
        clean_query = uncommented.strip().rstrip(";").strip()
        tokens = clean_query.split()
        first_token = tokens[0].lstrip('(').upper() if tokens else ""
        if first_token not in ('SELECT', 'WITH'):
            return ExecutionResult(status="runtime_error", is_passed=False,
                                   error_message="Faqat SELECT yoki WITH so'rovlariga ruxsat berilgan.")
        deadline = time.perf_counter() + max(1, timeout_seconds)
        conn.set_progress_handler(lambda: 1 if time.perf_counter() > deadline else 0, 10000)
        conn.execute("PRAGMA query_only = ON")
        cursor = conn.execute(clean_query)
        columns = [desc[0] for desc in cursor.description] if cursor.description else []
        rows = cursor.fetchmany(SQL_MAX_ROWS + 1)
        truncated = len(rows) > SQL_MAX_ROWS
        rows = rows[:SQL_MAX_ROWS]
        exec_time = int((time.perf_counter() - start_time) * 1000)
        text_rows = [[str(c) if c is not None else "NULL" for c in r] for r in rows]
        note = f"{len(text_rows)} qator natija qaytdi." + (f" (faqat birinchi {SQL_MAX_ROWS} tasi ko'rsatildi)" if truncated else "")
        return ExecutionResult(status="accepted", is_passed=True, table_columns=columns,
                               table_rows=text_rows, execution_time_ms=exec_time, stdout=note)
    except sqlite3.OperationalError as e:
        if 'interrupted' in str(e).lower():
            return ExecutionResult(status="time_limit_exceeded", is_passed=False,
                                   error_message=f"So'rov vaqt chegarasidan oshdi ({timeout_seconds} soniya). Cheksiz rekursiya bo'lishi mumkin.")
        return ExecutionResult(status="runtime_error", is_passed=False,
                               error_message=f"SQL Sintaksis yoki bajarilish xatosi: {e}")
    except (sqlite3.Error, ValueError) as e:
        return ExecutionResult(status="runtime_error", is_passed=False,
                               error_message=f"SQL Sintaksis yoki bajarilish xatosi: {e}")
    finally:
        conn.close()


def sql_rows_to_text(rows: List[List[Any]]) -> str:
    return "\n".join(" ".join(str(c) for c in row) for row in rows)


# -------------------------------------------------------------
# 5. SOLISHTIRISH (Comparison)
# -------------------------------------------------------------
def normalize_text(text: str) -> str:
    """Satr oxiridagi bo'shliqlar va bo'sh qatorlar e'tiborga olinmaydi."""
    lines = [line.rstrip() for line in (text or '').replace('\r\n', '\n').split('\n')]
    return '\n'.join(l.strip() for l in lines if l.strip()).strip()


def compare_sql_results(actual_cols: List[str], actual_rows: List[List[Any]],
                        expected_raw: str, check_order: bool = False) -> bool:
    exp_lines = [l.strip() for l in (expected_raw or '').replace('\r\n', '\n').split('\n') if l.strip()]
    if not exp_lines:
        return len(actual_rows) == 0
    act_normalized = [' '.join(' '.join(str(c).strip() for c in row).split()) for row in actual_rows]
    exp_normalized = [' '.join(l.replace('\t', ' ').split()) for l in exp_lines]
    if len(act_normalized) != len(exp_normalized):
        return False
    if check_order:
        return act_normalized == exp_normalized
    return sorted(act_normalized) == sorted(exp_normalized)


def validate_python_code_structure(
    code: str,
    required_function_name: str = "",
    forbidden_constructs: str = "",
    reference_solution: str = ""
) -> Optional[str]:
    """
    AST (Sintaktik daraxt) yordamida o'quvchi kodining strukturasi, majburiy funksiyasi,
    argumentlar soni, return mavjudligi va taqiqlangan konstruksiyalarni tekshiradi.
    O'quvchi shunchaki print(javob) qilib hiyla ishlatsa yoki noto'g'ri strukturada yozsa,
    sababi bilan qaytaradi.
    """
    import ast
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"Sintaksis xatosi ({e.lineno}-qator): {e.msg}"

    # 1. Taqiqlangan kalit so'zlar / funksiyalarni tekshirish
    if forbidden_constructs:
        forbidden_list = [item.strip() for item in forbidden_constructs.split(',') if item.strip()]
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id in forbidden_list:
                    return f"Taqiqlangan funksiyadan foydalanildi: '{node.func.id}()'. Masala shartiga binoan o'zingiz algoritm yozishingiz kerak."
                elif isinstance(node.func, ast.Attribute) and node.func.attr in forbidden_list:
                    return f"Taqiqlangan metoddan foydalanildi: '.{node.func.attr}()'."
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name in forbidden_list:
                        return f"Taqiqlangan modul chaqirildi: '{alias.name}'."
            elif isinstance(node, ast.ImportFrom) and node.module in forbidden_list:
                return f"Taqiqlangan modul chaqirildi: '{node.module}'."

    # 2. Majburiy funksiya nomini aniqlash (maydondan yoki etalon yechimdan)
    target_fn = (required_function_name or "").strip()
    ref_fn_node = None
    if reference_solution and reference_solution.strip():
        try:
            ref_tree = ast.parse(reference_solution)
            ref_funcs = [n for n in ref_tree.body if isinstance(n, ast.FunctionDef)]
            if ref_funcs:
                ref_fn_node = ref_funcs[0]
                if not target_fn:
                    target_fn = ref_fn_node.name
        except Exception:
            pass

    if target_fn:
        student_fn_node = None
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name == target_fn:
                student_fn_node = node
                break
        if not student_fn_node:
            # Balki ichkarida e'lon qilingandir
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name == target_fn:
                    student_fn_node = node
                    break

        if not student_fn_node:
            return (
                f"Kodingizda '{target_fn}' nomli funksiya topilmadi! "
                f"Shunchaki natijani chiqarish qabul qilinmaydi — `def {target_fn}(...):` funksiyasini yozishingiz shart."
            )

        # Argumentlar sonini etalon funksiya bilan solishtirish
        if ref_fn_node:
            ref_arg_count = len(ref_fn_node.args.args)
            stu_arg_count = len(student_fn_node.args.args)
            has_vararg = student_fn_node.args.vararg is not None
            if not has_vararg and stu_arg_count != ref_arg_count:
                return (
                    f"'{target_fn}' funksiyasi {ref_arg_count} ta argument qabul qilishi kerak, "
                    f"sizning funksiyangiz esa {stu_arg_count} ta argument qabul qilmoqda."
                )

        # Funksiya ichida 'return' yoki 'yield' borligini tekshirish (agar etalonda return bo'lsa)
        ref_has_return = True
        if ref_fn_node:
            ref_has_return = any(isinstance(n, (ast.Return, ast.Yield)) and getattr(n, 'value', None) is not None for n in ast.walk(ref_fn_node))

        if ref_has_return:
            stu_has_return = any(isinstance(n, (ast.Return, ast.Yield)) and getattr(n, 'value', None) is not None for n in ast.walk(student_fn_node))
            if not stu_has_return:
                return (
                    f"'{target_fn}' funksiyasi ichida qiymat qaytaruvchi `return` operatori topilmadi. "
                    f"Funksiya shunchaki `print()` emas, `return` orqali natija qaytarishi shart!"
                )

    return None



def execute_task_code(task, code: str, is_submit: bool = False, custom_stdin: str = "") -> Dict[str, Any]:
    """Orqaga moslik: baholash mantiqi apps.sandbox.grading modulida."""
    from .grading import execute_task_code as _execute
    return _execute(task, code, is_submit=is_submit, custom_stdin=custom_stdin)
