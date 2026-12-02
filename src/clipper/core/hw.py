"""Pick the fastest hardware this machine has, once, and remember it.

  render.encoder: auto   -> NVIDIA (h264_nvenc), else Intel Quick Sync (h264_qsv),
                            else AMD (h264_amf), else CPU (libx264). Each is tried
                            with a real test encode, because FFmpeg lists encoders
                            it was built with even when the hardware is absent.
  transcribe.device: auto -> "cuda" when an NVIDIA GPU and its CUDA libraries are
                            usable by the speech library, else "cpu".

The answer is cached in <data_dir>/hardware.json. Delete that file (or run
``clipper hardware --refresh``) after changing GPU or drivers.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

from ..config import Config
from .tools import find_tool
from .work import read_json, write_json

log = logging.getLogger(__name__)

ENCODERS = ("h264_nvenc", "h264_qsv", "h264_amf")


def _encoder_works(ffmpeg: str, name: str) -> bool:
    try:
        proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=1080x1920:r=30",
             "-frames:v", "5", "-c:v", name, "-f", "null", "-"],
            capture_output=True, stdin=subprocess.DEVNULL, timeout=60,
        )
        return proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def nvidia_dirs() -> list[str]:
    """Folders holding NVIDIA's libraries installed as Python packages (setup.ps1 -Gpu), e.g. .../nvidia/cublas/bin."""
    import sysconfig

    root = Path(sysconfig.get_paths()["purelib"]) / "nvidia"
    return sorted(str(p) for p in root.glob("*/bin") if any(p.glob("*.dll"))) if root.is_dir() else []


def add_nvidia_dirs() -> list[str]:
    """Let Windows find those libraries. Call before the speech library is imported; child processes inherit it."""
    dirs = nvidia_dirs()
    if sys.platform != "win32" or not dirs:
        return dirs
    have = os.environ.get("PATH", "").split(os.pathsep)
    os.environ["PATH"] = os.pathsep.join([d for d in dirs if d not in have] + have)
    for d in dirs:
        try:
            os.add_dll_directory(d)
        except OSError as e:
            log.warning("could not add the NVIDIA library folder %s (%s)", d, e)
    return dirs


def _cuda_usable() -> tuple[bool, int]:
    """(usable, VRAM in MB). Usable means the speech library can actually open a CUDA device."""
    add_nvidia_dirs()
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() < 1:
            return False, 0
        ctranslate2.get_supported_compute_types("cuda")  # raises when the CUDA libraries are missing
    except Exception as e:
        log.info("no usable NVIDIA card for speech-to-text (%s)", e)
        return False, 0
    vram = 0
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=20).stdout
        vram = int(out.strip().splitlines()[0])
    except Exception as e:
        log.warning("could not read the NVIDIA card's memory size (%s); assuming a small card", e)
    return True, vram


def detect(cfg: Config, refresh: bool = False) -> dict:
    path = cfg.data_dir / "hardware.json"
    cached = None if refresh else read_json(path)
    if cached:
        return cached
    ffmpeg = find_tool("ffmpeg", cfg.data_dir)
    encoder = next((e for e in ENCODERS if _encoder_works(ffmpeg, e)), "libx264")
    cuda, vram = _cuda_usable()
    info = {
        "encoder": encoder,
        "whisper_device": "cuda" if cuda else "cpu",
        # 4 GB cards cannot hold the large model in float16 alongside anything else; int8_float16 halves it.
        "whisper_compute_type": ("float16" if vram >= 6000 else "int8_float16") if cuda else "int8",
        "vram_mb": vram,
    }
    write_json(path, info)
    log.info("hardware: video encoder %s, speech on %s (%s)", info["encoder"], info["whisper_device"], info["whisper_compute_type"])
    return info


_CUDA_TRIAL = """
import sys
import numpy as np
from faster_whisper import WhisperModel
m = WhisperModel(sys.argv[1], device="cuda", compute_type=sys.argv[2], download_root=sys.argv[3])
segments, _info = m.transcribe(np.zeros(16000, dtype="float32"))
list(segments)
print("CUDA-OK")
"""


VC_NEEDED = (14, 40)  # libraries built with Visual Studio 2022 17.10 or later crash inside an older msvcp140.dll
VC_DOWNLOAD = "https://aka.ms/vs/17/release/vc_redist.x64.exe"


