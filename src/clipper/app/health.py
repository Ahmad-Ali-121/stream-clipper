"""Is this computer ready? One list of checks, each with a plain verdict and the exact fix.

Quick checks look at what is on disk and cost nothing, so the page can ask often.
The full check also really loads the speech model (in a separate process, so a crash is caught)
and asks GitHub whether a newer version exists; its answers are kept in <data_dir>/health.json.

Each check is {"id", "name", "state", "detail", "fix"} where state is:
  "ok"    fine
  "warn"  works, but worth knowing (an optional part is missing, disk is getting full)
  "bad"   something will fail until this is fixed
  "todo"  not checked yet (needs the full check)
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from pathlib import Path

from ..config import PROJECT_ROOT, Config
from ..core.work import free_gb, read_json, write_json

log = logging.getLogger(__name__)

RERUN_SETUP = "Press Repair below. It downloads what is missing (it is the setup step, run again)."


def _item(id_: str, name: str, state: str, detail: str = "", fix: str = "") -> dict:
    return {"id": id_, "name": name, "state": state, "detail": detail, "fix": fix if state in ("bad", "warn", "todo") else ""}


def _git(*args: str, timeout: float = 60) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(PROJECT_ROOT), capture_output=True, text=True, errors="replace",
                          stdin=subprocess.DEVNULL, timeout=timeout)


def update_state(fetch: bool = False) -> dict:
    """Whether a newer version is on GitHub: {"can": bool, "behind": int, "why": str}.

    Only a plain fast-forward from the ``origin`` remote counts. A copy with its own changes or
    no such remote (a developer's copy) is left alone and says why.
    """
    try:
        if _git("rev-parse", "--is-inside-work-tree").returncode != 0:
            return {"can": False, "behind": 0, "why": "this copy of the program cannot update itself: it was copied by hand, not put there by the installer. To get new versions, install it with the installer"}
        if _git("remote", "get-url", "origin").returncode != 0:
            return {"can": False, "behind": 0, "why": "this copy does not update itself: it is the copy the program is developed in, with no address to fetch new versions from"}
        if fetch and (f := _git("fetch", "origin", "--quiet", timeout=120)).returncode != 0:
            return {"can": False, "behind": 0, "unreachable": True, "why": f"GitHub could not be reached ({f.stderr.strip()[-200:] or 'no reason given'})"}
        target = "origin/main"
        if _git("rev-parse", "--verify", "--quiet", target).returncode != 0:
            return {"can": False, "behind": 0, "why": "no version from GitHub is known yet; run the full check"}
        behind = int(_git("rev-list", "--count", f"HEAD..{target}").stdout.strip() or 0)
        if behind == 0:
            return {"can": False, "behind": 0, "why": ""}
        if _git("merge-base", "--is-ancestor", "HEAD", target).returncode != 0:
            return {"can": False, "behind": behind, "why": "this copy and GitHub have gone separate ways. In a terminal in this folder run:  "
                                                         "git fetch origin   then   git reset --hard origin/main"}
        if _git("status", "--porcelain", "--untracked-files=no").stdout.strip():
            return {"can": False, "behind": behind, "why": "files of the program were changed on this computer; undo those changes before updating"}
        return {"can": True, "behind": behind, "why": ""}
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return {"can": False, "behind": 0, "why": f"git could not be used ({e})"}


def check_update(cfg: Config) -> dict:
    """Ask GitHub for the newest version (a few seconds, nothing else is checked) and remember the answer."""
    path = cfg.data_dir / "health.json"
    state = update_state(fetch=True)
    saved = read_json(path, {}) or {}
    if state.get("unreachable") and (saved.get("update") or {}).get("behind"):
        return saved["update"]  # no internet this time: what was learned last time (a newer version exists) still stands
    saved["update"], saved["update_at"] = state, time.time()
    write_json(path, saved)
    return state


def after_update(cfg: Config) -> None:
    """Right after an update: note that this copy is now the newest (so the "new version" line goes away), and mark the full
    check as due, so that the program that comes back tries the speech model by itself, in the background, as it does once a day.
    Nothing slow happens here: the restart, and a watch waiting for it, must not wait for a model to load."""
    path = cfg.data_dir / "health.json"
    saved = read_json(path, {}) or {}
    saved["update"], saved["update_at"] = update_state(fetch=False), time.time()
    saved["checked_at"] = 0
    write_json(path, saved)


def quick_checks(cfg: Config) -> list[dict]:
    from ..core import hw
    from ..writing import llm
    from ..core.tools import TWITCHDOWNLOADER_MIN, ToolError, find_tool, tool_version

    out: list[dict] = []
    for tool, what in (("ffmpeg", "FFmpeg (cuts and makes the videos)"), ("TwitchDownloaderCLI", "TwitchDownloader (downloads the chat and the parts of a stream that become clips)")):
        try:
            path = find_tool(tool, cfg.data_dir)
        except ToolError:
            out.append(_item(tool, what, "bad", f"not found in {cfg.data_dir / 'tools'}", RERUN_SETUP))
            continue
        have = tool_version(path) if tool == "TwitchDownloaderCLI" else None
        if have is not None and have < TWITCHDOWNLOADER_MIN:
            need = ".".join(map(str, TWITCHDOWNLOADER_MIN))
            out.append(_item(tool, what, "bad", f"version {'.'.join(map(str, have))} is on this computer. Twitch has refused every version before {need} since 1 December 2026: "
                             "with this one no Twitch clip and no Twitch chat can be downloaded (it answers Invalid VOD for every recording). YouTube and Kick are not affected.",
                             f"Stop watching first, then press Repair below. It fetches version {need} (about 40 MB) and puts it in place of the old one. "
                             "After that, press Try again on the clips that could not be made."))
        else:
            out.append(_item(tool, what, "ok", path + (f" (version {'.'.join(map(str, have))})" if have else "")))
    models = cfg.data_dir / "models"
    face = models / "face_detection_yunet_2023mar.onnx"
    out.append(_item("face", "Face detection model (finds the streamer's face for the picture)", "ok" if face.exists() else "bad",
                     "" if face.exists() else f"missing from {models}", RERUN_SETUP))
    voice = [models / "kokoro" / n for n in ("voices-v1.0.bin", "kokoro-v1.0.int8.onnx")]
    out.append(_item("voice", "Narrator voice (explainer videos)", "ok" if all(v.exists() for v in voice) else "warn",
                     "" if all(v.exists() for v in voice) else "missing; only the explainer and top-moments videos need it", RERUN_SETUP))
    problem = hw.runtime_problem()
    v = hw.vc_runtime_version()
    out.append(_item("runtime", "Windows C++ runtime (captions need it)", "bad" if problem else "ok",
                     problem or (".".join(map(str, v)) if v else ""),
                     "Press Repair below: it fetches Microsoft's own installer, and Windows asks you to allow it, once (press Yes). "
                     "Or install it yourself from https://aka.ms/vs/17/release/vc_redist.x64.exe and restart the computer."))
    try:
        gb = free_gb(cfg.data_dir)
        state = "bad" if gb < 2 else ("warn" if gb < 8 else "ok")
        out.append(_item("disk", "Free disk space for clips", state, f"{gb:.0f} GB free on {Path(cfg.data_dir).anchor}",
                         "In My clips, open the Rejected list and press 'Delete all rejected'. Or delete old folders inside the 'work' folder of the data folder."))
    except OSError as e:
        out.append(_item("disk", "Free disk space for clips", "bad", f"the data folder {cfg.data_dir} cannot be read ({e})",
                         "Check that the drive is connected, then press Run the full check. If your clips folder was moved for good, run the installer again and choose the new folder."))
    saved = read_json(cfg.data_dir / "health.json", {}) or {}
    speech = saved.get("speech") or {}
    if cfg.transcribe.backend == "local" and speech.get("ok") is not None and not speech_model_there(cfg):
        # another speech model was chosen since the last try (best or fast, on the Settings page): what is known is about the other one
        size = SPEECH_SIZES.get(str(cfg.transcribe.model), "its size depends on the model")
        out.append(_item("speech", "Captions (turning speech into text really works)", "todo", f"the speech model chosen now ({cfg.transcribe.model}) is not on this computer yet",
                         f"Open Set up, go to the Captions step and press 'Download and try it' ({size})."))
    elif speech.get("ok") is True:
        out.append(_item("speech", "Captions (turning speech into text really works)", "ok", speech.get("detail", "")))
    elif speech.get("ok") is False:
        out.append(_item("speech", "Captions (turning speech into text really works)", "bad", speech.get("detail", ""),
                         "Fix the red items above first, then press 'Run the full check'. If it still fails, press 'Find out why captions fail' below: it tries the speech model "
                         "several ways and writes a report to copy when you ask for help."))
    else:
        out.append(_item("speech", "Captions (turning speech into text really works)", "todo", "not tried yet on this computer",
                         f"Press 'Run the full check'. The first time it downloads the speech model ({SPEECH_SIZES.get(str(cfg.transcribe.model), 'about 1.6 GB')})."))
    hwinfo = read_json(cfg.data_dir / "hardware.json", {}) or {}
    if hwinfo:
        speech_on = "the NVIDIA card" if hwinfo.get("whisper_device") == "cuda" else "the processor"
        out.append(_item("hardware", "Graphics and speed", "ok", f"videos are made by {ENCODER_NAMES.get(str(hwinfo.get('encoder')), str(hwinfo.get('encoder')))}; speech is turned into text by {speech_on}"
                         + (f" (card not usable: {str(hwinfo['cuda_problem']).splitlines()[0][:120]})" if hwinfo.get("cuda_problem") else "")))
    ai_problem = llm.why_unavailable(cfg)
    checks = llm.read_checks(cfg)
    works = [llm.BACKENDS[b] for b in llm.BACKENDS if checks[b]["ok"] is True]
    if ai_problem:
        if not cfg.llm.enabled:
            # switched off by choice: not a fault and not a note, and the advice about signing in would not turn it on
            out.append(_item("ai", "Claude (optional: writes text, reads streams)", "ok", "switched off by you. The switch Use AI for titles and ratings, on this page, turns it on."))
        else:
            out.append(_item("ai", "Claude (optional: writes text, reads streams)", "warn", ai_problem,
                             "Optional. Either sign in to Claude on the Set up page, or paste a paid Claude key (API key) under Keys on the Settings page."))
    elif works:
        out.append(_item("ai", "Claude (optional: writes text, reads streams)", "ok", "works: " + " and ".join(works)))
    else:
        broken = "; ".join(f"{llm.BACKENDS[b]}: {checks[b]['problem']}" for b in llm.BACKENDS if checks[b]["ok"] is False)
        out.append(_item("ai", "Claude (optional: writes text, reads streams)", "warn" if broken else "todo",
                         broken or "set up, not tried yet", "Open Settings and press 'Check again' under AI."))
    from ..writing import localai

    la = localai.status(cfg)
    if la["ready"]:
        out.append(_item("localai", "Free AI on this computer (optional: writes clip text without Claude)", "ok", f"ready ({la['model']}); used when Claude cannot be reached"))
    elif not la["supported"]:
        out.append(_item("localai", "Free AI on this computer (optional: writes clip text without Claude)", "ok", f"not used here: {la['why']}. Nothing is downloaded for it."))
    else:
        out.append(_item("localai", "Free AI on this computer (optional: writes clip text without Claude)", "ok" if works else "todo",
                         "this computer can run it; it is not set up" + (" (not needed while Claude works)" if works else ""),
                         "" if works else "Open Settings and press 'Set up the free AI' under AI (about 3 GB)."))
    upd = saved.get("update") or {}
    if upd.get("behind"):
        out.append(_item("update", "Program version", "warn", f"a newer version is available ({upd['behind']} change(s) behind)" + (f". {upd['why']}" if upd.get("why") else ""),
                         "Press Update below." if upd.get("can") else upd.get("why", "")))
    elif upd:
        out.append(_item("update", "Program version", "ok", upd.get("why") or "up to date"))
    else:
        out.append(_item("update", "Program version", "todo", "not compared with GitHub yet", "The program compares it automatically within a minute of starting."))
    return out


def summary(items: list[dict]) -> dict:
    bad = sum(1 for i in items if i["state"] == "bad")
    warn = sum(1 for i in items if i["state"] == "warn")
    todo = sum(1 for i in items if i["state"] == "todo")
    text = (f"{bad} thing(s) to fix" if bad else ("Not fully checked yet" if todo else ("Ready, with notes" if warn else "Everything is ready")))
    return {"bad": bad, "warn": warn, "todo": todo, "text": text}


# The part of the computer that makes the videos, in words a person knows (the names FFmpeg uses mean nothing to most people).
ENCODER_NAMES = {"h264_nvenc": "the NVIDIA graphics card (fast)", "h264_qsv": "the Intel graphics chip (fast)", "h264_amf": "the AMD graphics chip (fast)",
                 "libx264": "the processor (works on every computer, slower)"}
# The two speech models offered on the page, and what each download weighs.
SPEECH_SIZES = {"large-v3-turbo": "about 1.6 GB", "small": "about 0.5 GB"}
ASK_FIRST = "CLIPPER_ASK_FIRST"  # set by the page's program (clipper review) for itself and every job it starts
NEED_CAPTIONS = ("Captions are not set up on this computer yet. The speech model (the part that turns speech into text, about 1.6 GB, or 0.5 GB for the fast one) has not been downloaded, and a download "
                 "that size never starts until you press the button for it. Open Set up in the menu, go to the Captions step and press "
                 "'Download and try it'. Then start this again. Nothing was started.")


def captions_blocked(cfg: Config, name: str | None = None) -> str:
    """Why a job started from the page must not load the speech model now ("" when it may).

    Loading a model that is not on the computer downloads it. From a terminal that is said loudly and done; from the
    page, where the person only pressed "Find the best moments", it is refused and they are sent to the Set up page."""
    if not os.environ.get(ASK_FIRST) or cfg.transcribe.backend != "local" or speech_model_there(cfg, name):
        return ""
    return NEED_CAPTIONS


def model_repos(name: str) -> set[str]:
    """The repository names (lower case) the speech library downloads a model from, for a name as written in the settings.

    Its folder under models/ is "models--<owner>--<repository>". Matching the whole repository name matters: "large-v3"
    must not be taken for there because "faster-distil-whisper-large-v3" is, and "distil-large-v3" (kept as
    "faster-distil-whisper-large-v3") must not be called missing because the folder does not end in that name.
    """
    n = str(name).replace("\\", "/").strip().lower()
    if "/" in n:  # owner/repository, written out
        return {n.split("/")[-1]}
    n = {"large": "large-v3", "turbo": "large-v3-turbo"}.get(n, n)
    if n.startswith("distil-"):
        return {"faster-distil-whisper-" + n[len("distil-"):], n + "-ct2"}
    return {"faster-whisper-" + n}


def speech_model_there(cfg: Config, name: str | None = None) -> bool:
    """Whether the speech model is on this computer already. Loading it when it is not downloads it (about 1.6 GB
    for the default one), and a download that size is only started by the person's own press."""
    name = str(name or cfg.transcribe.model)
    try:
        if Path(name).exists():
            return True
        wanted = model_repos(name)
        return any(d.name.lower().split("--")[-1] in wanted and any(d.glob("snapshots/*/model.bin")) for d in (cfg.data_dir / "models").glob("models--*"))
    except OSError:
        return False


def full_check(cfg: Config, step=None, speech: bool = True) -> None:
    """The slow part: really load the speech model, and ask GitHub for the newest version. Results go to health.json.

    With ``speech`` false the model is left alone (it is not on this computer and nobody pressed to fetch it)."""
    from ..core import hw

    path = cfg.data_dir / "health.json"
    saved = read_json(path, {}) or {}
    hw.detect(cfg)  # fills hardware.json on a computer that never ran it
    ok = None
    if speech:
        device, compute_type = hw.whisper_device(cfg)
        models = cfg.data_dir / "models"
        models.mkdir(parents=True, exist_ok=True)
        if device == "cuda" and cfg.transcribe.device == "auto":
            device, compute_type = hw.confirm_cuda(cfg, cfg.transcribe.model, compute_type, str(models))
        log.info("full check: loading the speech model (%s, %s) in a separate process", device, compute_type)
        ok, why = hw.trial_load(cfg.transcribe.model, device, compute_type, str(models))
        saved["speech"] = {"ok": ok, "at": time.time(),
                           "detail": f"works: speech is turned into text by {'the NVIDIA graphics card (fast)' if device == 'cuda' else 'the processor of this computer'}" if ok else why.splitlines()[0][:400]}
    else:
        log.info("full check: the speech model is not on this computer yet, so it was not loaded (the Captions step of Set up downloads it)")
    if step:
        step("asking GitHub for the newest version")
    saved["update"] = update_state(fetch=True)
    saved["checked_at"] = time.time()
    saved["python"] = sys.version.split()[0]
    write_json(path, saved)
    log.info("full check done: speech %s; update %s", "not tried" if ok is None else "works" if ok else "FAILS", saved["update"])
