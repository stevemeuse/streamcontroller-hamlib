"""Render store/thumbnail.svg to store/thumbnail.png (the image the plugin list shows).

Needs GdkPixbuf with its SVG loader. StreamController's Flatpak runtime has both:
    flatpak run --command=python3 com.core447.StreamController tools/make_thumbnail.py
(`make thumbnail` runs exactly that.)
"""

import sys
from pathlib import Path

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402

root = Path(__file__).resolve().parent.parent
src, dst = root / "store" / "thumbnail.svg", root / "store" / "thumbnail.png"
pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_size(str(src), 512, 512)
pixbuf.savev(str(dst), "png", [], [])
print(f"wrote {dst} ({pixbuf.get_width()}x{pixbuf.get_height()})", file=sys.stderr)
