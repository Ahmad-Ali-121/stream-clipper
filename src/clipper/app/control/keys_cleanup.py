"""Keys of paid services, and clearing disk space now."""

from __future__ import annotations

import logging

from .options import clean_options
from .settings import save_local

log = logging.getLogger("clipper.app.control")  # the name these lines have always had in the log


class KeysAndCleanup:
    """Keys of paid services pasted on the Settings page, and the buttons of the Disk space card.

    One part of ``Control`` (see ``panel.py``): ``self`` is the Control object."""

    def save_key(self, raw: dict) -> dict:
        """Keep the key of a paid service that the person pasted on the Settings page (or take it out, with an empty value).

        It goes into the .env file on this computer and nowhere else; it is never shown again, logged, or put in an answer."""
        import re as _re

        from ...config import KEY_NAMES, load_env, save_env_key

        name = str((raw or {}).get("name") or "")
        if name not in KEY_NAMES:
            raise ValueError("unknown service")
        value = str((raw or {}).get("value") or "").strip()
        if value and not _re.fullmatch(r"[A-Za-z0-9_.\-]{16,300}", value):
            raise ValueError("That does not look like a key: a key is one long word of letters, digits, dashes and underscores, without spaces. "
                             "Copy it again from the service's website and paste it whole.")
        load_env()  # so a key already in the file is known before it is replaced
        save_env_key(KEY_NAMES[name], value)
        log.info("the %s key was %s on the Settings page", name, "saved" if value else "removed")
        if name == "elevenlabs":
            self.voice_check = None  # what was known belonged to the old key
            if not value and self.cfg.voice.backend == "elevenlabs":
                save_local(clean_options({"voice_backend": "kokoro"}))  # no key, no ElevenLabs: back to the free voice
                self.reload()
        return self.status()

    def clean_now(self, raw: dict | None = None) -> dict:
        """The two buttons of the Disk space card: clear every rejected clip's downloads now, or empty the bin now."""
        from ...pipeline import all_works, auto_clean
        from ..bin import empty_old_bin

        if self.running() or self.finishing:
            raise ValueError("a job is running (finding moments or making videos). Wait for it to finish, then press again")
        cfg = self.reload()
        what = (raw or {}).get("what")
        if what == "bin":
            gone = empty_old_bin(all_works(cfg), cfg.cleanup.bin_days, everything=True)
            return {**self.status(), "cleaned": f"{gone} clip(s) removed from the bin for good."}
        if what == "rejected":
            got = auto_clean(cfg, everything_rejected=True)
            return {**self.status(), "cleaned": f"{got['files']} file(s) of rejected clips cleared, {got['mb']} MB freed."}
        raise ValueError("unknown clean-up")
