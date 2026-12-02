"""What the page asks about clips: the list, and everything done to one clip from its card."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from ...core.work import clip_dirs, read_json, remove, write_json
from ..bin import ClipInUse, bin_clip, delete_clip, empty_old_bin, in_bin, restore_clip
from ..clips import all_states, clip_view, current_brief, list_clips, videos_made, wave_peaks
from ..edits import RENDERS, apply_edit, save_words, set_framing

log = logging.getLogger("clipper.app.review")  # the name these lines have always had in the log

_bin_looked = 0.0


class ClipRoutes:
    """The clip branches of the review page's request handler (see ``review.serve``).

    Each method is one branch of ``do_GET`` or ``do_POST``, moved here as it was. ``self`` is the request handler;
    what the branch needs of the running page (settings, controls, the videos by name) is handed to it."""

    def get_clips(self, cfg, control, by_name, broken_said):
        """GET /api/clips: every clip as the page draws it."""
        from ...finding import scoring

        global _bin_looked
        if cfg is not None and time.time() - _bin_looked > 600:  # every ten minutes: clips whose days in the bin are over leave for good
            _bin_looked = time.time()
            empty_old_bin(list(by_name.values()), (control.cfg if control else cfg).cleanup.bin_days)

        use_cfg = control.cfg if control else cfg
        weights = scoring.mixed(scoring.load_weights(cfg.data_dir), use_cfg.moments.mix) if cfg is not None else None
        brief = current_brief(control.cfg if control else cfg)
        views = []
        for d in list_clips(list(by_name.values()), weights):
            fault = None
            for attempt in range(3):
                try:
                    views.append(clip_view(d, weights, brief, control.cfg if control else cfg))
                    broken_said.discard(str(d))  # it reads again: a later fault on it is said anew
                    fault = None
                    break
                except OSError as e:  # being written this instant by a job, or its video just replaced: looked at again in a moment
                    fault = e
                    time.sleep(0.1)
                except Exception as e:  # one unreadable clip must not blank the whole page
                    fault = e
                    break
            if fault is None:
                continue
            if str(d) not in broken_said:  # once, not on every look of the page
                broken_said.add(str(d))
                log.error("clip %s could not be shown: %s", d, fault, exc_info=not isinstance(fault, ValueError))
            # ...and it must not vanish without a word either: it is shown as a card that says what is wrong.
            key = f"{d.parent.parent.name}/{d.name}"
            if isinstance(fault, ValueError):  # its record cannot be read as a record at all
                views.append({"key": key, "status": "candidate", "broken": True, "channel": "", "title": "",
                              "error": "This clip's own record is damaged and cannot be read, most likely because the computer was switched off while "
                                       "it was being written. The clip cannot be shown or changed. Press Delete to remove it. "
                                       f"(Its folder is {d})"})
            else:
                # Anything else is not proof of damage: a file held by another program, a full disk, a fault of this program.
                # It gets no Delete button (that Delete is for good): the page looks again every few seconds.
                views.append({"key": key, "status": "candidate", "broken": True, "temporary": True, "channel": "", "title": "",
                              "error": f"This clip could not be read just now ({type(fault).__name__}: {str(fault)[:200]}). Nothing is lost: the page tries again every "
                                       f"few seconds. If this stays for more than a minute, restart Stream Clipper. (Its folder is {d})"})
        return self._send(200, json.dumps(views).encode("utf-8"), "application/json")

    def get_captions_file(self, m, cfg, by_name):
        """GET /api/clip/<video>/<clip>/captions.srt or .vtt: the clip's captions as a subtitle file."""
        from ...video import words as words_mod

        d = by_name[m.group(1)] / "clips" / m.group(2)
        if not (d / "words.json").exists():
            return self._send(404, b"this clip has no captions yet", "text/plain")
        cues = words_mod.clip_cues(d, cfg)
        body = (words_mod.to_srt(cues) if m.group(3) == "srt" else words_mod.to_vtt(cues)).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/x-subrip; charset=utf-8" if m.group(3) == "srt" else "text/vtt; charset=utf-8")
        self.send_header("Content-Disposition", f'attachment; filename="{m.group(1)}_{m.group(2)}.{m.group(3)}"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return

    def get_wave_or_words(self, m, cfg, by_name):
        """GET /api/clip/<video>/<clip>/wave or /words: the clip's sound wave, or its caption words."""
        d = by_name[m.group(1)] / "clips" / m.group(2)
        try:
            if m.group(3) == "wave":
                if not (d / "source.mp4").exists():
                    return self._send(404, b"this clip has no downloaded video yet", "text/plain")
                data = wave_peaks(d, cfg)
            else:
                data = read_json(d / "words.json", [])
        except Exception as e:
            log.error("clip %s: %s could not be read: %s", d.name, m.group(3), e, exc_info=True)
            return self._send(500, str(e).encode(), "text/plain")
        return self._send(200, json.dumps(data).encode(), "application/json")

    def post_captions_import(self, m, by_name):
        """POST /api/clip/<video>/<clip>/captions-import: captions from a subtitle file."""
        from ...video import words as words_mod
        from ...video.render import cut_window

        d = by_name[m.group(1)] / "clips" / m.group(2)
        if not (d / "clip.json").exists():
            return self._send(404, b"no such clip", "text/plain")
        text = self.rfile.read(min(int(self.headers.get("Content-Length", "0")), 5_000_000)).decode("utf-8", errors="replace")
        cues = words_mod.parse_subtitles(text)
        offset, duration = cut_window(read_json(d / "clip.json"))
        cues = [c for c in cues if c[0] < duration]
        if not cues:
            raise ValueError("every subtitle in that file starts after this clip ends. Its times must count from the start of the clip")
        count = save_words(d, words_mod.words_from_cues(cues, shift_s=offset))  # a clip's words are timed from its download's start
        return self._send(200, json.dumps({"words": count, "lines": len(cues)}).encode(), "application/json")

    def post_hold_approved(self, cfg, by_name):
        """POST /api/clips/hold-approved: move the approved clips that are not made yet to Pending."""
        # Every approved clip whose videos are not made yet goes to Pending: out of "Make videos", and not mixed into To review.
        moved, stuck = 0, []
        for d in list_clips(list(by_name.values())):
            st = read_json(d / "clip.json", {})
            if st.get("status") == "approved" and not videos_made(d, st):
                try:
                    apply_edit(d.parent.parent, d.name, {"status": "candidate", "held": True})
                    moved += 1
                except (ValueError, KeyError) as e:  # one clip that cannot be moved must not stop the others
                    log.error("clip %s could not be moved to Pending: %s", d.name, e)
                    stuck.append(f"{st.get('title') or d.name}: {e}")
        if moved and cfg is not None:
            from ...finding import scoring

            scoring.relearn(cfg.data_dir, all_states(list(by_name.values())))
        log.info("moved %d approved clip(s) to Pending", moved)
        return self._send(200, json.dumps({"moved": moved, "stuck": stuck}).encode(), "application/json")

    def post_delete_rejected(self, by_name):
        """POST /api/clips/delete-rejected: move every rejected clip to the bin."""
        gone, mb, busy = 0, 0.0, 0
        for d in list_clips(list(by_name.values())):
            if read_json(d / "clip.json", {}).get("status") == "rejected":
                try:
                    mb += bin_clip(d)  # to the bin, where they wait a few days before they are gone for good
                    gone += 1
                except ClipInUse as e:
                    busy += 1
                    log.warning("clip %s: %s", d.name, e)
        log.info("deleted %d rejected clip(s), %.0f MB freed", gone, mb)
        if busy and not gone:
            return self._send(400, f"{busy} rejected clip(s) are in use right now and could not be deleted; stop the running job or wait, then try again".encode(), "text/plain")
        return self._send(200, json.dumps({"deleted": gone, "mb": round(mb), "busy": busy}).encode(), "application/json")

    def post_words_or_version_b(self, m, cfg, control, by_name):
        """POST /api/clip/<video>/<clip>/words or /render-b: save corrected caption words, or draw version B."""
        d = by_name[m.group(1)] / "clips" / m.group(2)
        if not (d / "clip.json").exists():
            return self._send(404, b"no such clip", "text/plain")
        try:
            if m.group(3) == "words":
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
                return self._send(200, json.dumps({"words": save_words(d, body.get("words") or [])}).encode(), "application/json")
            from ...video.render import render_clip

            now_cfg = control.cfg if control else cfg  # the look chosen on the page, not the one the program started with
            if not (d / "final.mp4").exists():
                render_clip(d, now_cfg)
            render_clip(d, now_cfg, out_name="final_b.mp4", variant="b", force=True)
            return self._send(200, b"{}", "application/json")
        except (ValueError, TypeError, KeyError) as e:
            return self._send(400, str(e).encode(), "text/plain")
        except Exception as e:
            log.error("clip %s: %s failed: %s", d.name, m.group(3), e, exc_info=True)
            return self._send(500, f"{type(e).__name__}: {e}".encode(), "text/plain")

    def post_cover(self, m, cfg, control, by_name):
        """POST /api/clip/<video>/<clip>/cover: make, or take off, the clip's thumbnail."""
        # A thumbnail for this one clip: from the clip itself, drawn by ChatGPT, or from the person's own description.
        from ...video import thumbs
        from ...core.tools import ToolError
        from ...core.work import update_clip

        d = by_name[m.group(1)] / "clips" / m.group(2)
        if not (d / "clip.json").exists():
            return self._send(404, b"no such clip", "text/plain")
        body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", "0")), 20_000)) or b"{}")
        if body.get("how") == "none":  # take the thumbnail off again
            remove(d / "cover.jpg")
            update_clip(d / "clip.json", {}, drop=("cover_by", "cover_at", "cover_words", "cover_prompt", "cover_error", "cover_error_mode"))
            return self._send(200, b"{}", "application/json")
        if "avoid" in body:  # what this one clip's picture must leave out, kept with the clip for its next thumbnail too
            update_clip(d / "clip.json", {"cover_avoid": " ".join(str(body.get("avoid") or "").split())[:500]})
        try:
            thumbs.make_cover(d, control.cfg if control else cfg, str(body.get("how") or ""), str(body.get("prompt") or ""))
        except (ValueError, ToolError) as e:
            if isinstance(e, ToolError):
                log.error("clip %s: the thumbnail could not be made: %s", d.name, e)
                update_clip(d / "clip.json", {"cover_error": str(e)})
            return self._send(400, str(e).encode("utf-8", "replace"), "text/plain")
        state = read_json(d / "clip.json")
        if state.get("exported") and Path(state["exported"]).exists():
            thumbs.export_cover(d, Path(state["exported"]))  # its videos are made already: the picture joins them
        return self._send(200, json.dumps(thumbs.cover_info(d, state)).encode(), "application/json")

    def post_remake_all(self, m, cfg, control, by_name):
        """POST /api/clip/<video>/<clip>/remake-all: draft every unfinished clip of this video again."""
        # Every unfinished clip of this video is drafted again with the look chosen now (caption style, template, branding).
        import threading

        use = control.cfg if control else cfg
        # Not the finished ones (Done): rendering those again would take their videos back to Approved.
        todo = [d for d in clip_dirs(by_name[m.group(1)])
                if (st := read_json(d / "clip.json", {})).get("status") in ("candidate", "approved") and (d / "source.mp4").exists()
                and not videos_made(d, st)]
        if not todo:
            return self._send(400, b"this video has no downloaded clips to make again", "text/plain")

        def remake_all() -> None:
            from ...video.render import render_clip
            from ...core.work import update_clip

            for d in todo:
                try:
                    for name in RENDERS:
                        if name != "final.mp4":
                            remove(d / name)
                    render_clip(d, use, force=True)
                    update_clip(d / "clip.json", {}, drop=("error",))
                except Exception as e:
                    log.error("clip %s: the draft could not be made again: %s", d.name, e, exc_info=not isinstance(e, ValueError))
                    st = read_json(d / "clip.json", {})
                    st["error"] = f"the draft could not be made again: {type(e).__name__}: {e}"
                    write_json(d / "clip.json", st)

        threading.Thread(target=remake_all, daemon=True, name="remake-all").start()
        return self._send(200, json.dumps({"clips": len(todo)}).encode(), "application/json")

    def post_widen(self, m, cfg, control, by_name):
        """POST /api/clip/<video>/<clip>/widen: more of the stream before or after the clip."""
        # More of the stream before or after this clip, so its start or end can be moved further out.
        from ...pipeline import PipelineError, widen_clip
        from ...video.render import render_clip
        from ...core.tools import ToolError

        d = by_name[m.group(1)] / "clips" / m.group(2)
        if not (d / "clip.json").exists():
            return self._send(404, b"no such clip", "text/plain")
        use = control.cfg if control else cfg
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", "0")), 2000)) or b"{}")
            state = widen_clip(d, use, body.get("before") or 0, body.get("after") or 0)
        except (ValueError, TypeError, KeyError, ToolError, PipelineError) as e:
            log.error("clip %s: no more of the stream could be added: %s", d.name, e)
            return self._send(400, str(e).encode("utf-8", "replace"), "text/plain")
        except Exception as e:
            log.error("clip %s: no more of the stream could be added: %s", d.name, e, exc_info=True)
            return self._send(500, f"{type(e).__name__}: {e}".encode("utf-8", "replace"), "text/plain")
        # The draft and any finished video are left alone: the clip's start and end did not move, so they still show
        # exactly this clip. Moving the start or end afterwards makes them again, as any other change of the cut does.
        return self._send(200, json.dumps({"lo": state["fetch_start_s"], "hi": state["fetch_end_s"]}).encode(), "application/json")

    def post_framing(self, m, cfg, control, by_name):
        """POST /api/clip/<video>/<clip>/framing: the face and video boxes."""
        d = by_name[m.group(1)] / "clips" / m.group(2)
        if not (d / "clip.json").exists():
            return self._send(404, b"no such clip", "text/plain")
        use = control.cfg if control else cfg
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
            done_ = set_framing(d, body, use)
            others, skipped = done_["others"], done_.get("skipped", [])
        except (ValueError, TypeError, KeyError) as e:
            return self._send(400, str(e).encode(), "text/plain")
        except Exception as e:
            log.error("clip %s: the draft could not be made with the new boxes: %s", d.name, e, exc_info=True)
            return self._send(500, f"{type(e).__name__}: {e}".encode(), "text/plain")
        if others:
            import threading

            def remake() -> None:
                from ...video.render import render_clip

                for o in others:
                    try:
                        render_clip(o, use)
                    except Exception as e:
                        log.error("clip %s: the draft could not be made with the new boxes: %s", o.name, e, exc_info=True)
                        st = read_json(o / "clip.json")
                        st["error"] = f"the draft could not be made with the new boxes: {type(e).__name__}: {e}"
                        write_json(o / "clip.json", st)

            threading.Thread(target=remake, daemon=True).start()
        return self._send(200, json.dumps({"others": len(others), "skipped": skipped}).encode(), "application/json")

    def post_delete_or_restore(self, m, cfg, control, by_name):
        """POST /api/clip/<video>/<clip>/delete, /restore or /clear-error."""
        d = by_name[m.group(1)] / "clips" / m.group(2)
        if not (d / "clip.json").exists():
            return self._send(404, b"no such clip", "text/plain")
        if m.group(3) == "restore":
            try:
                state = restore_clip(d)
            except ValueError as e:
                return self._send(400, str(e).encode(), "text/plain")
            log.info("clip %s/%s brought back from the bin", m.group(1), m.group(2))
            return self._send(200, json.dumps({"status": state.get("status")}).encode(), "application/json")
        if m.group(3) == "delete":
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", "0")), 2000)) or b"{}")
            except ValueError:
                body = {}
            if not isinstance(body, dict):
                body = {}  # a list or a number is not a request to delete for good
            try:
                was = read_json(d / "clip.json")
            except (OSError, ValueError):
                was = None  # a damaged record: nothing to bring back, so it goes for good
            days = (control.cfg if control else cfg).cleanup.bin_days if cfg is not None else 7
            if isinstance(was, dict) and in_bin(d, was) and not body.get("forever"):
                # Already in the bin, and nobody said "forever": it stays there. (Ticking clips in the Bin list and choosing
                # "Delete (to the bin)" used to remove them for good, although the question said they could be brought back.)
                return self._send(200, json.dumps({"binned": 1, "already": 1, "mb": 0, "days": days}).encode(), "application/json")
            if isinstance(was, dict) and was.get("status") != "deleted" and not body.get("forever"):
                mb = bin_clip(d)
                log.info("clip %s/%s put in the bin (%.0f MB, kept for %s days)", m.group(1), m.group(2), mb, (control.cfg if control else cfg).cleanup.bin_days if cfg is not None else 7)
                return self._send(200, json.dumps({"binned": 1, "mb": round(mb), "days": (control.cfg if control else cfg).cleanup.bin_days if cfg is not None else 7}).encode(), "application/json")
            try:
                mb = delete_clip(d)
            except ClipInUse as e:
                log.warning("clip %s/%s: %s", m.group(1), m.group(2), e)
                return self._send(400, str(e).encode(), "text/plain")
            log.info("deleted clip %s/%s, %.0f MB freed", m.group(1), m.group(2), mb)
            return self._send(200, json.dumps({"deleted": 1, "mb": round(mb)}).encode(), "application/json")
        state = read_json(d / "clip.json")
        state.pop("error", None)
        write_json(d / "clip.json", state)
        return self._send(200, b"{}", "application/json")

    def post_rewrite(self, m, cfg, control, by_name):
        """POST /api/clip/<video>/<clip>/rewrite: let AI write the clip's text again."""
        from ...writing import llm
        from ...pipeline import write_clip_copy

        d = by_name[m.group(1)] / "clips" / m.group(2)
        if not (d / "clip.json").exists():
            return self._send(404, b"no such clip", "text/plain")
        now = control.cfg if control else cfg  # the settings as they are now, not as they were when the page was started
        if not llm.text_available(now):
            return self._send(400, f"AI is not available: {llm.why_unavailable(now)}.".encode(), "text/plain")
        state = write_clip_copy(d, read_json(d / "clip.json"), control.cfg if control else cfg, force=True)
        if state.get("copy_source") == "plain":
            return self._send(400, f"AI could not write the text: {state.get('copy_problem')}".encode(), "text/plain")
        return self._send(200, json.dumps({"status": state.get("status")}).encode(), "application/json")

    def post_edit(self, m, cfg, by_name):
        """POST /api/clip/<video>/<clip>: one change made on the clip's card (text, cut, status)."""
        try:
            edit = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
            state = apply_edit(by_name[m.group(1)], m.group(2), edit)
        except KeyError as e:
            return self._send(404, str(e).encode(), "text/plain")
        except (ValueError, TypeError) as e:
            return self._send(400, str(e).encode(), "text/plain")
        if "status" in edit and cfg is not None:
            from ...finding import scoring

            scoring.relearn(cfg.data_dir, all_states(list(by_name.values())))  # every decision teaches the ranking
        self._send(200, json.dumps({"status": state.get("status")}).encode(), "application/json")
