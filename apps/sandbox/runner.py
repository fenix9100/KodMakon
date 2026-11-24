"""
Izolyatsiyalangan kod ijro muhiti (Sandbox Runner).
Python, C++, Java va SQL kodlarini xavfsiz, cheklangan va ajratilgan muhitda bajaradi.

Xavfsizlik va Resurs Cheklovlari:
1. Loyiha .env, maxfiy kalitlar va asosiy bazadan to'liq izolyatsiya (get_clean_env).
2. Python Audit Hook (sys.addaudithook):
   - Fayllarga kirish faqat ajratilgan temp katalog va Python standart kutubxonasi bilan cheklangan.
   - .env, db.sqlite3 va tashqi fayllarga murojaat bloklanadi.
   - Barcha tashqi tarmoq va lokal port ulanishlari (socket.*) taqiqlanadi.
   - Qo'shimcha jarayonlar (subprocess, os.system) yaratish man etiladi.
3. Windows Job Object (ctypes):
   - Xotira chegarasi (JOB_OBJECT_LIMIT_PROCESS_MEMORY: 128 MB).
   - Jarayonlar soni chegarasi (JOB_OBJECT_LIMIT_ACTIVE_PROCESS: max 2).
   - Jarayon yopilganda barcha avlodlarni tozalash (JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE).
4. Chiqish hajmi (64 KB) va vaqt chegarasi (4 soniya).
5. Himoyalangan muhit ishga tushmasa, kod bajarilmaydi va tushunarli o'zbekcha xabar qaytariladi.
"""
import os
import sys
import time
import subprocess
import tempfile
import sqlite3
import shutil
import re
from pathlib import Path
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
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


