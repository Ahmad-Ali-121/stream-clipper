"""The options the page can send: each one checked and shaped as a section of the settings file."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ...config import PROJECT_ROOT
from ...finding.signals import parse_mode


# Caption looks offered on the page: name -> (label, the caption settings it sets). Fonts are ones every Windows has.
CAPTION_PRESETS = {
    "bold": ("Bold white, yellow highlight", dict(font="Arial Black", font_size=88, text_color="FFFFFF", active_color="FFE600", outline=6, uppercase=True, max_words=3)),
    "impact": ("Impact, green highlight", dict(font="Impact", font_size=100, text_color="FFFFFF", active_color="3CFF6B", outline=7, uppercase=True, max_words=2)),
    "yellow": ("Big yellow, white highlight", dict(font="Arial Black", font_size=98, text_color="FFE600", active_color="FFFFFF", outline=8, uppercase=True, max_words=2)),
    "clean": ("Clean sentence case, blue highlight", dict(font="Segoe UI Black", font_size=76, text_color="FFFFFF", active_color="5CC8FF", outline=4, uppercase=False, max_words=4)),
}


LOOK_KEYS = ("font", "font_size", "text_color", "active_color", "outline", "uppercase", "max_words", "animation")  # what a caption profile holds


def clean_look(raw: dict) -> dict:
    """A caption look typed on the page, checked. Every problem is said in words a person can act on."""
    import re

    from ...video.captions import ANIMATIONS

    if not isinstance(raw, dict):
        raise ValueError("the caption style must be a set of values")
    out: dict[str, Any] = {}
    font = str(raw.get("font") or "").strip()
    if not font or len(font) > 60 or not re.fullmatch(r"[\w .\-]+", font):
        raise ValueError("give the name of a font installed on this computer, for example Arial Black")
    out["font"] = font
    for key, lo, hi, what in (("font_size", 40, 160, "the letter size"), ("outline", 0, 14, "the outline"), ("max_words", 1, 6, "the words on screen")):
        try:
            value = int(raw.get(key))
        except (TypeError, ValueError):
            raise ValueError(f"{what} must be a number from {lo} to {hi}") from None
        if not lo <= value <= hi:
            raise ValueError(f"{what} must be from {lo} to {hi}")
        out[key] = value
    for key, what in (("text_color", "the text colour"), ("active_color", "the highlight colour")):
        value = str(raw.get(key) or "").lstrip("#").upper()
        if not re.fullmatch(r"[0-9A-F]{6}", value):
            raise ValueError(f"{what} must be a colour like FFE600")
        out[key] = value
    out["uppercase"] = bool(raw.get("uppercase"))
    out["animation"] = raw.get("animation") if raw.get("animation") in ANIMATIONS else "highlight"
    return out


def clean_options(raw: dict) -> dict[str, dict[str, Any]]:
    """Validate options sent by the page and shape them as config sections. Unknown keys are an error."""
    out: dict[str, dict[str, Any]] = {}
    for key, value in raw.items():
        if key == "mode":
            out.setdefault("watch", {})["mode"] = parse_mode(str(value))
        elif key in ("ab_versions", "opening"):
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be on or off")
            out.setdefault("render", {})[key] = value
        elif key == "thumbnail":
            from ...video.thumbs import MODES

            if value not in MODES:
                raise ValueError(f"thumbnails must be one of: {', '.join(MODES)}")
            out.setdefault("render", {})["thumbnail"] = value
        elif key == "thumbnail_face":
            if not isinstance(value, bool):
                raise ValueError("the streamer's face in thumbnails must be on or off")
            out.setdefault("render", {})[key] = value
        elif key == "thumbnail_avoid":
            text = " ".join(str(value).split())
            if len(text) > 500:
                raise ValueError("the list of things you do not want in thumbnails is very long; keep it under 500 letters")
            out.setdefault("render", {})[key] = text
        elif key == "speech_language":
            if value not in ("en", "ur", "hi", "auto"):
                raise ValueError("the stream language must be en, ur, hi or auto")
            out.setdefault("transcribe", {})["language"] = value
        elif key == "youtube_captions":
            if value not in ("auto", "off"):
                raise ValueError("YouTube's captions must be auto or off")
            out.setdefault("transcribe", {})["youtube_captions"] = value
        elif key == "caption_script":
            if value not in ("native", "roman"):
                raise ValueError("captions must be native or roman")
            out.setdefault("captions", {})["script"] = value
        elif key == "text_language":
            from ...writing.llm import TEXT_LANGUAGES

            if value not in TEXT_LANGUAGES:
                raise ValueError(f"the text language must be one of: {', '.join(TEXT_LANGUAGES)}")
            out.setdefault("llm", {})["text_language"] = value
        elif key == "campaign":
            value = str(value or "")
            import re as _re

            if value and not _re.fullmatch(r"[\w-]{1,80}", value):
                raise ValueError("choose a campaign from the list")  # a name, never a path to some other file
            if value and not (PROJECT_ROOT / "briefs" / f"{value}.yaml").is_file():
                raise ValueError(f"there is no campaign file briefs/{value}.yaml")
            out.setdefault("render", {})["campaign"] = value
        elif key == "caption_preset":
            if value not in CAPTION_PRESETS:
                raise ValueError(f"unknown caption style {value!r}")
            out.setdefault("captions", {}).update(preset=value, **CAPTION_PRESETS[value][1])
        elif key == "caption_animation":
            from ...video.captions import ANIMATIONS

            if value not in ANIMATIONS:
                raise ValueError(f"the caption movement must be one of: {', '.join(ANIMATIONS)}")
            out.setdefault("captions", {})["animation"] = value
        elif key in ("cleanup_rejected_days", "cleanup_finished_days"):
            if value not in (0, 3, 7, 14, 30, 60):
                raise ValueError("choose one of the times in the list")
            out.setdefault("cleanup", {})[key[len("cleanup_"):]] = int(value)
        elif key == "speech_model":
            from ..health import SPEECH_SIZES

            if value not in SPEECH_SIZES:
                raise ValueError("choose Best or Fast")
            out.setdefault("transcribe", {})["model"] = value
        elif key == "caption_position":
            try:
                up = int(round(float((value or {}).get("margin_v"))))
                side = int(round(float((value or {}).get("offset_x") or 0)))
            except (TypeError, ValueError, AttributeError):
                raise ValueError("the caption position must be two numbers: how high, and how far left or right") from None
            # how high: pixels above the bottom edge of the 1920-high video; sideways: pixels from the middle
            out.setdefault("captions", {}).update(margin_v=min(1500, max(80, up)), offset_x=min(300, max(-300, side)))
        elif key == "voice_backend":
            if value not in ("kokoro", "elevenlabs"):
                raise ValueError("the narrator voice comes from this computer (kokoro) or from ElevenLabs")
            if value == "elevenlabs":
                from ...video.tts import elevenlabs_key

                if not elevenlabs_key():
                    raise ValueError("ElevenLabs cannot be chosen yet: no key is set. Paste your ElevenLabs key under Keys on the Settings page and press Save, "
                                     "then press Check ElevenLabs")
            out.setdefault("voice", {})["backend"] = value
        elif key == "voice_kokoro":
            from ...video.tts import KOKORO_HINDI_VOICES, KOKORO_VOICES

            if value in [v for v, _ in KOKORO_HINDI_VOICES]:
                out.setdefault("voice", {})["kokoro_voice_hindi"] = value     # the Hindi and Urdu narrator has its own voice, kept apart from the English one
            elif value in [v for v, _ in KOKORO_VOICES]:
                out.setdefault("voice", {})["kokoro_voice"] = value
            else:
                raise ValueError("that is not one of the voices on this computer")
        elif key == "voice_language":
            from ...video.tts import NARRATOR_LANGUAGES

            if value not in NARRATOR_LANGUAGES:
                raise ValueError("the narrator speaks English, Hindi or Urdu")
            out.setdefault("voice", {})["language"] = value
        elif key == "voice_speed":
            try:
                out.setdefault("voice", {})["speed"] = round(min(1.4, max(0.7, float(value))), 2)
            except (TypeError, ValueError):
                raise ValueError("the speaking speed must be a number between 0.7 and 1.4") from None
        elif key in ("voice_eleven_voice", "voice_eleven_model"):
            import re as _re

            if not _re.fullmatch(r"[A-Za-z0-9_.\-]{4,64}", str(value or "")):
                raise ValueError("choose one from the list (press Check ElevenLabs to fill it)")
            out.setdefault("voice", {})["elevenlabs_voice_id" if key == "voice_eleven_voice" else "elevenlabs_model"] = str(value)
        elif key == "caption_look":
            name = str((value or {}).get("name") or "custom").strip()[:40] or "custom"
            out.setdefault("captions", {}).update(preset=name, **clean_look(value))
        elif key.startswith("brand_"):
            field = key[len("brand_"):]
            b = out.setdefault("brand", {})
            if field in ("logo", "music"):
                path = str(value or "").strip()
                if path and not Path(path).is_file():
                    raise ValueError(f"that {field} file is not there: {path}")
                b[field] = path
            elif field == "logo_corner":
                if value not in ("top-left", "top-right", "bottom-left", "bottom-right"):
                    raise ValueError("the logo corner must be top-left, top-right, bottom-left or bottom-right")
                b[field] = value
            elif field in ("logo_size", "logo_opacity", "music_volume", "outro_seconds", "music_rise_s", "music_peak"):
                lo, hi = {"logo_size": (0.05, 0.5), "logo_opacity": (0.1, 1.0), "music_volume": (0.0, 0.5), "outro_seconds": (2.0, 10.0),
                          "music_rise_s": (0.0, 20.0), "music_peak": (0.05, 0.8)}[field]
                try:
                    number = float(value)
                except (TypeError, ValueError):
                    raise ValueError(f"{field.replace('_', ' ')} must be a number") from None
                b[field] = round(min(hi, max(lo, number)), 3)
            elif field == "outro_text":
                b[field] = " ".join(str(value or "").split())[:60]
            else:
                raise ValueError(f"unknown branding option: {key}")
        elif key == "llm_backend":
            from ...writing.llm import CHOICES

            if value not in CHOICES:
                raise ValueError(f"the AI connection must be one of: {', '.join(CHOICES)}")
            out.setdefault("llm", {})["backend"] = value
        elif key == "llm_prefer":
            from ...writing.llm import BACKENDS

            if value not in BACKENDS:
                raise ValueError(f"the preferred connection must be one of: {', '.join(BACKENDS)}")
            out.setdefault("llm", {})["prefer"] = value
        elif key == "auto_update":
            if not isinstance(value, bool):
                raise ValueError("Update by itself must be on or off")
            out.setdefault("update", {})["auto"] = value
        elif key == "llm_enabled":
            if not isinstance(value, bool):
                raise ValueError("Use AI for titles and ratings must be on or off")
            out.setdefault("llm", {})["enabled"] = value
        elif key == "llm_fallback":
            if not isinstance(value, bool):
                raise ValueError("llm_fallback must be on or off")
            out.setdefault("llm", {})["fallback"] = value
        elif key in ("llm_model", "ai_model"):
            from ...writing.llm import PRICES

            if value not in PRICES:
                raise ValueError(f"unknown model {value!r}; choose one of: {', '.join(PRICES)}")
            out.setdefault("llm" if key == "llm_model" else "ai", {})["model"] = value
        elif key == "moment_mix":
            from ...finding.scoring import MIXES

            if value not in MIXES:
                raise ValueError(f"the moment mix must be one of: {', '.join(MIXES)}")
            out.setdefault("moments", {})["mix"] = value
        elif key == "hook_seconds":
            try:
                seconds = float(value)
            except (TypeError, ValueError):
                raise ValueError("the opening text's time must be a number of seconds") from None
            if not 2 <= seconds <= 60:
                raise ValueError("the opening text can stay from 2 to 60 seconds")
            out.setdefault("render", {})["hook_seconds"] = seconds
        elif key in ("template", "card_bg", "card_color", "card_color2", "card_image", "post_name", "post_handle"):
            from ...video.frames import CARD_BACKGROUNDS, TEMPLATES

            r = out.setdefault("render", {})
            if key == "template":
                if value not in TEMPLATES:
                    raise ValueError(f"the template must be one of: {', '.join(TEMPLATES)}")
                r[key] = value
            elif key == "card_bg":
                if value not in CARD_BACKGROUNDS:
                    raise ValueError(f"the card background must be one of: {', '.join(CARD_BACKGROUNDS)}")
                r[key] = value
            elif key in ("card_color", "card_color2"):
                colour = str(value or "").lstrip("#").upper()
                if len(colour) != 6 or any(ch not in "0123456789ABCDEF" for ch in colour):
                    raise ValueError("a colour must look like 151225")
                r[key] = colour
            elif key == "card_image":
                path = str(value or "").strip()
                if path and not Path(path).is_file():
                    raise ValueError(f"that image file is not there: {path}")
                r[key] = path
            else:
                r[key] = " ".join(str(value or "").split())[:40]
        elif key == "watch_autostart":
            if not isinstance(value, bool):
                raise ValueError("watch_autostart must be on or off")
            out.setdefault("watch", {})["autostart"] = value
        elif key == "channels":
            from ...streams.watch import channel_name

            names = [channel_name(c) for c in str(value).replace(",", " ").split()]
            out.setdefault("watch", {})["channels"] = names
        else:
            raise ValueError(f"unknown option: {key}")
    return out


def campaigns() -> list[dict]:
    """The campaign rule files in briefs/, each with a short plain summary of its rules; a broken file says why."""
    from ...posting.brief import load_brief

    out = []
    for f in sorted((PROJECT_ROOT / "briefs").glob("*.yaml")):
        try:
            b = load_brief(f)
            rules = [f"{b.min_duration_s:g} to {b.max_duration_s:g} s" if b.max_duration_s else (f"at least {b.min_duration_s:g} s" if b.min_duration_s else "")]
            rules += [f"needs {' '.join(b.required_tags)}"] if b.required_tags else []
            rules += ["on-screen ad label"] if b.require_disclosure_overlay else []
            rules += [("1 thing to check yourself" if len(b.manual_checks) == 1 else f"{len(b.manual_checks)} things to check yourself")] if b.manual_checks else []
            out.append({"id": f.stem, "name": b.name, "rules": "; ".join(r for r in rules if r), "problem": ""})
        except Exception as e:
            out.append({"id": f.stem, "name": f.stem, "rules": "", "problem": str(e)})
    return out
