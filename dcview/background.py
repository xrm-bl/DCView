"""
Background subtraction for the display:

    result = image + offset - count x background,  values below 0 become 0

The background is one image file (TIFF or HiPic ITEX .img, 8 / 16 / 32 bit integers) with
the same pixel size as the displayed image, i.e. after software binning and rotation —
an image saved with "Save current image" fits. `count` is the number of frames in the
image (analog integration as a sum), so the clipping at 0 happens once, on the sum.
"""
import os
import re

import numpy as np
import tifffile

from .hisfile import read_img
from .i18n import tr


class Background:
    def __init__(self, img, path, exposure_s=None):
        self.img = img                  # 2-D unsigned integers
        self.path = path
        self.exposure_s = exposure_s    # from the status text of an IMG file, else None
        self.min, self.max, self.mean = int(img.min()), int(img.max()), float(img.mean())
        self._key = None
        self._lo = self._wide = None

    @property
    def shape(self):
        return self.img.shape

    def subtract(self, img, offset=0, count=1):
        """max(img + offset - count * background, 0) as a new array of img's dtype."""
        if not np.issubdtype(img.dtype, np.integer):
            return np.clip(img - self.img.astype(np.float64) * count + offset, 0, None).astype(img.dtype)
        top = np.iinfo(img.dtype).max
        key = (img.dtype.str, int(offset), int(count))
        if key != self._key:
            t = self.img.astype(np.int64) * int(count) - int(offset)    # amount to take away
            self._lo = np.clip(t, 0, top).astype(img.dtype)
            # an offset larger than the background raises pixels: needs the slow signed path
            self._wide = t if int(t.min()) < 0 else None
            self._key = key
        if self._wide is None:
            out = np.maximum(img, self._lo)     # two passes in the image's own type
            out -= self._lo
            return out
        d = img.astype(np.int64)
        d -= self._wide
        np.clip(d, 0, top, out=d)
        return d.astype(img.dtype)


def _exposure_from_status(text):
    """Exposure time [s] from a HiPic / DCView status text ('ExposureTime=10 ms'), or None."""
    m = re.search(r'ExposureTime="?\s*([0-9.eE+-]+)\s*(us|µs|ms|s)?', text or "")
    if not m:
        return None
    try:
        v = float(m.group(1))
    except ValueError:
        return None
    return v * {"us": 1e-6, "µs": 1e-6, "ms": 1e-3, "s": 1.0}.get(m.group(2) or "ms", 1e-3)


def load(path):
    """Read a background image. Raises OSError / ValueError with a text for the user."""
    exposure = None
    if os.path.splitext(path)[1].lower() == ".img":
        img, comment, _, _ = read_img(path)
        exposure = _exposure_from_status(comment)
    else:
        try:
            img = tifffile.imread(path)
        except OSError:
            raise
        except Exception as e:  # noqa: BLE001  (tifffile raises its own error types)
            raise ValueError(str(e)) from e
        img = np.asarray(img)
        while img.ndim > 2 and img.shape[0] == 1:      # a single page stored as a stack
            img = img[0]
    if img.ndim != 2:
        raise ValueError(tr("1枚のグレースケール画像ではありません（{0}）").format(
            " × ".join(str(n) for n in img.shape)))
    if not np.issubdtype(img.dtype, np.integer):
        raise ValueError(tr("整数の画像（8／16／32ビット）だけ使えます（{0}）").format(img.dtype))
    if np.issubdtype(img.dtype, np.signedinteger):
        if int(img.min()) < 0:
            raise ValueError(tr("負の値を含む画像は使えません"))
        img = img.astype(np.dtype(f"u{img.dtype.itemsize}"))
    return Background(np.ascontiguousarray(img), path, exposure)
