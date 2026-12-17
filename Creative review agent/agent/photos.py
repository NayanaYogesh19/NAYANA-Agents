"""Is the picture on file for a person used in this creative?

It compares two pictures pixel by pixel, the way the logo is found. It does not recognise faces: a different photo of
the same person does not match."""
import numpy as np
from PIL import Image

from .logo import _Page

SAME = .80  # correlation at or above this is the same picture
PAGE = 360  # pages are compared at this width, which is plenty for a photo


def _crops(path):
    """The middle of the stored photo, so a removed background or a round or tight crop still matches."""
    img = Image.open(path).convert("L")
    w, h = img.size
    for left, top, right, bottom in ((.27, .15, .73, .68), (.33, .22, .67, .55)):
        yield img.crop((int(w * left), int(h * top), int(w * right), int(h * bottom)))


def _best(page, template):
    best = (0.0, 0)

    def look(width):
        nonlocal best
        found = width >= 14 and page.match(template, int(width))
        if found and found[0] > best[0]:
            best = (found[0], int(width))

    for width in np.unique(np.geomspace(16, 250, 36).astype(int)):
        look(width)
        if best[0] >= .95:
            return best[0]
    centre = best[1]
    for width in range(centre - 4, centre + 5):  # the sizes in between
        look(width)
    return best[0]


def used(image_paths, photos):
    """The ids, out of {id: photo path}, whose stored photo appears on any page."""
    pages = [_Page(p, PAGE) for p in image_paths]
    found = set()
    for person, path in photos.items():
        first, tighter = _crops(path)
        for page in pages:
            score = _best(page, first)
            # the tighter crop is only worth trying when the first one came close (a round or tight cut-out)
            if score >= SAME or (score >= .45 and _best(page, tighter) >= SAME):
                found.add(person)
                break
    return found
