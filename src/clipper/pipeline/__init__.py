"""The stages, in order: find -> fetch -> transcribe -> review -> render -> post.

Each stage is idempotent: it skips work whose output already exists, so any
stage can be re-run after a crash, a dropped connection or a reboot and it
continues from where it stopped.

Where each stage lives:

- ``common``        what every stage shares: work folders, clips in order, a clip's name
- ``find``          finding the moments of a stream
- ``drafts``        making the drafts: download, words, draft video (and ``stage_run``, the whole way)
- ``text``          writing a clip's text
- ``finish``        "Make videos": rendering approved clips and putting them in the ready folder
- ``export``        post sheets, the narrated version and the countdown, from the command line
- ``own_clips``     clips a person chose themselves: a range, picked stretches, the cutting board
- ``more_seconds``  more of the stream around one clip
- ``cleanup``       freeing disk space

Everything is also reachable from here (``from clipper.pipeline import stage_find``), as it was when this was one file.
A test that puts a fake in place of a helper must do it in the file whose code calls the helper
(``pipeline.drafts.open_work``, not ``pipeline.open_work``): the names below are only handed on.
"""

from .cleanup import auto_clean, CLEAR_FINISHED, CLEAR_REJECTED, _clip_age_days, disk_use, stage_clean  # noqa: F401
from .common import all_works, _clip_failed, clip_label, _clip_state, MIN_FREE_GB, open_work, PipelineError, select_clips  # noqa: F401
from .drafts import _fetch_one, stage_fetch, stage_render, stage_run, stage_transcribe  # noqa: F401
from .export import stage_explain, stage_post, stage_top  # noqa: F401
from .find import stage_find  # noqa: F401
from .finish import _finish_clip, known_exports, _look_changed, plan_clip, stage_finish, VERSION_TEXT, wants_ab  # noqa: F401
from .more_seconds import MAX_FETCH_S, merge_words, _widen_clip, widen_clip, WIDEN_MAX_S, _widening, _widening_guard  # noqa: F401
from .own_clips import (  # noqa: F401
    MAX_PART_S, MIN_PART_S, _chosen_range, _make_own, _own_drafts, check_segments, fresh_meta, parse_clock, range_id, split_range,
    stage_cut, stage_cut_list, stage_cut_range, stage_range,
)
from .own_clips import stage_redo  # noqa: F401
from .text import COPY_FIELDS, SHOWS, stage_write, write_clip_copy  # noqa: F401
