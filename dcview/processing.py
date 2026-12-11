"""
Per-frame processing shared by display, recording and saving:

    raw frame -> software binning (sum) -> rotation / flips -> optional ROI crop

A FrameProcessor is an immutable snapshot of these settings, so a recording keeps the
settings it was started with even if the user changes them while it runs. It is safe to
call from several worker threads at once (numpy releases the GIL for the heavy work).
"""
import numpy as np

BIN_FACTORS_H = (1, 2, 4, 8, 16, 32, 64)   # horizontal software binning
BIN_FACTORS_V = (1, 2, 4, 8, 16)           # vertical software binning
BIN_FACTORS = BIN_FACTORS_V                # (kept for compatibility)


def soft_bin(img, bx, by):
    """Sum bx x by blocks (powers of two). Remainder pixels at the right / bottom edge are
    dropped. The result has the input dtype and is clipped at its maximum
    (uint16: 65535, uint32: 2**32-1)."""
    if bx == 1 and by == 1:
        return img
    h, w = img.shape
    H, W = h // by * by, w // bx * bx
    if H == 0 or W == 0:
        raise ValueError(f"image {w}x{h} is smaller than the binning {bx}x{by}")
    wide = np.uint64 if img.dtype.itemsize >= 4 else np.uint32
    s = img[:H, :W]
    if by == 1 and bx >= 4:
        # wide horizontal binning only: one reshape-sum is several times faster than
        # repeated halving (e.g. 32 x 1 on 4096 x 2304: ~3 ms instead of ~11 ms)
        s = s.reshape(H, W // bx, bx).sum(axis=2, dtype=wide)
        np.minimum(s, np.iinfo(img.dtype).max, out=s)
        return s.astype(img.dtype)
    converted = False
    while by > 1:                      # rows first: contiguous memory, fastest
        a, b = s[0::2, :], s[1::2, :]
        s = (a.astype(wide) if not converted else a) + b
        converted = True
        by //= 2
    if not converted:
        s = s.astype(wide)
    while bx > 1:
        s = s[:, 0::2] + s[:, 1::2]
        bx //= 2
    top = np.iinfo(img.dtype).max
    np.minimum(s, top, out=s)
    return s.astype(img.dtype)


def bin_mask(mask, bx, by):
    """Saturation mask after binning: a binned pixel is saturated if any of its pixels is."""
    if bx == 1 and by == 1:
        return mask
    h, w = mask.shape
    H, W = h // by * by, w // bx * bx
    return mask[:H, :W].reshape(H // by, by, W // bx, bx).any(axis=(1, 3))


class FrameProcessor:
    def __init__(self, bx=1, by=1, rotation=0, flip_h=False, flip_v=False, crop=None):
        self.bx, self.by = int(bx), int(by)
        self.rotation = int(rotation) % 360
        self.flip_h, self.flip_v = bool(flip_h), bool(flip_v)
        self.crop = tuple(int(v) for v in crop) if crop else None    # x, y, w, h (output coords)

    # ---- description
    @property
    def identity(self):
        return (self.bx == 1 and self.by == 1 and not self.rotation and not self.flip_h
                and not self.flip_v and self.crop is None)

    def with_crop(self, crop):
        return FrameProcessor(self.bx, self.by, self.rotation, self.flip_h, self.flip_v, crop)

    def without_crop(self):
        return self.with_crop(None)

    def out_shape(self, raw_shape):
        h, w = raw_shape
        h, w = h // self.by, w // self.bx
        if self.rotation in (90, 270):
            h, w = w, h
        if self.crop:
            return self.crop[3], self.crop[2]
        return h, w

    def meta(self):
        return dict(soft_binning=[self.bx, self.by], rotation=self.rotation,
                    flip_h=self.flip_h, flip_v=self.flip_v,
                    roi_crop=list(self.crop) if self.crop else None)

    # ---- processing
    def _orient(self, img):
        if self.rotation:
            img = np.rot90(img, k=-(self.rotation // 90))     # clockwise
        if self.flip_h:
            img = img[:, ::-1]
        if self.flip_v:
            img = img[::-1, :]
        return img

    def __call__(self, img):
        if self.identity:
            return img
        out = self._orient(soft_bin(img, self.bx, self.by))
        if self.crop:
            x, y, w, h = self.crop
            out = out[y:y + h, x:x + w]
        return np.ascontiguousarray(out)

    def mask(self, mask):
        """Same geometry for a boolean mask (binning = any)."""
        out = self._orient(bin_mask(mask, self.bx, self.by))
        if self.crop:
            x, y, w, h = self.crop
            out = out[y:y + h, x:x + w]
        return np.ascontiguousarray(out)