def vc_runtime_version(path: str | None = None) -> tuple[int, ...] | None:
    """Version of Windows' shared C++ runtime (msvcp140.dll), which the speech library uses; None if absent or not Windows."""
    if sys.platform != "win32":
        return None
    path = path or os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "msvcp140.dll")
    try:
        import ctypes
        from ctypes import wintypes

        ver = ctypes.WinDLL("version")
        ver.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        ver.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        ver.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.UINT)]
        size = ver.GetFileVersionInfoSizeW(path, None)
        if not size:
            return None
        data = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(path, 0, size, data):
            return None
        block, length = ctypes.c_void_p(), wintypes.UINT()
        if not ver.VerQueryValueW(data, "\\", ctypes.byref(block), ctypes.byref(length)):
            return None
        fixed = ctypes.cast(block, ctypes.POINTER(wintypes.DWORD * 13)).contents  # VS_FIXEDFILEINFO
        ms, ls = fixed[2], fixed[3]
        return (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF)
    except Exception as e:
        log.warning("could not read the version of msvcp140.dll (%s)", e)
        return None


def runtime_problem(version: tuple[int, ...] | None = None, check: bool = True) -> str:
    """What is wrong with Windows' C++ runtime for the speech library and how to fix it; "" when it is fine."""
    if sys.platform != "win32":
        return ""
    if check:
        version = vc_runtime_version()
    fix = (f"Install the current 'Microsoft Visual C++ Redistributable (x64)' from {VC_DOWNLOAD} "
           "(or run: winget install Microsoft.VCRedist.2015+.x64), restart the computer, then try again. "
           "Or let the program do it: Repair (Settings, Setup check) or Install the video tools (Set up page) fetches Microsoft's installer, and Windows asks you to allow it.")
    if version is None:
        return "Windows' C++ runtime (msvcp140.dll) is missing, and the speech-to-text library needs it. " + fix
    if version[:2] < VC_NEEDED:
        return (f"Windows' C++ runtime (msvcp140.dll) on this computer is version {'.'.join(map(str, version))}, which is too old: "
                f"the speech-to-text library needs {VC_NEEDED[0]}.{VC_NEEDED[1]} or newer and crashes with an 'access violation' on older ones. " + fix)
    return ""


CRASH_CODES = {
    0xC0000005: "access violation: a crash inside the speech library",
    0xC000001D: "illegal instruction: this processor lacks something the speech library needs",
    0xC0000135: "a required system library (DLL) is missing",
    0xC0000409: "the speech library aborted",
    0xC00000FD: "stack overflow",
}


def describe_exit(code: int) -> str:
    """A crash exit code in words. Windows reports crashes as large negative numbers."""
    unsigned = code & 0xFFFFFFFF
    if 0 <= code < 256:
        return f"it ended with an error (exit code {code})"
    return f"it crashed: exit code {code} (0x{unsigned:08X}, {CRASH_CODES.get(unsigned, 'killed, or a crash inside a native library')})"


def trial_load(model: str, device: str, compute_type: str, models_dir: str, env: dict[str, str] | None = None,
               library: str | None = None) -> tuple[bool, str]:
    """Load the speech model and transcribe a second of silence in a separate process: (worked, everything it said).

    A damaged model file or missing GPU libraries kill the process inside native code, with no Python error.
    Trying it in a child first means that death is seen and reported instead of taking the program with it.
    """
    add_nvidia_dirs()  # the child inherits PATH
    python = [sys.executable]
    if library:  # the same trial with another version of the speech library, in a throwaway environment made by uv
        import shutil

        from ..config import PROJECT_ROOT

        uv = shutil.which("uv")
        if not uv:
            return False, "uv was not found, so another library version cannot be tried"
        python = [uv, "run", "--quiet", "--project", str(PROJECT_ROOT), "--with", library, "python"]
    try:
        proc = subprocess.run(
            python + ["-X", "faulthandler", "-c", _CUDA_TRIAL.replace('"cuda"', "sys.argv[4]"), model, compute_type, models_dir, device],
            capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL, timeout=900 if library else 3600,
            env={**os.environ, **(env or {})},
        )
    except Exception as e:
        return False, f"could not start the trial: {e}"
    if "CUDA-OK" in proc.stdout:
        return True, ""
    cause = runtime_problem()
    return False, ((f"LIKELY CAUSE: {cause}\n" if cause else "") + describe_exit(proc.returncode) + "\n" + proc.stderr.strip()[-1500:]).strip()


