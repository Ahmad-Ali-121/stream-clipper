"""The AI connections shown on the page: their state, the check of each, and the free local AI."""

from __future__ import annotations

import logging
import threading

log = logging.getLogger("clipper.app.control")  # the name these lines have always had in the log


class AiConnections:
    """The AI connections: which one answers, checking them, and setting up the free local AI.

    One part of ``Control`` (see ``panel.py``): ``self`` is the Control object."""

    def _ai_status(self) -> dict:
        from ...writing import llm

        cfg = self.cfg
        checks = llm.read_checks(cfg)
        ways = {b: {"name": name, "missing": llm.static_problem(cfg, b), **checks[b]} for b, name in llm.BACKENDS.items()}
        order = llm.candidates(cfg) if not llm.why_unavailable(cfg) else []
        if not self.ai_checking and not self.ai_checked and any(not w["missing"] and not w["fresh"] for w in ways.values()):
            self.start_ai_check()  # nothing recent is known about a connection that could work: find out, once
        return {"enabled": bool(cfg.llm.enabled), "backend": cfg.llm.backend, "backends": llm.CHOICES, "prefer": cfg.llm.prefer, "fallback": cfg.llm.fallback,
                "model": cfg.llm.model, "stream_model": cfg.ai.model, "models": list(llm.PRICES),
                "problem": llm.why_unavailable(cfg), "ways": ways, "using": order[0] if order else "", "note": checks["note"],
                "local": self._local_ai(),
                "checking": self.ai_checking}

    def _local_ai(self) -> dict:
        from ...writing import localai

        try:
            return localai.status(self.cfg)
        except Exception as e:  # never take the page down over an optional extra
            log.error("the free AI could not be looked at: %s", e, exc_info=True)
            return {"supported": False, "why": str(e), "installed": False, "running": False, "has_model": False, "ready": False, "model": self.cfg.llm.local_model}

    def start_local_ai(self) -> dict:
        """Set up the free AI on this computer (Ollama and its model), if this computer can run it."""
        from ...writing import localai

        ok, why = localai.supported(self.cfg)
        if not ok:
            raise ValueError(f"The free AI is not set up on this computer: {why}. Nothing was downloaded.")

        def work(say) -> None:
            localai.setup(self.reload(), say, step=say.step)

        return self._maintain("Free local AI setup", work)

    def start_ai_check(self) -> dict:
        """Really try each connection that is set up, in the background."""
        from ...writing import llm

        with self._lock:
            if self.ai_checking:
                return {"checking": True}
            self.ai_checking = self.ai_checked = True

        def work() -> None:
            try:
                cfg = self.reload()
                llm._remember(cfg, note="")
                for b in llm.BACKENDS:
                    if not llm.static_problem(cfg, b):
                        llm.check(cfg, b)
            except Exception:
                log.exception("the Claude connection check failed")
            finally:
                self.ai_checking = False

        threading.Thread(target=work, daemon=True, name="ai-check").start()
        return {"checking": True}
