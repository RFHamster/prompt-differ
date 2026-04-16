"""Generate icon.ico for Prompt Differ."""
from PIL import Image, ImageDraw, ImageFont
import os

SIZES = [256, 128, 64, 48, 32, 16]

BG      = (13,  13,  26)   # #0d0d1a  app background
RED_BG  = (60,  22,  24)   # #3c1618  deleted line
GRN_BG  = (19,  56,  32)   # #133820  inserted line
RED_FG  = (255, 138, 138)  # #ff8a8a
GRN_FG  = (124, 219, 138)  # #7cdb8a
GUTTER  = (40,  40,  70)   # gutter separator


def draw_icon(size: int) -> Image.Image:
    img  = Image.new("RGBA", (size, size), BG)
    draw = ImageDraw.Draw(img)

    pad   = max(2, size // 16)
    mid   = size // 2
    gap   = max(1, size // 48)   # gap between columns

    left_x1,  left_x2  = pad,       mid - gap
    right_x1, right_x2 = mid + gap, size - pad

    # Number of "diff lines" to draw
    n_lines   = 7
    line_h    = max(2, (size - pad * 2) // (n_lines + 2))
    line_gap  = max(1, line_h // 3)

    # Pattern: which lines are del / ins / equal
    pattern = ["del", "del", "ins", "ins", "eq", "eq", "eq"]

    for i, kind in enumerate(pattern):
        y1 = pad + i * (line_h + line_gap)
        y2 = y1 + line_h
        if y2 > size - pad:
            break

        if kind == "del":
            draw.rectangle([left_x1,  y1, left_x2,  y2], fill=RED_BG)
            draw.rectangle([right_x1, y1, right_x2, y2], fill=GUTTER)
        elif kind == "ins":
            draw.rectangle([left_x1,  y1, left_x2,  y2], fill=GUTTER)
            draw.rectangle([right_x1, y1, right_x2, y2], fill=GRN_BG)
        else:
            draw.rectangle([left_x1,  y1, left_x2,  y2], fill=GUTTER)
            draw.rectangle([right_x1, y1, right_x2, y2], fill=GUTTER)

    # Colored text-like blobs on the lines
    blob_h = max(1, line_h // 2)
    blob_y_off = (line_h - blob_h) // 2

    for i, kind in enumerate(pattern):
        y1 = pad + i * (line_h + line_gap) + blob_y_off
        y2 = y1 + blob_h
        if y2 > size - pad:
            break

        bpad = max(1, size // 32)

        if kind == "del":
            w = int((left_x2 - left_x1) * 0.65)
            draw.rectangle([left_x1 + bpad, y1, left_x1 + bpad + w, y2], fill=RED_FG)
        elif kind == "ins":
            w = int((right_x2 - right_x1) * 0.75)
            draw.rectangle([right_x1 + bpad, y1, right_x1 + bpad + w, y2], fill=GRN_FG)
        else:
            w = int((left_x2 - left_x1) * 0.55)
            grey = (80, 80, 110)
            draw.rectangle([left_x1  + bpad, y1, left_x1  + bpad + w, y2], fill=grey)
            draw.rectangle([right_x1 + bpad, y1, right_x1 + bpad + w, y2], fill=grey)

    # Center divider line
    draw.rectangle([mid - gap, pad, mid + gap, size - pad], fill=(68, 68, 102))

    # Rounded corners mask
    mask = Image.new("L", (size, size), 0)
    mdraw = ImageDraw.Draw(mask)
    r = max(4, size // 8)
    mdraw.rounded_rectangle([0, 0, size - 1, size - 1], radius=r, fill=255)
    img.putalpha(mask)

    return img


def main():
    frames = [draw_icon(s) for s in SIZES]
    out = os.path.join(os.path.dirname(__file__), "icon.ico")
    frames[0].save(
        out,
        format="ICO",
        sizes=[(s, s) for s in SIZES],
        append_images=frames[1:],
    )
    print(f"Created: {out}")


if __name__ == "__main__":
    main()