def machine_facts() -> list[str]:
    """Lines describing this computer and the speech library, for a problem report."""
    import platform

    facts = [f"system: {platform.platform()}", f"processor: {platform.processor()} ({os.cpu_count()} threads)", f"python: {sys.version.split()[0]}"]
    try:
        import ctypes

        class Mem(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in ("total", "free", "a", "b", "c", "d", "e")]

        m = Mem()
        m.length = ctypes.sizeof(Mem)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        facts.append(f"memory: {m.total / 2**30:.1f} GB installed, {m.free / 2**30:.1f} GB free")
    except Exception as e:
        facts.append(f"memory: could not be read ({e})")
    try:
        import ctranslate2
        import faster_whisper

        facts.append(f"speech library: ctranslate2 {ctranslate2.__version__}, faster-whisper {faster_whisper.__version__}")
        facts.append(f"processor number formats: {sorted(ctranslate2.get_supported_compute_types('cpu'))}")
        facts.append(f"NVIDIA cards the library sees: {ctranslate2.get_cuda_device_count()}")
        facts.append(f"NVIDIA libraries installed for speech (setup.ps1 -Gpu): {nvidia_dirs() or 'none'}")
        if sys.platform == "win32":
            v = vc_runtime_version()
            facts.append(f"Windows C++ runtime (msvcp140.dll): {'.'.join(map(str, v)) if v else 'MISSING'}; needs {VC_NEEDED[0]}.{VC_NEEDED[1]} or newer"
                         f" -> {'TOO OLD' if runtime_problem() else 'fine'}")
    except Exception as e:
        facts.append(f"speech library: could not be read ({e})")
    try:
        from ..config import load_env

        load_env()
        facts.append("keys in .env on this computer: " + ", ".join(
            f"{name} {'set' if os.environ.get(key) else 'NOT set'}"
            for name, key in (("Claude (ANTHROPIC_API_KEY)", "ANTHROPIC_API_KEY"), ("ElevenLabs", "ELEVENLABS_API_KEY"), ("Groq", "GROQ_API_KEY"))))
        import shutil as _shutil

        facts.append(f"Claude Code command (for llm.backend: claude-code): {_shutil.which('claude') or 'not installed'}")
    except Exception as e:
        facts.append(f"keys: could not be read ({e})")
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
                             capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=20).stdout.strip()
        facts.append(f"nvidia-smi: {out or 'no answer'}")
    except Exception as e:
        facts.append(f"nvidia-smi: not available ({e})")
    return facts


# (label, model, device, compute type, extra environment) tried by ``clipper doctor``, each in its own process.
SPEECH_TRIALS = [
    ("tiny model, processor", "tiny", "cpu", "int8", {}),
    ("usual model, processor, int8 (the default)", None, "cpu", "int8", {}),
    ("usual model, processor, float32", None, "cpu", "float32", {}),
    ("usual model, processor, int8, one thread", None, "cpu", "int8", {"OMP_NUM_THREADS": "1"}),
    ("usual model, processor, int8, AVX2 only", None, "cpu", "int8", {"CT2_FORCE_CPU_ISA": "AVX2"}),
    ("usual model, processor, int8, plain instructions", None, "cpu", "int8", {"CT2_FORCE_CPU_ISA": "GENERIC"}),
    ("usual model, processor, int8, without Intel MKL", None, "cpu", "int8", {"CT2_USE_MKL": "0"}),
    ("usual model, NVIDIA card, int8_float16", None, "cuda", "int8_float16", {}),
    ("tiny model, processor, NVIDIA card hidden from the library", "tiny", "cpu", "int8", {"CUDA_VISIBLE_DEVICES": "-1"}),
]
# Older releases of the speech library, newest first, tried when the installed one fails.
OLDER_LIBRARIES = ["ctranslate2==4.8.5", "ctranslate2==4.8.2", "ctranslate2==4.7.2"]


def doctor(cfg: Config) -> bool:
    """Print this computer's facts and try loading the speech model several ways. True when the default way works."""
    models = cfg.data_dir / "models"
    models.mkdir(parents=True, exist_ok=True)
    for line in machine_facts():
        print(line)
    if runtime_problem():
        print(f"\n*** {runtime_problem()} ***")
    print(f"models folder: {models}")
    print("\nTrying speech-to-text several ways, each in its own process (a few minutes; nothing here can crash this window):")
    default_ok, seen = False, []

    def report(label: str, ok: bool, why: str, extra: str = "") -> None:
        print(f"\n[{'WORKS' if ok else 'FAILS'}] {label}{extra}", flush=True)
        if ok:
            return
        import re

        same = re.sub(r"0x[0-9a-fA-F]+", "0x", why)  # thread numbers differ on every run
        if same in seen:
            print("    exactly the same failure as the first one printed above with this text")
        else:
            seen.append(same)
            print("    " + why.replace("\n", "\n    "))

    for label, model, device, compute_type, env in SPEECH_TRIALS:
        ok, why = trial_load(model or cfg.transcribe.model, device, compute_type, str(models), env)
        report(label, ok, why, f"  {env}" if env else "")
        if label.endswith("(the default)"):
            default_ok = ok
    if not default_ok:
        print("\nThe installed speech library fails, so older releases are tried (each is downloaded once, about 20 MB):")
        for library in OLDER_LIBRARIES:
            ok, why = trial_load("tiny", "cpu", "int8", str(models), library=library)
            report(f"tiny model, processor, with {library}", ok, why)
    print("\nCopy everything above when reporting a problem.")
    return default_ok


