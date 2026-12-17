"""Finds the client's logo artwork in a creative and reads it against what is behind it.

The model guesses at logos; this compares shapes and pixels, so the same file always gives the same answer."""
import numpy as np
from PIL import Image

PAGE_WIDTH = 600


def _shape(path):
    """The logo's silhouette, trimmed to the artwork."""
    art = Image.open(path).convert("RGBA")
    alpha = art.getchannel("A")
    return alpha.crop(alpha.getbbox())


def _integral(values):
    return np.pad(values, ((1, 0), (1, 0))).cumsum(0).cumsum(1)


def _window_sums(total, h, w):
    return total[h:, w:] - total[:-h, w:] - total[h:, :-w] + total[:-h, :-w]


class _Page:
    def __init__(self, path, page_width=PAGE_WIDTH):
        colour = Image.open(path).convert("RGB")
        colour = colour.resize((page_width, max(1, round(colour.height * page_width / colour.width))), Image.LANCZOS)
        self.rgb = np.asarray(colour, dtype=np.float64)
        self.pixels = np.asarray(colour.convert("L"), dtype=np.float64)
        self.spectrum = np.fft.rfft2(self.pixels, self.pixels.shape)  # positions that fit never wrap around
        self.sums, self.squares = _integral(self.pixels), _integral(self.pixels ** 2)

    def match(self, shape, width):
        """(score, y, x, mask) for the best position of the silhouette at this width, or None."""
        height = max(1, round(width * shape.height / shape.width))
        if height >= self.pixels.shape[0] or width >= self.pixels.shape[1]:
            return None
        mask = np.asarray(shape.resize((int(width), height), Image.LANCZOS), dtype=np.float64) / 255
        centred = mask - mask.mean()
        full = np.fft.irfft2(self.spectrum * np.conj(np.fft.rfft2(centred, self.pixels.shape)), self.pixels.shape)
        match = full[:self.pixels.shape[0] - height + 1, :self.pixels.shape[1] - width + 1]
        n = width * height
        spread = _window_sums(self.squares, height, width) - _window_sums(self.sums, height, width) ** 2 / n
        score = match / np.sqrt(np.maximum(spread, n * 25) * (centred ** 2).sum())  # flat areas cannot match
        at = np.unravel_index(np.abs(score).argmax(), score.shape)
        return float(abs(score[at])), int(at[0]), int(at[1]), mask


def find(image_path, artwork_path):
    """What was found, or None when nothing fits.

    score    how well the shape fits (0-1)
    width    the logo's share of the page width
    dark     whether the logo is darker than what surrounds it
    background  brightness (0-255) behind the logo
    wordmark    the colour (r, g, b) of the lettering"""
    page, shape = _Page(image_path), _shape(artwork_path)
    best = None
    for width in np.unique(np.geomspace(45, PAGE_WIDTH * .7, 56).astype(int)):
        found = page.match(shape, int(width))
        if found and (best is None or found[0] > best[0]):
            best = (*found, int(width))
    if not best:
        return None
    score, y, x, mask, width = best
    height = mask.shape[0]
    window = page.pixels[y:y + height, x:x + width]
    logo, behind = window[mask > .8], window[mask < .1]
    if not logo.size or not behind.size:
        return None
    lettering = mask.copy()
    lettering[:, :int(width * .3)] = 0  # the globe sits on the left; the lettering is the rest
    colour = page.rgb[y:y + height, x:x + width][lettering > .9]
    return {"score": score, "width": width / PAGE_WIDTH, "dark": bool(np.median(logo) < np.median(behind)),
            "background": float(np.median(behind)), "wordmark": tuple(float(v) for v in np.median(colour, axis=0)) if colour.size else None}
