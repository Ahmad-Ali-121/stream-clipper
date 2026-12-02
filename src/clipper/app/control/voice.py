"""The narrator voice: what the page shows about it, and the ElevenLabs check."""

from __future__ import annotations

import time

from .options import clean_options
from .settings import save_local


class NarratorVoice:
    """The narrator voice of explainer videos, and asking ElevenLabs whether its key works.

    One part of ``Control`` (see ``panel.py``): ``self`` is the Control object."""

    def voice_status(self) -> dict:
        """What the page shows about the narrator of explainer videos."""
        from ...video import tts

        v = self.cfg.voice
        language = str(v.language or "English").strip().capitalize()
        other = language in ("Hindi", "Urdu")   # these two are spoken by the model's Hindi voices
        return {"backend": v.backend, "kokoro_voice": v.kokoro_voice_hindi if other else v.kokoro_voice, "speed": v.speed, "eleven_voice": v.elevenlabs_voice_id,
                "eleven_model": v.elevenlabs_model, "key": bool(tts.elevenlabs_key()), "language": language, "languages": list(tts.NARRATOR_LANGUAGES),
                "english_only": v.elevenlabs_model in tts.ELEVEN_ENGLISH_ONLY,
                "kokoro_voices": [list(x) for x in (tts.KOKORO_HINDI_VOICES if other else tts.KOKORO_VOICES)], "check": getattr(self, "voice_check", None)}

    def check_voice(self, raw: dict | None = None) -> dict:
        """Ask ElevenLabs whether the key works (free). ``use`` also switches the narrator to ElevenLabs with its best
        model, when the key works: that is what "use ElevenLabs" on the page means."""
        from ...video import tts

        cfg = self.reload()
        got = tts.elevenlabs_check(cfg)
        got["at"] = time.strftime("%H:%M")
        self.voice_check = got
        if got.get("ok"):
            change = {}
            ids = [m["id"] for m in got.get("models", [])]
            if got.get("best_model") and cfg.voice.elevenlabs_model not in ids:
                change["voice_eleven_model"] = got["best_model"]  # the model in the settings is not one this account has
            voices = [v["id"] for v in got.get("voices", [])]
            if voices and cfg.voice.elevenlabs_voice_id not in voices:
                change["voice_eleven_voice"] = voices[0]
            if (raw or {}).get("use"):
                change["voice_backend"] = "elevenlabs"
                if got.get("best_model"):
                    change["voice_eleven_model"] = got["best_model"]  # the best sounding one this account has
            if change:
                save_local(clean_options(change))
                self.reload()
                if not (raw or {}).get("use"):
                    got["changed"] = "The model or voice in your settings is not in this account, so the best one it has was chosen."
        elif (raw or {}).get("use"):
            raise ValueError("ElevenLabs cannot be used yet. " + str(got.get("why") or ""))
        return self.status()
