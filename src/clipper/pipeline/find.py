"""Finding the moments of a stream: chat, sound, picture, what is said and AI reading, then one clip folder per moment."""

from __future__ import annotations

import logging
import time
from dataclasses import replace
from pathlib import Path

from ..config import Config
from ..core import progress
from ..core.work import clip_dir, clip_dirs, clip_id, read_json, write_json
from ..finding.moments import find_moments, format_time
from ..streams.chat import load_chat
from ..streams.fetch import NoChatError, fetch_chat, fetch_meta
from .common import PipelineError, open_work

log = logging.getLogger("clipper.pipeline")  # one name in the log for every stage, as before the stages had files of their own


def stage_find(
    url: str,
    cfg: Config,
    top: int | None = None,
    mode: str | None = None,
    refresh_chat: bool = False,
    signals: str | None = None,
    ai: bool = False,
) -> tuple[Path, list[dict]]:
    """Download metadata and chat, score moments, and create a clip folder per moment.

    ``signals`` (chat, audio, video, all) also measures the stream's sound and/or picture and adds moments chat missed.
    """
    source, work = open_work(url, cfg)
    t0 = time.monotonic()
    no_chat = False
    # Details saved while the stream was live say "live" for ever. Ask again: it may have ended since.
    if (read_json(work / "meta.json", {}) or {}).get("is_live"):
        (work / "meta.json").unlink(missing_ok=True)
    meta = fetch_meta(source, work, cfg)
    chat_file = work / "chat.json"
    if not meta.get("is_live") and chat_file.exists() and chat_file.read_text(encoding="utf-8", errors="replace").lstrip().startswith('{"t"'):
        # This chat was collected by the live watcher, so it only covers the part that was watched.
        # The stream has ended: put it aside and download the whole chat replay.
        chat_file.replace(work / "chat.watched.json")
        log.info("the stream has ended; downloading its whole chat instead of the part collected while watching")
    if source.platform == "local":
        from ..finding.signals import MODES as _MODES, parse_mode as _parse_mode

        if not ai and not any(_MODES[_parse_mode(signals or cfg.moments.signals)]):
            raise PipelineError("a video file has no chat to find moments from. Choose sound, picture or AI reading, "
                                "or use \"Pick the part myself\" under New clips to choose the range yourself")
        messages = []
    else:
        progress.stage("chat")
        try:
            chat_path = fetch_chat(source, work, cfg, refresh=refresh_chat)
            messages = load_chat(chat_path)
            if not messages:
                raise PipelineError("the chat log is empty; nothing to score")
        except (NoChatError, PipelineError) as e:
            # A YouTube upload (not a stream) has no chat. Its words are free to read, so moments can still be
            # found from what is said, and from sound, picture or AI reading when those were chosen.
            from ..streams import ytcaptions
            from ..finding.signals import MODES as _MODES, parse_mode as _parse_mode

            if source.platform == "kick":
                # An old Kick video can have lost its chat. Sound, picture and AI reading still work on it.
                if not ai and not any(_MODES[_parse_mode(signals or cfg.moments.signals)]):
                    raise PipelineError(f"{e}. Choose sound, picture or AI reading to find its moments, "
                                        "or use \"Pick the part myself\" under New clips to choose the range yourself") from e
                log.warning("%s. Moments are found from what you chose instead.", e)
                messages = []
            elif source.platform == "youtube" and not meta.get("is_live") and ytcaptions.video_words(source.url, work, cfg):
                log.warning("%s Moments are found from what is said instead%s.", e,
                            ", plus what you chose" if ai or (signals or cfg.moments.signals) not in ("chat", "A") else "")
                messages, no_chat = [], True
            elif ai or any(_MODES[_parse_mode(signals or cfg.moments.signals)]):
                # No chat to count (an empty one, or a video that never had any), but the person chose sound, picture
                # or AI reading: those do not need chat.
                log.warning("%s. Moments are found from what you chose instead.", e)
                messages = []
            else:
                raise
    overrides = {k: v for k, v in (("top", top), ("mode", mode)) if v is not None}
    settings = replace(cfg.moments, **overrides)
    settings.validate()
    # A stream that is still live reports a stale length, which would cut clips short; ignore it then.
    live = refresh_chat or meta.get("is_live")
    moments = find_moments(messages, settings, duration_s=None if live else meta.get("duration_s")) if messages else []
    log.info(
        "%s: %d chat messages over %s, %d moments, %.0fs",
        meta.get("channel") or source.key, len(messages), format_time(messages[-1].t if messages else 0), len(moments), time.monotonic() - t0,
    )
    found = [dict(m.to_dict(), trigger="chat") for m in moments]
    from ..finding.signals import MODES, add_signal_moments, measure_vod, parse_mode, signal_peaks

    audio, video = MODES[parse_mode(signals or cfg.moments.signals)]
    if audio or video:
        if live:
            log.warning("this stream is still live, so its sound and picture are not measured here; use watch for that")
        else:
            progress.stage("measure")
            path = measure_vod(source.url, work, cfg, audio, video)
            peaks = signal_peaks(path, cfg, since_s=settings.skip_start_s)
            peaks = {k: v for k, v in peaks.items() if (k == "audio" and audio) or (k == "video" and video)}
            extra = max(2, settings.top // 2)
            found = add_signal_moments(found, peaks, extra)
            agree = sum(1 for m in found if "+" in m["trigger"])
            log.info("sound and picture: %d unusual moment(s); %d agree with chat, %d added that chat missed (at most %d)",
                     sum(len(v) for v in peaks.values()), agree, sum(1 for m in found if not m["trigger"].startswith("chat")), extra)
    if source.platform == "youtube" and not live:
        # What is said costs nothing to read when YouTube has the captions: moments where exclamations pile up.
        from ..finding import said
        from ..streams import ytcaptions

        spoken = ytcaptions.video_words(source.url, work, cfg)
        if spoken:
            shouts = said.peaks(spoken, since_s=settings.skip_start_s)
            before = sum(1 for m in found if not m["trigger"].startswith("chat"))
            # With chat, words add a few moments chat missed. Without chat they are the main way: up to the number asked for.
            found = add_signal_moments(found, {"said": shouts}, (settings.top if no_chat else max(2, settings.top // 2)) + before)
            log.info("what is said: %d moment(s) with excited words; %d agree with ones already found, %d added",
                     len(shouts), sum(1 for m in found if "said" in m["trigger"] and m["trigger"] != "said"),
                     sum(1 for m in found if m["trigger"] == "said"))
    if ai:
        if live:
            log.warning("this stream is still live, so AI does not read it here; run it again when the stream has ended")
        else:
            from ..finding.streamread import add_ai_moments, ai_moments

            progress.stage("read")
            picks = ai_moments(source.url, work, meta, cfg, settings.top)
            before = len(found)
            found = add_ai_moments(found, picks)
            log.info("AI picked %d moment(s) from the speech: %d agree with ones already found, %d are new",
                     len(picks), len(picks) - (len(found) - before), len(found) - before)
    if no_chat and not found:
        raise PipelineError("this video has no chat, and no moment stood out in what is said. Run it again with sound, picture or "
                            "\"Let AI read the whole stream\", or pick the part yourself under New clips: Pick the part myself, or Search what was said")
    write_json(work / "moments.json", found)

    # Clips already reviewed keep their folder and status; ranks of the rest are refreshed.
    for d in clip_dirs(work):
        state = read_json(d / "clip.json", {})
        if state.get("status") == "candidate":
            state["rank"] = 999
            write_json(d / "clip.json", state)
    out: list[dict] = []
    for m in found:
        d = clip_dir(work, clip_id(m["peak_s"]))
        state = read_json(d / "clip.json", {})
        state.update(
            {
                "id": d.name,
                "rank": m["rank"],
                "score": m["score"],
                "activity": m["activity"],
                "messages": m["messages"],
                "trigger": m["trigger"],
                "signals": m.get("signals", {}),
                "ai_pick": m.get("ai_pick", ""),
                "ai_strength": m.get("ai_strength"),
                "peak_s": m["peak_s"],
                "start_s": m["start_s"],
                "end_s": m["end_s"],
                "vod_url": source.url,
                "platform": source.platform,
                "channel": meta.get("channel", ""),
                "channel_handle": meta.get("channel_id", "") if source.platform in ("youtube", "kick") else "",
                # Campaign briefs name the channel, and a Twitch VOD URL does not contain it.
                "source_url": meta.get("channel_url") or source.url,
                "stream_title": meta.get("title", ""),
            }
        )
        state.setdefault("status", "candidate")
        state.setdefault("made_at", time.strftime("%Y-%m-%d %H:%M:%S"))
        write_json(d / "clip.json", state)
        out.append(state)
    return work, out