# Sanitized minimal environment (No secrets, no DB passwords, no .env)
def get_clean_env() -> Dict[str, str]:
    allowed_keys = ['PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'COMSPEC', 'PATHEXT']
    return {k: os.environ[k] for k in allowed_keys if k in os.environ}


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
# 1. PYTHON RUNNER (AUDIT HOOK + JOB OBJECT)
# -------------------------------------------------------------
PYTHON_GUARD_TEMPLATE = """# -*- coding: utf-8 -*-
import sys
import os
from pathlib import Path

SANDBOX_DIR = Path({temp_dir!r}).resolve()
STDLIB_DIRS = [Path(sys.base_prefix).resolve(), Path(sys.prefix).resolve()]

def _security_hook(event, args):
    if event in ('open', 'open_code'):
        target = args[0]
        if isinstance(target, (str, bytes, Path)):
            try:
                p = Path(str(target, errors='replace') if isinstance(target, bytes) else str(target)).resolve()
                p_name = p.name.lower()
                # Maxfiy va loyiha bazalari fayllarini bloklash
                if '.env' in p_name or p_name.endswith('.sqlite3') or p_name.endswith('.db'):
                    raise PermissionError(f"Xavfsizlik qoidasi: Maxfiy faylga kirish taqiqlangan ({{p.name}})")
                is_in_sandbox = str(p).startswith(str(SANDBOX_DIR))
                is_in_stdlib = any(str(p).startswith(str(s)) for s in STDLIB_DIRS)
                if not (is_in_sandbox or is_in_stdlib):
                    raise PermissionError(f"Xavfsizlik qoidasi: Loyiha yoki tizim fayllariga kirish taqiqlangan ({{p.name}})")
            except Exception as e:
                if isinstance(e, PermissionError):
                    raise
                raise PermissionError(f"Xavfsizlik qoidasi: Shubhali fayl yo'li bloklandi: {{e}}")
    elif event.startswith('socket.'):
        raise PermissionError("Xavfsizlik qoidasi: Tashqi tarmoq yoki portlarga ulanish taqiqlangan.")
    elif event in ('subprocess.Popen', 'os.system', 'os.spawn', 'os.posix_spawn'):
        raise PermissionError("Xavfsizlik qoidasi: Qo'shimcha jarayonlarni ishga tushirish taqiqlangan.")

sys.addaudithook(_security_hook)

solution_file = SANDBOX_DIR / "solution.py"
with open(solution_file, "r", encoding="utf-8") as f:
    user_code = f.read()

exec(compile(user_code, "solution.py", "exec"), {{'__name__': '__main__', '__builtins__': __builtins__}})
"""

def run_python_code(code: str, stdin_data: str = "", timeout_seconds: Optional[int] = None) -> ExecutionResult:
    timeout = timeout_seconds or getattr(settings, 'EXECUTION_TIMEOUT_SECONDS', 4)
    max_memory = getattr(settings, 'MAX_MEMORY_MB', 128)
    max_output = getattr(settings, 'MAX_OUTPUT_BYTES', 65536)

    temp_dir = tempfile.mkdtemp(prefix="pysphere_sec_py_")
    script_path = os.path.join(temp_dir, "solution.py")
    guard_path = os.path.join(temp_dir, "guard_runner.py")

    job_sandbox = JobObjectSandbox(memory_mb=max_memory, max_processes=2)
    if os.name == 'nt' and not job_sandbox.is_active:
        shutil.rmtree(temp_dir, ignore_errors=True)
        return ExecutionResult(
            status="runtime_unavailable",
            is_passed=False,
            error_message="Xavfsiz ajratilgan ijro muhiti (OS Job Object) faollashtirilmadi. Kod xavfsizlik talablari sababli bajarilmadi."
        )

    try:
        # Write user solution
        with open(script_path, "w", encoding="utf-8") as f:
            f.write(code)

        # Write security guard
        with open(guard_path, "w", encoding="utf-8") as f:
            f.write(PYTHON_GUARD_TEMPLATE.format(temp_dir=temp_dir))

        start_time = time.perf_counter()
        proc = subprocess.Popen(
            [sys.executable, "-I", "-B", guard_path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=temp_dir,
            env=get_clean_env(),
            text=True,
            encoding='utf-8',
            errors='replace'
        )

        # Attach process to Job Object sandbox
        if not job_sandbox.assign_process(proc):
            proc.kill()
            proc.communicate()
            return ExecutionResult(
                status="runtime_unavailable",
                is_passed=False,
                error_message="Jarayonni xavfsiz Job Object muhitiga biriktirib bo'lmadi. Kod xavfsizlik maqsadida to'xtatildi."
            )

        try:
            stdout, stderr = proc.communicate(input=stdin_data, timeout=timeout)
            exec_time = int((time.perf_counter() - start_time) * 1000)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            return ExecutionResult(
                status="time_limit_exceeded",
                is_passed=False,
                error_message=f"Belgilangan vaqt chegarasidan oshdi ({timeout} soniya)",
                execution_time_ms=int(timeout * 1000)
            )

        # Output truncation
        if len(stdout.encode('utf-8')) > max_output:
            stdout = stdout[:max_output] + "\n... [Chiqish hajmi chegarasidan oshdi va qisqartirildi]"

        if proc.returncode != 0:
            err_msg = "Bajarilish vaqtida xatolik yuz berdi"
            if "PermissionError: Xavfsizlik qoidasi" in stderr:
                err_msg = "Xavfsizlik cheklovi buzildi: ruxsat berilmagan fayl, tarmoq yoki buyruq chaqirildi."
            return ExecutionResult(
                status="runtime_error",
                is_passed=False,
                stdout=stdout.strip(),
                stderr=stderr.strip(),
                error_message=err_msg,
                execution_time_ms=exec_time
            )

        return ExecutionResult(
            status="accepted",
            is_passed=True,
            stdout=stdout.strip(),
            stderr=stderr.strip(),
            execution_time_ms=exec_time
        )

    except Exception as e:
        return ExecutionResult(
            status="runtime_unavailable",
            is_passed=False,
            error_message=f"Himoyalangan ijro muhitini ishga tushirib bo'lmadi: {str(e)}"
        )
    finally:
        job_sandbox.close()
        shutil.rmtree(temp_dir, ignore_errors=True)


# -------------------------------------------------------------
# 2. C++ RUNNER (COMPILER DIAGNOSTICS + JOB OBJECT)
# -------------------------------------------------------------
def find_cpp_compiler() -> Optional[str]:
    custom_path = getattr(settings, 'CPP_COMPILER_PATH', '')
    if custom_path and os.path.exists(custom_path):
        return custom_path
    for candidate in ['g++', 'clang++', 'cl']:
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
    return None


def check_cpp_security(code: str) -> Optional[str]:
    dangerous_patterns = [
        (r'#\s*include\s*<winsock', "Tashqi tarmoq (winsock) kutubxonasiga murojaat"),
        (r'#\s*include\s*<sys/socket', "Tashqi tarmoq (socket) kutubxonasiga murojaat"),
        (r'#\s*include\s*<wininet', "Tashqi internet (wininet) kutubxonasiga murojaat"),
        (r'#\s*include\s*<urlmon', "Tashqi URL (urlmon) kutubxonasiga murojaat"),
        (r'\b(system|popen|_popen|_wsystem)\s*\(', "Tizim buyruqlarini (system/popen) chaqirish"),
        (r'\b(CreateProcess|CreateProcessA|CreateProcessW)\s*\(', "Qo'shimcha jarayon yaratish"),
        (r'\.env\b', "Maxfiy konfiguratsiya (.env) fayliga murojaat"),
        (r'db\.sqlite3\b', "Asosiy ma'lumotlar bazasi fayliga murojaat"),
    ]
    for pattern, reason in dangerous_patterns:
        if re.search(pattern, code, re.IGNORECASE):
            return f"Xavfsizlik qoidasi buzildi: {reason} taqiqlangan."
    return None


def run_cpp_code(code: str, stdin_data: str = "", timeout_seconds: Optional[int] = None) -> ExecutionResult:
    compiler = find_cpp_compiler()
    if not compiler:
        return ExecutionResult(
            status="runtime_unavailable",
            is_passed=False,
            error_message="C++ ijro muhiti (g++ yoki clang++) serverda o'rnatilmagan yoki topilmadi. "
                          "Iltimos, server administratoriga murojaat qiling yoki .env da CPP_COMPILER_PATH ni sozlang."
        )

    sec_err = check_cpp_security(code)
    if sec_err:
        return ExecutionResult(
            status="runtime_error",
            is_passed=False,
            error_message=sec_err
        )

    timeout = timeout_seconds or getattr(settings, 'EXECUTION_TIMEOUT_SECONDS', 4)
    max_memory = getattr(settings, 'MAX_MEMORY_MB', 128)
    temp_dir = tempfile.mkdtemp(prefix="pysphere_sec_cpp_")
    src_path = os.path.join(temp_dir, "solution.cpp")
    exe_name = "solution.exe" if os.name == 'nt' else "solution"
    exe_path = os.path.join(temp_dir, exe_name)

    job_sandbox = JobObjectSandbox(memory_mb=max_memory, max_processes=2)
    if os.name == 'nt' and not job_sandbox.is_active:
        shutil.rmtree(temp_dir, ignore_errors=True)
        return ExecutionResult(
            status="runtime_unavailable",
            is_passed=False,
            error_message="Xavfsiz ajratilgan ijro muhiti (OS Job Object) faollashtirilmadi. Kod xavfsizlik talablari sababli bajarilmadi."
        )

    try:
        with open(src_path, "w", encoding="utf-8") as f:
            f.write(code)

        # 1-qadam: Kompilyatsiya qilish (Job Object nazoratida)
        compile_proc = subprocess.Popen(
            [compiler, "-O2", "-Wall", "-std=c++17", "-o", exe_path, src_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=temp_dir,
            env=get_clean_env(),
            text=True,
            encoding='utf-8',
            errors='replace'
        )
        job_sandbox.assign_process(compile_proc)
        try:
            c_out, c_err = compile_proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            compile_proc.kill()
            compile_proc.communicate()
            return ExecutionResult(
                status="time_limit_exceeded",
                is_passed=False,
                error_message="C++ kompilyatsiyasi vaqt chegarasidan oshdi (10 soniya)"
            )

        if compile_proc.returncode != 0:
            compiler_msg = (c_err or c_out).strip()
            return ExecutionResult(
                status="compilation_error",
                is_passed=False,
                compiler_output=compiler_msg,
                error_message="Kompilyatsiya jarayonida xatolik yuz berdi"
            )

        # 2-qadam: Dasturni ishga tushirish (Job Object nazoratida)
        run_start = time.perf_counter()
        proc = subprocess.Popen(
            [exe_path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=temp_dir,
            env=get_clean_env(),
            text=True,
            encoding='utf-8',
            errors='replace'
        )

        if not job_sandbox.assign_process(proc):
            proc.kill()
            proc.communicate()
            return ExecutionResult(
                status="runtime_unavailable",
                is_passed=False,
                error_message="Jarayonni xavfsiz Job Object muhitiga biriktirib bo'lmadi."
            )

        try:
            stdout, stderr = proc.communicate(input=stdin_data, timeout=timeout)
            exec_time = int((time.perf_counter() - run_start) * 1000)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            return ExecutionResult(
                status="time_limit_exceeded",
                is_passed=False,
                compiler_output="Kompilyatsiya muvaffaqiyatli yakunlandi.",
                error_message=f"Dastur vaqt chegarasidan oshdi ({timeout} soniya)",
                execution_time_ms=int(timeout * 1000)
            )

        if proc.returncode != 0:
            return ExecutionResult(
                status="runtime_error",
                is_passed=False,
                compiler_output="Kompilyatsiya muvaffaqiyatli yakunlandi.",
                stdout=stdout.strip(),
                stderr=stderr.strip(),
                error_message=f"Dastur xato kod bilan tugadi (kod: {proc.returncode})",
                execution_time_ms=exec_time
            )

        return ExecutionResult(
            status="accepted",
            is_passed=True,
            compiler_output="Kompilyatsiya muvaffaqiyatli yakunlandi (xatolarsiz).",
            stdout=stdout.strip(),
            stderr=stderr.strip(),
            execution_time_ms=exec_time
        )

    except Exception as e:
        return ExecutionResult(
            status="runtime_unavailable",
            is_passed=False,
            error_message=f"C++ himoyalangan ijro tizimi xatosi: {str(e)}"
        )
    finally:
        job_sandbox.close()
        shutil.rmtree(temp_dir, ignore_errors=True)


# -------------------------------------------------------------
# 3. JAVA RUNNER (JDK DETECTION + ISOLATED EXECUTION)
# -------------------------------------------------------------
def find_java_tools():
    javac = shutil.which('javac')
    java = shutil.which('java')
    return javac, java


def check_java_security(code: str) -> Optional[str]:
    dangerous_patterns = [
        (r'java\.net\.(Socket|ServerSocket|URL|HttpURLConnection|DatagramSocket)', "Tashqi tarmoqqa ulanish"),
        (r'Runtime\.getRuntime\(\)\.exec', "Tizim buyruqlarini (Runtime.exec) chaqirish"),
        (r'ProcessBuilder', "Qo'shimcha jarayon yaratish"),
        (r'\.env\b', "Maxfiy konfiguratsiya (.env) fayliga murojaat"),
        (r'db\.sqlite3\b', "Asosiy ma'lumotlar bazasi fayliga murojaat"),
    ]
    for pattern, reason in dangerous_patterns:
        if re.search(pattern, code, re.IGNORECASE):
            return f"Xavfsizlik qoidasi buzildi: {reason} taqiqlangan."
    return None


def run_java_code(code: str, stdin_data: str = "", timeout_seconds: Optional[int] = None) -> ExecutionResult:
    javac, java = find_java_tools()
    if not javac or not java:
        return ExecutionResult(
            status="runtime_unavailable",
            is_passed=False,
            error_message="Java ijro muhiti (JDK / javac) serverda o'rnatilmagan yoki topilmadi. "
                          "Admin paneldan Java bo'limi yaratilgan, biroq kodni bajarish uchun serverda Java muhitini o'rnatish lozim."
        )

    sec_err = check_java_security(code)
    if sec_err:
        return ExecutionResult(
            status="runtime_error",
            is_passed=False,
            error_message=sec_err
        )

    timeout = timeout_seconds or getattr(settings, 'EXECUTION_TIMEOUT_SECONDS', 4)
    max_memory = getattr(settings, 'MAX_MEMORY_MB', 128)
    temp_dir = tempfile.mkdtemp(prefix="pysphere_sec_java_")
    src_path = os.path.join(temp_dir, "Solution.java")

    job_sandbox = JobObjectSandbox(memory_mb=max_memory, max_processes=2)
    if os.name == 'nt' and not job_sandbox.is_active:
        shutil.rmtree(temp_dir, ignore_errors=True)
        return ExecutionResult(
            status="runtime_unavailable",
            is_passed=False,
            error_message="Xavfsiz ajratilgan ijro muhiti (OS Job Object) faollashtirilmadi. Kod xavfsizlik talablari sababli bajarilmadi."
        )

    try:
        with open(src_path, "w", encoding="utf-8") as f:
            f.write(code)

        # 1-qadam: javac Solution.java (Job Object nazoratida)
        compile_proc = subprocess.Popen(
            [javac, "-encoding", "UTF-8", "Solution.java"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=temp_dir,
            env=get_clean_env(),
            text=True,
            encoding='utf-8',
            errors='replace'
        )
        job_sandbox.assign_process(compile_proc)
        try:
            c_out, c_err = compile_proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            compile_proc.kill()
            compile_proc.communicate()
            return ExecutionResult(
                status="time_limit_exceeded",
                is_passed=False,
                error_message="Java kompilyatsiyasi vaqt chegarasidan oshdi (10 soniya)"
            )

        if compile_proc.returncode != 0:
            compiler_msg = (c_err or c_out).strip()
            return ExecutionResult(
                status="compilation_error",
                is_passed=False,
                compiler_output=compiler_msg,
                error_message="Java kompilyatsiya jarayonida xatolik yuz berdi"
            )

        # 2-qadam: java -Xmx128m Solution (Job Object nazoratida)
        run_start = time.perf_counter()
        proc = subprocess.Popen(
            [java, f"-Xmx{max_memory}m", "Solution"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=temp_dir,
            env=get_clean_env(),
            text=True,
            encoding='utf-8',
            errors='replace'
        )

        if not job_sandbox.assign_process(proc):
            proc.kill()
            proc.communicate()
            return ExecutionResult(
                status="runtime_unavailable",
                is_passed=False,
                error_message="Jarayonni xavfsiz Job Object muhitiga biriktirib bo'lmadi."
            )

        try:
            stdout, stderr = proc.communicate(input=stdin_data, timeout=timeout)
            exec_time = int((time.perf_counter() - run_start) * 1000)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            return ExecutionResult(
                status="time_limit_exceeded",
                is_passed=False,
                compiler_output="Java kompilyatsiyasi muvaffaqiyatli yakunlandi.",
                error_message=f"Dastur vaqt chegarasidan oshdi ({timeout} soniya)",
                execution_time_ms=int(timeout * 1000)
            )

        if proc.returncode != 0:
            return ExecutionResult(
                status="runtime_error",
                is_passed=False,
                compiler_output="Java kompilyatsiyasi muvaffaqiyatli yakunlandi.",
                stdout=stdout.strip(),
                stderr=stderr.strip(),
                error_message="Java dasturi xato bilan tugadi",
                execution_time_ms=exec_time
            )

        return ExecutionResult(
            status="accepted",
            is_passed=True,
            compiler_output="Java dasturi muvaffaqiyatli bajarildi.",
            stdout=stdout.strip(),
            stderr=stderr.strip(),
            execution_time_ms=exec_time
        )

    except Exception as e:
        return ExecutionResult(
            status="runtime_unavailable",
            is_passed=False,
            error_message=f"Java ijro tizimi xatosi: {str(e)}"
        )
    finally:
        job_sandbox.close()
        shutil.rmtree(temp_dir, ignore_errors=True)


# -------------------------------------------------------------
# 4. GO RUNNER (GOLANG RUNTIME DETECTION + ISOLATED EXECUTION)
# -------------------------------------------------------------
def find_go_compiler() -> Optional[str]:
    custom_path = getattr(settings, 'GO_COMPILER_PATH', '')
    if custom_path and os.path.exists(custom_path):
        return custom_path
    return shutil.which('go')


def check_go_security(code: str) -> Optional[str]:
    dangerous_patterns = [
        (r'"net\b|"net/http\b', "Tashqi tarmoqqa ulanish (net paketlari)"),
        (r'"os/exec\b', "Tizim buyruqlarini (os/exec) chaqirish"),
        (r'\.env\b', "Maxfiy konfiguratsiya (.env) fayliga murojaat"),
        (r'db\.sqlite3\b', "Asosiy ma'lumotlar bazasi fayliga murojaat"),
    ]
    for pattern, reason in dangerous_patterns:
        if re.search(pattern, code, re.IGNORECASE):
            return f"Xavfsizlik qoidasi buzildi: {reason} taqiqlangan."
    return None


def run_go_code(code: str, stdin_data: str = "", timeout_seconds: Optional[int] = None) -> ExecutionResult:
    compiler = find_go_compiler()
    if not compiler:
        return ExecutionResult(
            status="runtime_unavailable",
            is_passed=False,
            error_message="Go dasturlash tili ijro muhiti (go compiler/runtime) serverda o'rnatilmagan yoki topilmadi. "
                          "Admin paneldan Go bo'limi ochilgan, biroq Go ijro muhiti serverga ulanmagan. "
                          "Ushbu mashqni boshqa tilda bajarish taqiqlangan."
        )

    sec_err = check_go_security(code)
    if sec_err:
        return ExecutionResult(
            status="runtime_error",
            is_passed=False,
            error_message=sec_err
        )

    timeout = timeout_seconds or getattr(settings, 'EXECUTION_TIMEOUT_SECONDS', 4)
    max_memory = getattr(settings, 'MAX_MEMORY_MB', 128)
    temp_dir = tempfile.mkdtemp(prefix="pysphere_sec_go_")
    src_path = os.path.join(temp_dir, "main.go")
    exe_name = "solution.exe" if os.name == 'nt' else "solution"
    exe_path = os.path.join(temp_dir, exe_name)

    job_sandbox = JobObjectSandbox(memory_mb=max_memory, max_processes=2)
    if os.name == 'nt' and not job_sandbox.is_active:
        shutil.rmtree(temp_dir, ignore_errors=True)
        return ExecutionResult(
            status="runtime_unavailable",
            is_passed=False,
            error_message="Xavfsiz ajratilgan ijro muhiti (OS Job Object) faollashtirilmadi. Kod xavfsizlik talablari sababli bajarilmadi."
        )

    try:
        with open(src_path, "w", encoding="utf-8") as f:
            f.write(code)

        # 1-qadam: go build (Job Object nazoratida)
        compile_proc = subprocess.Popen(
            [compiler, "build", "-o", exe_path, src_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=temp_dir,
            env=get_clean_env(),
            text=True,
            encoding='utf-8',
            errors='replace'
        )
        job_sandbox.assign_process(compile_proc)
        try:
            c_out, c_err = compile_proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            compile_proc.kill()
            compile_proc.communicate()
            return ExecutionResult(
                status="time_limit_exceeded",
                is_passed=False,
                error_message="Go kompilyatsiyasi vaqt chegarasidan oshdi (10 soniya)"
            )

        if compile_proc.returncode != 0:
            compiler_msg = (c_err or c_out).strip()
            return ExecutionResult(
                status="compilation_error",
                is_passed=False,
                compiler_output=compiler_msg,
                error_message="Go kompilyatsiya jarayonida xatolik yuz berdi"
            )

        # 2-qadam: Dasturni ishga tushirish (Job Object nazoratida)
        run_start = time.perf_counter()
        proc = subprocess.Popen(
            [exe_path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=temp_dir,
            env=get_clean_env(),
            text=True,
            encoding='utf-8',
            errors='replace'
        )
        if not job_sandbox.assign_process(proc):
            proc.kill()
            proc.communicate()
            return ExecutionResult(
                status="runtime_unavailable",
                is_passed=False,
                error_message="Jarayonni operatsion tizimning ajratilgan Job Object muhitiga biriktirib bo'lmadi."
            )

        try:
            stdout, stderr = proc.communicate(input=stdin_data, timeout=timeout)
            exec_time = int((time.perf_counter() - run_start) * 1000)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            return ExecutionResult(
                status="time_limit_exceeded",
                is_passed=False,
                compiler_output="Go kompilyatsiyasi muvaffaqiyatli yakunlandi.",
                error_message=f"Dastur vaqt chegarasidan oshdi ({timeout} soniya)",
                execution_time_ms=int(timeout * 1000)
            )

        if proc.returncode != 0:
            return ExecutionResult(
                status="runtime_error",
                is_passed=False,
                compiler_output="Go kompilyatsiyasi muvaffaqiyatli yakunlandi.",
                stdout=stdout.strip(),
                stderr=stderr.strip(),
                error_message="Go dasturi xato bilan tugadi",
                execution_time_ms=exec_time
            )

        return ExecutionResult(
            status="accepted",
            is_passed=True,
            compiler_output="Go dasturi muvaffaqiyatli bajarildi.",
            stdout=stdout.strip(),
            stderr=stderr.strip(),
            execution_time_ms=exec_time
        )
    except Exception as e:
        return ExecutionResult(
            status="runtime_unavailable",
            is_passed=False,
            error_message=f"Go ijro tizimi xatosi: {str(e)}"
        )
    finally:
        job_sandbox.close()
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

def run_sql_query(query: str, timeout_seconds: int = 4) -> ExecutionResult:
    start_time = time.perf_counter()
    conn = sqlite3.connect(":memory:")
    cursor = conn.cursor()

    try:
        cursor.executescript(SAMPLE_SQL_INIT)

        # Validate read-only query
        uncommented = re.sub(r'--.*?$', '', query, flags=re.MULTILINE)
        uncommented = re.sub(r'/\*.*?\*/', '', uncommented, flags=re.DOTALL)
        clean_query = uncommented.strip().rstrip(";")
        tokens = clean_query.split()
        first_token = tokens[0].lstrip('(').upper() if tokens else ""
        if first_token not in ['SELECT', 'WITH']:
            return ExecutionResult(
                status="runtime_error",
                is_passed=False,
                error_message="Faqat SELECT yoki WITH so'rovlariga ruxsat berilgan."
            )

        cursor.execute(clean_query)
        columns = [desc[0] for desc in cursor.description] if cursor.description else []
        rows = cursor.fetchall()
        exec_time = int((time.perf_counter() - start_time) * 1000)

        text_rows = []
        for r in rows:
            text_rows.append([str(c) if c is not None else "NULL" for c in r])

        return ExecutionResult(
            status="accepted",
            is_passed=True,
            table_columns=columns,
            table_rows=text_rows,
            execution_time_ms=exec_time,
            stdout=f"{len(rows)} qator natija qaytdi."
        )

    except sqlite3.Error as e:
        return ExecutionResult(
            status="runtime_error",
            is_passed=False,
            error_message=f"SQL Sintaksis yoki bajarilish xatosi: {str(e)}"
        )
    finally:
        conn.close()


# -------------------------------------------------------------
# 5. SOLISHTIRISH VA BAHOLASH (Comparison & Grading)
# -------------------------------------------------------------
def normalize_text(text: str) -> str:
    lines = [line.strip() for line in text.replace('\r\n', '\n').split('\n')]
    return '\n'.join([l for l in lines if l]).strip()


def compare_sql_results(actual_cols: List[str], actual_rows: List[List[Any]], 
                        expected_raw: str, check_order: bool = False) -> bool:
    exp_lines = [l.strip() for l in expected_raw.replace('\r\n', '\n').split('\n') if l.strip()]
    if not exp_lines:
        return len(actual_rows) == 0

    act_lines = ['\t'.join([str(c).strip() for c in row]) for row in actual_rows]
    if not act_lines:
        act_lines = [' '.join([str(c).strip() for c in row]) for row in actual_rows]

    act_normalized = [' '.join(l.split()) for l in act_lines]
    exp_normalized = [' '.join(l.split()) for l in exp_lines]

    if len(act_normalized) != len(exp_normalized):
        return False

    if check_order:
        return act_normalized == exp_normalized
    else:
        return sorted(act_normalized) == sorted(exp_normalized)


def execute_task_code(task, code: str, is_submit: bool = False, custom_stdin: str = "") -> Dict[str, Any]:
    lang_code = task.language.code.lower()
    test_cases = list(task.test_cases.all().order_by('order', 'id'))
    
    # Maxsus kirish qiymati (custom_stdin) bilan Yuritish (Run)
    if not is_submit and custom_stdin:
        if lang_code == 'python':
            exec_res = run_python_code(code, stdin_data=custom_stdin)
        elif lang_code == 'cpp':
            exec_res = run_cpp_code(code, stdin_data=custom_stdin)
        elif lang_code == 'java':
            exec_res = run_java_code(code, stdin_data=custom_stdin)
        elif lang_code == 'go':
            exec_res = run_go_code(code, stdin_data=custom_stdin)
        elif lang_code == 'sql':
            exec_res = run_sql_query(code)
        else:
            return {
                'status': 'runtime_unavailable',
                'is_passed': False,
                'error_message': f"'{lang_code}' dasturlash tili uchun ijro muhiti mavjud emas. Mashqni boshqa tilda bajarish taqiqlangan.",
                'passed_count': 0,
                'total_count': 1,
                'execution_time_ms': 0,
                'compiler_output': '',
                'stdout': '',
                'stderr': '',
                'table_columns': [],
                'table_rows': [],
                'details': []
            }

        return {
            'status': exec_res.status,
            'is_passed': exec_res.is_passed,
            'passed_count': 1 if exec_res.is_passed else 0,
            'total_count': 1,
            'execution_time_ms': exec_res.execution_time_ms,
            'compiler_output': exec_res.compiler_output,
            'stdout': exec_res.stdout,
            'stderr': exec_res.stderr,
            'table_columns': exec_res.table_columns,
            'table_rows': exec_res.table_rows,
            'error_message': exec_res.error_message,
            'details': [{
                'test_idx': 1,
                'is_hidden': False,
                'passed': exec_res.is_passed,
                'stdin': custom_stdin,
                'expected': "(Maxsus kiritish)",
                'actual_stdout': exec_res.stdout,
                'actual_stderr': exec_res.stderr,
                'compiler_output': exec_res.compiler_output,
                'table_columns': exec_res.table_columns,
                'table_rows': exec_res.table_rows,
                'error_message': exec_res.error_message,
                'status': exec_res.status
            }]
        }

    if not is_submit:
        target_tests = [t for t in test_cases if not t.is_hidden]
        if not target_tests and test_cases:
            target_tests = [test_cases[0]]
    else:
        target_tests = test_cases

    results_detail = []
    all_passed = True
    total_time = 0
    final_status = "accepted"
    compiler_out = ""

    if not target_tests:
        if lang_code == 'python':
            res = run_python_code(code, stdin_data=custom_stdin)
        elif lang_code == 'cpp':
            res = run_cpp_code(code, stdin_data=custom_stdin)
        elif lang_code == 'java':
            res = run_java_code(code, stdin_data=custom_stdin)
        elif lang_code == 'go':
            res = run_go_code(code, stdin_data=custom_stdin)
        elif lang_code == 'sql':
            res = run_sql_query(code)
        else:
            res = ExecutionResult(status="runtime_unavailable", is_passed=False, 
                                  error_message=f"'{lang_code}' dasturlash tili uchun ijro muhiti mavjud emas. Mashqni boshqa tilda bajarish taqiqlangan.")
        
        return {
            'status': res.status,
            'is_passed': res.is_passed,
            'stdout': res.stdout,
            'stderr': res.stderr,
            'compiler_output': res.compiler_output,
            'error_message': res.error_message,
            'execution_time_ms': res.execution_time_ms,
            'table_columns': res.table_columns,
            'table_rows': res.table_rows,
            'passed_count': 1 if res.is_passed else 0,
            'total_count': 1,
            'details': [{'test_idx': 1, 'passed': res.is_passed, 'stdout': res.stdout, 'stderr': res.stderr}]
        }

    for idx, tc in enumerate(target_tests, start=1):
        stdin = tc.stdin
        expected = tc.expected_output

        if lang_code == 'python':
            exec_res = run_python_code(code, stdin_data=stdin)
            passed = (exec_res.status == 'accepted') and (normalize_text(exec_res.stdout) == normalize_text(expected))
        elif lang_code == 'cpp':
            exec_res = run_cpp_code(code, stdin_data=stdin)
            compiler_out = exec_res.compiler_output
            passed = (exec_res.status == 'accepted') and (normalize_text(exec_res.stdout) == normalize_text(expected))
        elif lang_code == 'java':
            exec_res = run_java_code(code, stdin_data=stdin)
            compiler_out = exec_res.compiler_output
            passed = (exec_res.status == 'accepted') and (normalize_text(exec_res.stdout) == normalize_text(expected))
        elif lang_code == 'go':
            exec_res = run_go_code(code, stdin_data=stdin)
            compiler_out = exec_res.compiler_output
            passed = (exec_res.status == 'accepted') and (normalize_text(exec_res.stdout) == normalize_text(expected))
        elif lang_code == 'sql':
            exec_res = run_sql_query(code)
            passed = (exec_res.status == 'accepted') and compare_sql_results(
                exec_res.table_columns, exec_res.table_rows, expected, check_order=task.sql_check_order
            )
        else:
            return {
                'status': 'runtime_unavailable',
                'is_passed': False,
                'error_message': f"'{lang_code}' dasturlash tili uchun ijro muhiti mavjud emas. Mashqni boshqa tilda bajarish taqiqlangan.",
                'passed_count': 0,
                'total_count': len(target_tests),
                'execution_time_ms': 0,
                'compiler_output': '',
                'stdout': '',
                'stderr': '',
                'table_columns': [],
                'table_rows': [],
                'details': []
            }

        total_time += exec_res.execution_time_ms
        if not passed:
            all_passed = False
            if exec_res.status != 'accepted':
                final_status = exec_res.status
            else:
                final_status = 'wrong_answer'

        results_detail.append({
            'test_idx': idx,
            'is_hidden': tc.is_hidden,
            'passed': passed,
            'stdin': tc.stdin if not tc.is_hidden else "[Yashirin test]",
            'expected': expected if not tc.is_hidden else "[Yashirin natija]",
            'actual_stdout': exec_res.stdout,
            'actual_stderr': exec_res.stderr,
            'compiler_output': exec_res.compiler_output,
            'table_columns': exec_res.table_columns,
            'table_rows': exec_res.table_rows,
            'error_message': exec_res.error_message,
            'status': exec_res.status if exec_res.status != 'accepted' else ('accepted' if passed else 'wrong_answer')
        })

    passed_count = sum(1 for r in results_detail if r['passed'])
    first_res = results_detail[0] if results_detail else {}
    failing_res = next((r for r in results_detail if not r['passed']), first_res)
    primary_res = first_res if (is_submit and all_passed) else (failing_res if is_submit else first_res)

    return {
        'status': 'accepted' if all_passed else final_status,
        'is_passed': all_passed,
        'passed_count': passed_count,
        'total_count': len(target_tests),
        'execution_time_ms': total_time,
        'compiler_output': compiler_out or primary_res.get('compiler_output', ''),
        'stdout': primary_res.get('actual_stdout', ''),
        'stderr': primary_res.get('actual_stderr', ''),
        'table_columns': primary_res.get('table_columns', []),
        'table_rows': primary_res.get('table_rows', []),
        'error_message': primary_res.get('error_message', ''),
        'details': results_detail
    }
