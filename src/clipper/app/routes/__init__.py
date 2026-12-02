"""What the review page asks the program for, by area. ``review.py`` reads the address and hands each request to one of these.

- ``clips``  the list of clips, and everything done to one clip from its card
- ``files``  videos, thumbnails, preview pictures and fonts for the page; files sent from the page
- ``other``  the tracker of posted videos, the cutting board's parts, disk space, help, what is said in a video
"""

from .clips import ClipRoutes  # noqa: F401
from .files import FileRoutes  # noqa: F401
from .other import OtherRoutes  # noqa: F401
