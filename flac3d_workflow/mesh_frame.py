"""Single-image display and pixel picking for dense, outlined polygon meshes."""

import numpy as np
from PIL import Image, ImageDraw

# Short lists are cheap to draw directly and avoid allocating a screen image.
MIN_FACES = 512
DEFAULT_EDGE = "#425769"


class MeshFrame:
    """Use the same projected polygons and draw order for display and picking.

    A nonzero pixel encodes its one-based face slot. Edge pixels add the
    face count so that a shared edge resolves to the last face drawn.
    Slots are local to this frame. Solver IDs and material IDs stay separate.
    """

    def __init__(self, size, quads):
        self.quads = quads.reshape(len(quads), -1)
        self.count = len(quads)
        self.buffer = Image.new("I", size, 0)
        draw = ImageDraw.Draw(self.buffer)
        for slot, vertices in enumerate(np.rint(self.quads).astype(np.int32).tolist(), 1):
            draw.polygon(vertices, fill=slot, outline=slot + self.count)

    def image(self, colors, edge=DEFAULT_EDGE):
        # Each entry is an opaque #rrggbb value. Leave the background transparent.
        palette = np.empty((2 * self.count + 1, 4), dtype=np.uint8)
        palette[0] = 0
        palette[self.count + 1 :] = (*bytes.fromhex(edge[1:]), 255)
        packed = bytes.fromhex("".join(colors).replace("#", ""))
        palette[1 : self.count + 1, :3] = np.frombuffer(packed, dtype=np.uint8).reshape(self.count, 3)
        palette[1 : self.count + 1, 3] = 255
        pixels = palette.view(np.uint32).ravel()[np.asarray(self.buffer)]
        return Image.fromarray(pixels.view(np.uint8).reshape(*pixels.shape, 4))

    def at(self, x, y):
        x, y = round(x), round(y)
        if not (0 <= x < self.buffer.width and 0 <= y < self.buffer.height):
            return None
        slot = self.buffer.getpixel((x, y))
        if slot > self.count:
            slot -= self.count
        return slot or None

    def coords(self, slot):
        return self.quads[slot - 1].tolist()

    def display(self, canvas, colors, edge):
        from PIL import ImageTk

        self.photo = ImageTk.PhotoImage(self.image(colors, edge), master=canvas)
        self.item = canvas.create_image(0, 0, anchor="nw", image=self.photo)
