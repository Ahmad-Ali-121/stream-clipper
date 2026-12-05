"""The ``Control`` object behind the page's controls: its state, and the one answer the page asks for every few seconds.

What it can do is in the files beside this one, one per area; ``Control`` is put together from them.
"""

from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from pathlib import Path

from ...config import Config, load_config
from ...finding.signals import MODE_TEXT, parse_mode
from .ai import AiConnections
from .jobs import Jobs
from .keys_cleanup import KeysAndCleanup
from .options import CAPTION_PRESETS, LOOK_KEYS, campaigns
from .settings import SavingOptions
from .setup import SetupAndUpdate
from .videos import MakingVideos
from .voice import NarratorVoice
from .watching import Watching

log = logging.getLogger("clipper.app.control")  # the name these lines have always had in the log


class Control(SavingOptions, Watching, Jobs, MakingVideos, SetupAndUpdate, AiConnections, NarratorVoice, KeysAndCleanup):
    """State behind the panel: the watcher process and the last finish run."""

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.proc: subprocess.Popen | None = None
        self.log_path = cfg.data_dir / "watch.log"
        self._sweep_live_copies()  # left by a watcher that ended with a crash, a closed window or a power cut
        self.finish_lines: list[str] = []
        self.finishing = False
        self.finish_progress = {"done": 0, "total": 0, "now": ""}
        self.finish_stopping = ""  # "after" or "now" once Stop was pressed while videos are being made
        self.finish_stop = threading.Event()  # set by "Stop now": ends the video tool in the middle
        self.finish_left = 0  # how many approved clips the last run left unmade because it was stopped
        self.watch_problem = ""  # why the watcher is not running although nobody stopped it
        self.run_proc: subprocess.Popen | None = None  # "analyse a finished stream", the same as `clipper run URL`
        self.run_log_path = cfg.data_dir / "run.log"
        self.run_problem = ""
        self.redo_now: set[str] = set()  # the clips the running "try again" job is working on
        self.redo_waiting: list[str] = []  # clips whose Try again was pressed while another job ran: started when it ends
        self._redo_waiter = False
        self.maint = {"name": "", "running": False, "lines": []}  # the one maintenance job: full check, repair or update
        self.health_started = False
        self.update_asked = 0.0  # when GitHub was last asked for a newer version
        self.began = time.time()  # when this run of the program started
        self.voice_check: dict | None = None  # what ElevenLabs said the last time it was asked (Settings, Narrator voice)
        # Jobs started from the page say how far they are in this file (see progress.py); the page shows it as a percentage.
        self.progress_path = cfg.data_dir / "progress.json"
        self.finish_progress_path = cfg.data_dir / "progress-finish.json"
        os.environ["CLIPPER_PROGRESS"] = str(self.progress_path)
        self.exit_code = 0  # 42 asks the launcher to start the program again (after an update)
        self.shutdown = None  # set by the server: stops it so the program can exit
        self.ai_checking = False
        self.ai_checked = False  # an automatic check was already started in this session
        self.watch_seen = False
        self.run_seen = False  # a run was started from this page, so its log is worth showing
        self._lock = threading.Lock()

    def reload(self) -> Config:
        self.cfg = load_config()
        return self.cfg

    # ---- options ----

    def status(self) -> dict:
        from ...config import KEY_NAMES
        from ...finding import scoring
        from ...video import captions, fonts, frames, thumbs
        from .. import health as health_mod

        cfg = self.cfg
        self._notice_death()
        tail: list[str] = []
        if self.watch_seen and self.log_path.exists():  # a log left by an earlier session is not this session's news
            tail = self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
        return {
            "mode": parse_mode(cfg.watch.mode), "modes": MODE_TEXT, "channels": " ".join(cfg.watch.channels),
            "watch_autostart": cfg.watch.autostart, "live": self._live(),
            "ab_versions": cfg.render.ab_versions, "opening": cfg.render.opening,
            "thumbnail": cfg.render.thumbnail, "thumbnail_face": cfg.render.thumbnail_face, "thumbnail_avoid": cfg.render.thumbnail_avoid, "thumbnails": thumbs.MODES, "chatgpt": self._chatgpt(),
            "campaign": cfg.render.campaign, "campaigns": campaigns(),
            "youtube_captions": cfg.transcribe.youtube_captions,
            "speech_language": cfg.transcribe.language, "caption_script": cfg.captions.script, "text_language": cfg.llm.text_language,
            "caption_preset": cfg.captions.preset,
            "caption_now": {k: getattr(cfg.captions, k) for k in LOOK_KEYS}, "caption_profiles": self.caption_profiles(),
            "caption_animations": captions.ANIMATIONS,
            "moment_mix": cfg.moments.mix, "hook_seconds": cfg.render.hook_seconds,
            "frame": {**{k: getattr(cfg.render, k) for k in ("template", "card_bg", "card_color", "card_color2", "post_name", "post_handle")},
                      "card_image_name": Path(cfg.render.card_image).name if cfg.render.card_image else "",
                      "templates": frames.TEMPLATES,
                      "backgrounds": frames.CARD_BACKGROUNDS},
            "moment_mixes": list(scoring.MIXES),
            "brand": {**{k: getattr(cfg.brand, k) for k in ("logo", "logo_corner", "logo_size", "logo_opacity", "outro_text", "outro_seconds", "music", "music_volume",
                                                           "music_rise_s", "music_peak")},
                      "logo_name": Path(cfg.brand.logo).name if cfg.brand.logo else "", "music_name": Path(cfg.brand.music).name if cfg.brand.music else ""},
            "caption_presets": {k: {"label": v[0], **v[1]} for k, v in CAPTION_PRESETS.items()},
            "caption_position": {"margin_v": cfg.captions.margin_v, "offset_x": cfg.captions.offset_x},
            "fonts": [{"label": f["label"], "family": f["family"], "file": f["file"], "kind": f.get("kind", ""), "weight": int(f.get("weight") or 400)} for f in fonts.bundled()],
            "voice": self.voice_status(),
            "speech_model": cfg.transcribe.model, "speech_model_there": health_mod.speech_model_there(cfg),
            "keys": {name: bool(os.environ.get(env)) for name, env in KEY_NAMES.items()},
            "cleanup": {"rejected_days": cfg.cleanup.rejected_days, "finished_days": cfg.cleanup.finished_days, "bin_days": cfg.cleanup.bin_days},
            "finish_progress": self.finish_progress,
            "watching": self.watching(), "watch_log": tail, "watch_problem": self.watch_problem,
            "finishing": self.finishing, "finish_log": self.finish_lines[-200:], "finish_stopping": self.finish_stopping if self.finishing else "",
            "finish_stopped": bool(self.finish_stopping) and not self.finishing, "finish_left": self.finish_left,
            "running": self.running(), "run_log": self._run_tail(), "run_problem": self.run_problem, "redo_waiting": len(self.redo_waiting),
            "run_progress": self._progress(self.progress_path, self.running()),
            "finish_percent": self._progress(self.finish_progress_path, self.finishing),
            "ai": self._ai_status(),
            "health": (health := self._health_status()),
            "setup": self._setup_status(health["items"]),
        }

    def _chatgpt(self) -> dict:
        """Whether ChatGPT (Codex) can draw thumbnails here. Asked in the background, so the page never waits for it."""
        from ...video import thumbs

        # Asked once when the page opens; after that only while ChatGPT thumbnails are switched on (a press on a clip asks again itself).
        if thumbs._status["value"] is None or (self.cfg.render.thumbnail == "chatgpt" and time.time() - thumbs._status["at"] > 60):
            if not getattr(self, "_chatgpt_asking", False):
                self._chatgpt_asking = True

                def ask() -> None:
                    try:
                        thumbs.codex_status(fresh=True)
                    except Exception as e:  # shown as "not ready" with the reason, never a crash of the status check
                        log.error("asking Codex for its sign-in state failed: %s", e, exc_info=True)
                        thumbs._status.update(at=time.time(), value={"installed": False, "signed_in": False, "text": f"Codex could not be asked: {e}"})
                    finally:
                        self._chatgpt_asking = False

                threading.Thread(target=ask, daemon=True, name="codex-status").start()
        return thumbs._status["value"] or {"installed": False, "signed_in": False, "text": "Checking…", "checking": True}

    def _live(self) -> dict:
        """Who is live and how hot each chat is, as the watcher last wrote it; empty when nothing is being watched."""
        from ...streams.watch import LIVE_FILE
        from ...core.work import read_json

        if not self.watching():
            return {}
        data = read_json(self.cfg.data_dir / LIVE_FILE, {})
        return data.get("channels", {}) if time.time() - float(data.get("at") or 0) < 90 else {}
