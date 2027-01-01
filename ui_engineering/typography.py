"""Qt text roles. Pixel sizes are logical; Qt and the VTK paint device apply DPR once."""

from functools import lru_cache
import re
from PySide6 import QtGui as G, QtCore as C

UI = ("Segoe UI", "Microsoft YaHei UI")
MONO = ("Consolas", "Microsoft YaHei UI")
DATA = re.compile(r"\d")


@lru_cache(maxsize=32)
def font(size=12, heading=False, mono=False):
    f = G.QFont()
    f.setFamilies(list(MONO if mono else UI))
    f.setPixelSize(size)
    f.setWeight(G.QFont.DemiBold if heading else G.QFont.Normal)
    return f


@lru_cache(maxsize=16)
def metrics(size=12, mono=True):
    return G.QFontMetricsF(font(size, mono=mono))


def width(s, size=12, mono=True):
    return metrics(size, mono).horizontalAdvance(s)


def number(p, rect, value, size=12, alignment=C.Qt.AlignRight):
    """Keep the string and the rightmost digit intact, including negative signs and exponents."""
    s = str(value)
    box = C.QRectF(rect)
    if size > 12 and width(s, size) > box.width():
        size = 12
    p.setFont(font(size, mono=True))
    w = width(s, size)
    if w > box.width() and box.width() > 0:
        p.save()
        p.translate(box.left(), box.top())
        p.scale(box.width() / w, 1)
        p.drawText(C.QRectF(0, 0, w, box.height()), alignment | C.Qt.AlignVCenter, s)
        p.restore()
    else:
        p.drawText(box, alignment | C.Qt.AlignVCenter, s)
