"""Saving settings: into config.local.yaml (the personal file beside config.yaml), and caption looks kept under a name."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

import yaml

from ...config import PROJECT_ROOT
from .options import clean_look, clean_options

LOCAL_FILE = "config.local.yaml"
_SAVE_LOCK = threading.Lock()


def save_local(values: dict[str, dict[str, Any]], folder: Path | None = None) -> None:
    """Merge ``{section: {key: value}}`` into config.local.yaml, keeping whatever else is in it.

    The file sits beside the settings file in use, which is where ``load_config`` reads it back from
    (the project folder, unless ``CLIPPER_CONFIG`` points somewhere else)."""
    if folder is None:
        folder = Path(os.environ["CLIPPER_CONFIG"]).parent if os.environ.get("CLIPPER_CONFIG") else PROJECT_ROOT
    path = folder / LOCAL_FILE
    data = (yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None) or {}
    for section, items in values.items():
        data.setdefault(section, {}).update(items)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    tmp.replace(path)


class SavingOptions:
    """Saving what was chosen on the page, and the caption looks kept under a name.

    One part of ``Control`` (see ``panel.py``): ``self`` is the Control object."""

    def _profiles_path(self) -> Path:
        return self.cfg.data_dir / "caption_profiles.json"

    def _profiles_to_change(self) -> dict:
        """The saved caption styles, read strictly, for a change that will write them back. A file that is there but cannot be
        read is not the same as no styles: it is kept aside under another name and said in the log, never written over."""
        import json
        import logging
        import os
        import time

        path = self._profiles_path()
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8") or "{}")
            if not isinstance(data, dict):
                raise ValueError("it does not hold a list of styles")
            return data
        except ValueError as e:
            aside = path.with_name(f"caption_profiles.damaged-{time.strftime('%Y%m%d-%H%M%S')}.json")
            os.replace(path, aside)
            logging.getLogger("clipper.app.control").error(
                "YOUR SAVED CAPTION STYLES COULD NOT BE READ (%s). The damaged file was kept as %s in %s; the list starts again with the style saved now.",
                str(e)[:120], aside.name, path.parent)
            return {}

    def caption_profiles(self) -> dict:
        from ...core.work import read_json

        return read_json(self._profiles_path(), {})

    def save(self, raw: dict) -> dict:
        from ...core.work import write_json

        with _SAVE_LOCK:  # two options changed in quick succession must not overwrite each other's saved value
            return self._save(dict(raw), write_json)

    def _save(self, raw: dict, write_json) -> dict:
        # Caption profiles: a look saved under your own name, kept beside your clips (not in the settings file).
        keep, drop = raw.pop("caption_profile_save", None), raw.pop("caption_profile_delete", None)
        if keep is not None:
            name = " ".join(str(keep.get("name") or "").split())[:40]
            if not name:
                raise ValueError("give the profile a name")
            profiles = self._profiles_to_change()
            profiles[name] = clean_look(keep)
            write_json(self._profiles_path(), profiles)
            raw["caption_look"] = {**profiles[name], "name": name}
        if drop is not None:
            profiles = self._profiles_to_change()
            profiles.pop(str(drop), None)
            write_json(self._profiles_path(), profiles)
        if raw:
            save_local(clean_options(raw))
        self.reload()
        return self.status()
