"""The options panel on the local review page: what to watch, how, and which versions to make.

Everything here runs on this machine only. Options are saved to
``config.local.yaml`` (the personal override file beside config.yaml), the
watcher is the same ``clipper watch`` command run as a child process, and
"finish" is the same ``clipper finish`` step. Nothing is posted anywhere.

Where things are:

- ``options``       every option the page can send, checked (``clean_options``, ``clean_look``), and the campaigns on offer
- ``settings``      saving to config.local.yaml (``save_local``) and the named caption looks
- ``panel``         ``Control``: its state and ``status()``, the answer the page asks for every few seconds
- ``watching``      watching live channels
- ``jobs``          a finished stream, the cutting board, the person's own clips
- ``videos``        "Make videos"
- ``setup``         the setup check and guide, repair, update, restart
- ``ai``, ``voice``, ``keys_cleanup``   the AI connections, the narrator voice, keys and disk space

A test that puts a fake in place of ``save_local`` must do it in the file whose code calls it (``control.voice.save_local``).
"""

from .options import CAPTION_PRESETS, LOOK_KEYS, campaigns, clean_look, clean_options  # noqa: F401
from .panel import Control  # noqa: F401
from .settings import _SAVE_LOCK, LOCAL_FILE, save_local  # noqa: F401