def confirm_cuda(cfg: Config, model: str, compute_type: str, models_dir: str) -> tuple[str, str]:
    """(device, compute_type) after proving once that speech really runs on the NVIDIA card.

    Seeing the card is not enough: when NVIDIA's cuBLAS or cuDNN libraries are missing, loading the model
    kills the whole program without an error message. So the first load is tried in a separate process;
    if that dies, the answer is recorded and speech runs on the CPU from then on.
    """
    path = cfg.data_dir / "hardware.json"
    info = read_json(path, {}) or {}
    if info.get("cuda_checked"):
        return info.get("whisper_device", "cpu"), info.get("whisper_compute_type", "int8")
    log.info("checking that speech-to-text really runs on the NVIDIA card (once; the first run also downloads the model)")
    ok, why = trial_load(model, "cuda", compute_type, models_dir)
    info["cuda_checked"] = True
    if ok:
        log.info("speech-to-text runs on the NVIDIA card")
    else:
        info.update(whisper_device="cpu", whisper_compute_type="int8", cuda_problem=why)
        log.warning(
            "an NVIDIA card was found but speech-to-text cannot run on it. Using the processor instead, which is slower. "
            "If it names a missing cublas or cudnn file, run setup.ps1 again with -Gpu to install NVIDIA's libraries (about 1 GB). "
            "What the trial said:\n%s", why,
        )
    write_json(path, info)
    return info.get("whisper_device", "cpu"), info.get("whisper_compute_type", "int8")


def encoder(cfg: Config) -> str:
    return detect(cfg)["encoder"] if cfg.render.encoder == "auto" else cfg.render.encoder


ENCODER_FAULT = __import__("re").compile(
    r"nvenc|qsv|\bamf\b|h264_|open(ing)? encoder|encoder (setup|initiali[sz]ation)|no capable devices|mfx|d3d11|dxva|cuda|nvidia|"
    r"hwaccel|hardware|device (creation|setup) failed|driver|incompatible client key|session", __import__("re").IGNORECASE)


def run_encode(cfg: Config, crf: int, preset: str, make_cmd, part: Path | None = None, **run_args) -> str:
    """Run one FFmpeg encode with this computer's video encoder; returns the encoder that made the file.

    ``make_cmd(encoder arguments)`` gives the whole command. The graphics card's encoder was tried once, long ago, and
    can fail later (a driver update, a game or a recorder using all its sessions, another card after docking): the
    video is then made with the processor instead, slower, instead of every clip failing. ``part`` is the unfinished
    file, removed if the encode fails."""
    from .tools import ToolError, run

    enc = encoder(cfg)
    try:
        try:
            run(make_cmd(encoder_args(enc, crf, preset)), **run_args)
            return enc
        except ToolError as e:
            # Only when the failure is the encoder's own. A missing logo, a full disk or a broken filter would fail the
            # same way on the processor, after a second wait and with advice about drivers that has nothing to do with it.
            if enc == "libx264" or "timed out after" in str(e) or not ENCODER_FAULT.search(str(e)):
                raise
            log.warning("the graphics card's video encoder (%s) failed, so this video is made with the processor instead (slower). "
                        "If this happens every time, close games and recording programs, or update the graphics driver. What it said: %s",
                        enc, str(e)[:300])
            run(make_cmd(encoder_args("libx264", crf, preset)), **run_args)
            return "libx264"
    except BaseException:
        if part is not None:
            try:
                Path(part).unlink(missing_ok=True)  # a half-made file is of no use to anyone
            except OSError:
                pass
        raise


def whisper_device(cfg: Config) -> tuple[str, str]:
    """(device, compute_type) for the speech model."""
    t = cfg.transcribe
    if t.device != "auto":
        return t.device, ("int8" if t.compute_type == "auto" else t.compute_type)
    info = detect(cfg)
    return info["whisper_device"], (info["whisper_compute_type"] if t.compute_type == "auto" else t.compute_type)


def encoder_args(name: str, crf: int, preset: str) -> list[str]:
    """FFmpeg video-encoder arguments giving similar quality on each encoder."""
    if name == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", str(crf + 1), "-b:v", "8M", "-maxrate", "12M", "-bufsize", "16M"]
    if name == "h264_qsv":
        return ["-c:v", "h264_qsv", "-preset", "medium", "-global_quality", str(crf + 2), "-maxrate", "12M", "-bufsize", "24M"]
    if name == "h264_amf":
        return ["-c:v", "h264_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", str(crf + 2), "-qp_p", str(crf + 2)]
    return ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-maxrate", "12M", "-bufsize", "24M"]
