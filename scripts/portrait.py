"""Turn a picture into the coloured ASCII portrait used by render.py.

Run once, locally, whenever the picture changes:

    python scripts/portrait.py assets/avatar.png --mask assets/avatar_mask.png \
        --rows 78 --bottom 0.82 --fade 6

Needs: opencv-python, numpy, scikit-learn.
Writes portrait.json: one grid of characters per theme, one grid of colour
indexes, and a palette per theme. Spaces carry no colour.
"""
import argparse
import colorsys
import json

import cv2
import numpy as np
from sklearn.cluster import KMeans

RAMP = " .:-=+;ox%#WM"  # light to dense


def stretch(a, mask, lo=2, hi=98):
    p1, p2 = np.percentile(a[mask], [lo, hi])
    return np.clip((a - p1) / max(p2 - p1, 1e-6), 0, 1)


def lift(rgb, theme):
    """Map image colours to tones that read on the card background."""
    out = np.empty_like(rgb)
    for i, (r, g, b) in enumerate(rgb):
        h, l, s = colorsys.rgb_to_hls(r, g, b)
        if theme == "dark":
            l = 0.30 + 0.64 * l          # black suit -> dim slate, face bright
            s = min(1.0, s * 1.7 + 0.06)
        else:
            l = 0.06 + 0.50 * l          # suit near-black ink, face warm brown
            s = min(1.0, s * 1.5 + 0.05)
        out[i] = colorsys.hls_to_rgb(h, l, s)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--mask", help="white = keep; anything else is background")
    ap.add_argument("--rows", type=int, default=78)
    ap.add_argument("--cell", type=float, default=0.46, help="char width / height")
    ap.add_argument("--colors", type=int, default=14)
    ap.add_argument("--bottom", type=float, default=1.0,
                    help="keep this fraction of the figure's height, from the top")
    ap.add_argument("--fade", type=int, default=0, help="rows that dissolve at the bottom")
    ap.add_argument("--out", default="portrait.json")
    a = ap.parse_args()

    img = cv2.imread(a.image)
    mask = cv2.imread(a.mask, 0) > 127 if a.mask else np.ones(img.shape[:2], bool)
    ys, _ = np.where(mask)
    y0, y1 = ys.min(), ys.max() + 1
    y1 = y0 + int((y1 - y0) * a.bottom)
    xs = np.where(mask[y0:y1].any(0))[0]
    x0, x1 = xs.min(), xs.max() + 1
    img, mask = img[y0:y1, x0:x1], mask[y0:y1, x0:x1]

    rows = a.rows
    cols = round((x1 - x0) / (y1 - y0) * rows / a.cell)
    big = cv2.resize(img, ((x1 - x0) * 4, (y1 - y0) * 4), interpolation=cv2.INTER_CUBIC)
    bigm = cv2.resize(mask.astype(np.uint8) * 255, big.shape[1::-1], interpolation=cv2.INTER_LINEAR)

    gray = cv2.cvtColor(big, cv2.COLOR_BGR2GRAY)
    gray = cv2.createCLAHE(2.0, (8, 8)).apply(gray).astype(np.float32) / 255
    edge = cv2.magnitude(cv2.Sobel(gray, cv2.CV_32F, 1, 0), cv2.Sobel(gray, cv2.CV_32F, 0, 1))

    def cell(x):
        return cv2.resize(x, (cols, rows), interpolation=cv2.INTER_AREA)

    lum, ed = cell(gray), cell(edge)
    cov = cell(bigm.astype(np.float32) / 255)
    rgb = cell(cv2.cvtColor(big, cv2.COLOR_BGR2RGB).astype(np.float32) / 255)
    inside = cov > 0.35
    lum = stretch(lum, inside)
    ed = stretch(ed, inside, 5, 97)

    # Bottom rows dissolve instead of ending on a hard cut.
    rng = np.random.default_rng(7)
    fade = np.ones(rows)
    for k in range(a.fade):
        fade[rows - 1 - k] = (k + 0.5) / (a.fade + 1)
    keep = rng.random((rows, cols)) < fade[:, None]

    # Density follows tone, the way a pencil would: on the dark card bright
    # areas (face, shirt) get dense glyphs; on the light card dark areas (hair,
    # suit) do. Line art adds weight on both. A floor keeps the silhouette.
    text, used = {}, np.zeros((rows, cols), bool)
    for theme, tone in (("dark", lum), ("light", 1 - lum)):
        dens = np.clip(0.72 * tone + 0.38 * ed, 0, 1)
        dens = np.where(inside, 0.10 + 0.90 * dens, 0)
        idx = np.clip((dens * (len(RAMP) - 1)).round().astype(int), 0, len(RAMP) - 1)
        idx[inside & (idx == 0)] = 1
        idx = np.where(keep, idx, 0)
        tail = fade < 1
        idx[tail] = np.minimum(idx[tail], 3)
        used |= idx > 0
        text[theme] = ["".join(RAMP[i] for i in row) for row in idx]

    km = KMeans(a.colors, n_init=6, random_state=0).fit(rgb[used])
    labels = np.full((rows, cols), -1)
    labels[used] = km.labels_
    pal = {}
    for theme in ("dark", "light"):
        c = lift(km.cluster_centers_.astype(float), theme)
        pal[theme] = ["#%02x%02x%02x" % tuple(int(v * 255 + 0.5) for v in col) for col in c]

    with open(a.out, "w") as f:
        json.dump({"rows": rows, "cols": cols, "text": text,
                   "color": [[int(v) for v in row] for row in labels],
                   "palette": pal}, f, separators=(",", ":"))
    print(f"{cols}x{rows} -> {a.out}")
    print("\n".join(text["dark"]))


if __name__ == "__main__":
    main()
