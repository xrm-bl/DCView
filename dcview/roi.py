"""
ROI handling in the HiPic style: up to 10 numbered ROIs (0-9) of type
rectangle, ellipse or line drawn on the image, with statistics and profiles.

Coordinates are those of the displayed image (after rotation / flip).
"""
import math

import numpy as np
import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui
from .i18n import tr

MAX_ROIS = 10
COLORS = ["#ffd400", "#00e5ff", "#ff4fd8", "#7CFC00", "#ff8c00",
          "#1e90ff", "#ff3b3b", "#c0c0ff", "#ffffff", "#00ff9c"]

# HiPic RemoteEx ROI type numbers (ImgRoiGet/Set); 7 = ellipse is a DCView extension
HIPIC_TYPE = {"point": 1, "line": 3, "rect": 4, "ellipse": 7}
TYPE_FROM_HIPIC = {1: "point", 3: "line", 4: "rect", 5: "rect", 6: "rect", 7: "ellipse"}
TYPE_LABEL = {"rect": tr("矩形"), "ellipse": tr("楕円"), "line": tr("ライン"), "point": tr("ポイント")}


def add_side_handles(item):
    """Handles at the middle of each side: dragging one changes only the width (left / right)
    or only the height (top / bottom); the opposite side stays where it is.
    On an ellipse these points lie on the outline (its leftmost, topmost ... points)."""
    item.addScaleHandle([0.5, 1], [0.5, 0])    # top / bottom edge -> height only
    item.addScaleHandle([0.5, 0], [0.5, 1])
    item.addScaleHandle([0, 0.5], [1, 0.5])    # left / right edge -> width only
    item.addScaleHandle([1, 0.5], [0, 0.5])


class _Ellipse(pg.EllipseROI):
    """Axis-aligned ellipse (rotation handle removed)."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        for h in list(self.getHandles()):
            if getattr(h, "typ", "") == "r":
                self.removeHandle(h)
        self.addScaleHandle([1, 1], [0, 0])
        self.addScaleHandle([0, 0], [1, 1])
        add_side_handles(self)


class _Point(pg.ROI):
    """One pixel, drawn as a cross whose size on the screen does not change with the zoom.
    The middle is left open so that the pixel itself stays visible."""
    GAP = 3        # screen pixels left open on each side of the centre (at least the pixel itself)
    ARM = 9        # length of each arm in screen pixels
    GRAB = 7       # half size of the area that can be clicked / dragged, in screen pixels

    def __init__(self, pos, **kw):
        super().__init__(pos, (1, 1), **kw)
        self.translateSnap = True

    def _unit(self):
        """Size of one screen pixel in image pixels (x, y)."""
        try:
            vx, vy = self.pixelVectors()
        except Exception:  # noqa: BLE001
            vx = vy = None
        if vx is None or vy is None:
            return 1.0, 1.0
        return (max(abs(vx.x()), abs(vx.y()), 1e-9), max(abs(vy.x()), abs(vy.y()), 1e-9))

    def _extent(self):
        ux, uy = self._unit()
        gx, gy = max(self.GAP * ux, 0.5 + 2 * ux), max(self.GAP * uy, 0.5 + 2 * uy)
        return gx, gy, gx + self.ARM * ux, gy + self.ARM * uy, ux, uy

    def boundingRect(self):
        gx, gy, ax, ay, ux, uy = self._extent()
        return QtCore.QRectF(0.5 - ax - 2 * ux, 0.5 - ay - 2 * uy, 2 * ax + 4 * ux, 2 * ay + 4 * uy)

    def shape(self):
        ux, uy = self._unit()
        sx, sy = max(self.GRAB * ux, 0.5), max(self.GRAB * uy, 0.5)
        p = QtGui.QPainterPath()
        p.addRect(QtCore.QRectF(0.5 - sx, 0.5 - sy, 2 * sx, 2 * sy))
        return p

    def viewTransformChanged(self):
        self.prepareGeometryChange()
        self.update()

    def paint(self, p, *args):
        gx, gy, ax, ay, _, _ = self._extent()
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, False)
        p.setPen(self.currentPen)
        L = QtCore.QLineF
        p.drawLines([L(0.5 - ax, 0.5, 0.5 - gx, 0.5), L(0.5 + gx, 0.5, 0.5 + ax, 0.5),
                     L(0.5, 0.5 - ay, 0.5, 0.5 - gy), L(0.5, 0.5 + gy, 0.5, 0.5 + ay)])


class RoiItem:
    def __init__(self, idx, kind, item, label, width=1, band=None):
        self.idx = idx
        self.kind = kind
        self.item = item
        self.label = label
        self.width = width             # line only: pixels averaged across the line
        self.band = band               # line only: outline of that width

    # geometry in image pixel coordinates
    def rect(self):
        """(x, y, dx, dy). For a line: start point and delta to end point."""
        if self.kind == "line":
            (x0, y0), (x1, y1) = self.endpoints()
            return x0, y0, x1 - x0, y1 - y0
        p, s = self.item.pos(), self.item.size()
        return p.x(), p.y(), s.x(), s.y()

    def endpoints(self):
        hs = self.item.getHandles()
        o = self.item.pos()
        return [(o.x() + h.pos().x(), o.y() + h.pos().y()) for h in hs[:2]]


class RoiManager(QtCore.QObject):
    changed = QtCore.Signal()          # geometry / list changed
    selectionChanged = QtCore.Signal(int)

    def __init__(self, viewbox):
        super().__init__()
        self.vb = viewbox
        self.rois = {}                 # idx -> RoiItem
        self.selected = None
        self.line_width = 1            # width given to new line ROIs
        self.visible = True            # ROIs drawn on the image (measurements go on when hidden)

    # ---------------------------------------------------------- creation
    def free_index(self):
        for i in range(MAX_ROIS):
            if i not in self.rois:
                return i
        return None

    def add(self, kind, x, y, dx, dy, idx=None, width=None):
        if idx is None:
            idx = self.free_index()
            if idx is None:
                return None
        if idx in self.rois:
            self.remove(idx)
        pen = pg.mkPen(COLORS[idx % len(COLORS)], width=2)
        hover = pg.mkPen(COLORS[idx % len(COLORS)], width=3)
        if kind == "line":
            item = pg.LineSegmentROI([(x, y), (x + dx, y + dy)], pen=pen, hoverPen=hover)
        elif kind == "ellipse":
            item = _Ellipse((x, y), (max(dx, 2), max(dy, 2)), pen=pen, hoverPen=hover,
                            removable=True)
        elif kind == "point":
            item = _Point((math.floor(x), math.floor(y)), pen=pen, hoverPen=hover)
        else:
            item = pg.RectROI((x, y), (max(dx, 1), max(dy, 1)), pen=pen, hoverPen=hover,
                              removable=True)
            item.addScaleHandle([0, 0], [1, 1])
            add_side_handles(item)
        if kind != "line":
            item.translateSnap = True
            item.scaleSnap = True
        item.setZValue(20)
        label = pg.TextItem(str(idx), color=COLORS[idx % len(COLORS)], anchor=(0, 1))
        label.setZValue(21)
        self.vb.addItem(item)
        self.vb.addItem(label)
        band = None
        if kind == "line":
            band = pg.PlotCurveItem(pen=pg.mkPen(COLORS[idx % len(COLORS)], width=1,
                                                 style=QtCore.Qt.PenStyle.DashLine))
            band.setZValue(19)
            self.vb.addItem(band, ignoreBounds=True)
        r = RoiItem(idx, kind, item, label,
                    width=max(1, int(width or self.line_width)) if kind == "line" else 1, band=band)
        for it in (item, label, band):
            if it is not None:
                it.setVisible(self.visible)
        self.rois[idx] = r
        item.sigRegionChanged.connect(lambda *_: self._moved(r))
        item.sigClicked.connect(lambda *_: self.select(idx))
        item.sigRemoveRequested.connect(lambda *_: self.remove(idx))
        item.setAcceptedMouseButtons(QtCore.Qt.MouseButton.LeftButton)
        self._moved(r)
        self.select(idx)
        return idx

    def add_default(self, kind, img_shape):
        h, w = img_shape
        if kind == "line":
            return self.add("line", w * 0.25, h * 0.5, w * 0.5, 0)
        return self.add(kind, int(w * 0.375), int(h * 0.375), int(w * 0.25), int(h * 0.25))

    def remove(self, idx):
        r = self.rois.pop(idx, None)
        if r is None:
            return
        self.vb.removeItem(r.item)
        self.vb.removeItem(r.label)
        if r.band is not None:
            self.vb.removeItem(r.band)
        if self.selected == idx:
            self.selected = next(iter(self.rois), None)
            self.selectionChanged.emit(-1 if self.selected is None else self.selected)
        self.changed.emit()

    def clear(self):
        for i in list(self.rois):
            self.remove(i)

    def select(self, idx):
        self.selected = idx
        for i, r in self.rois.items():
            w = 3 if i == idx else 1.5
            r.item.setPen(pg.mkPen(COLORS[i % len(COLORS)], width=w))
        self.selectionChanged.emit(idx)

    def set_visible(self, on):
        """Show / hide all ROIs on the image. Statistics and profiles are not affected."""
        self.visible = bool(on)
        for r in self.rois.values():
            for it in (r.item, r.label, r.band):
                if it is not None:
                    it.setVisible(self.visible)

    def set_geometry(self, idx, x, y, dx, dy):
        """Move / resize an existing ROI (typed coordinates)."""
        r = self.rois.get(idx)
        if r is None:
            return
        if r.kind == "line":
            self.add("line", x, y, dx, dy, idx=idx, width=r.width)
            return
        if r.kind == "point":
            r.item.setPos((math.floor(x), math.floor(y)))
            return
        r.item.setPos((x, y), update=False)
        r.item.setSize((dx, dy))

    def set_line_width(self, idx, width):
        """Width (pixels averaged across the line) of a line ROI; also used for new lines."""
        width = max(1, int(width))
        self.line_width = width
        r = self.rois.get(idx)
        if r is not None and r.kind == "line" and r.width != width:
            r.width = width
            self._moved(r)

    def _moved(self, r):
        x, y, dx, dy = r.rect()
        if r.kind == "point":
            r.label.setPos(x + 0.5, y + 0.5)       # number in the upper right corner of the cross
        else:
            r.label.setPos(x, y)
        if r.band is not None:
            length = math.hypot(dx, dy)
            if r.width > 1 and length > 0:
                nx, ny = -dy / length * r.width / 2.0, dx / length * r.width / 2.0
                r.band.setData([x + nx, x + dx + nx, x + dx - nx, x - nx, x + nx],
                               [y + ny, y + dy + ny, y + dy - ny, y - ny, y + ny])
            else:
                r.band.setData([], [])
        self.changed.emit()

    # ------------------------------------------------------- measurement
    @staticmethod
    def _bounds(x, y, dx, dy, shape):
        h, w = shape
        x0, y0 = int(math.floor(min(x, x + dx))), int(math.floor(min(y, y + dy)))
        x1, y1 = int(math.ceil(max(x, x + dx))), int(math.ceil(max(y, y + dy)))
        return max(0, x0), max(0, y0), min(w, x1), min(h, y1)

    def _ellipse_mask(self, x, y, dx, dy, bounds):
        """Mask of the ellipse inside `bounds`. The last few are kept: while live the same
        masks are needed for every frame (statistics, table, profile)."""
        key = (x, y, dx, dy, bounds)
        cache = self.__dict__.setdefault("_mask_cache", {})
        mask = cache.get(key)
        if mask is None:
            x0, y0, x1, y1 = bounds
            cx, cy = x + dx / 2.0, y + dy / 2.0
            rx, ry = max(abs(dx) / 2.0, 0.5), max(abs(dy) / 2.0, 0.5)
            u = ((np.arange(x0, x1) + 0.5 - cx) / rx) ** 2          # one row and one column,
            v = ((np.arange(y0, y1) + 0.5 - cy) / ry) ** 2          # not a full coordinate grid
            mask = v[:, None] + u[None, :] <= 1.0
            if len(cache) >= 16:
                cache.clear()
            cache[key] = mask
        return mask

    def region_values(self, img, kind, x, y, dx, dy):
        """Pixel values inside a rect / ellipse / point. Returns (values, (x0,y0,x1,y1), mask)."""
        if kind == "point":
            xi, yi = int(x), int(y)
            if 0 <= yi < img.shape[0] and 0 <= xi < img.shape[1]:
                return img[yi:yi + 1, xi:xi + 1].ravel(), (xi, yi, xi + 1, yi + 1), None
            return np.empty(0), None, None
        x0, y0, x1, y1 = self._bounds(x, y, dx, dy, img.shape)
        if x1 <= x0 or y1 <= y0:
            return np.empty(0), None, None
        sub = img[y0:y1, x0:x1]
        if kind == "ellipse":
            mask = self._ellipse_mask(x, y, dx, dy, (x0, y0, x1, y1))
            return sub[mask], (x0, y0, x1, y1), mask
        return sub.ravel(), (x0, y0, x1, y1), None

    def stats_for(self, img, kind, x, y, dx, dy, width=1):
        if kind == "line":
            v = line_samples(img, x, y, x + dx, y + dy, width)[1]
        elif kind == "rect":
            x0, y0, x1, y1 = self._bounds(x, y, dx, dy, img.shape)
            v = img[y0:y1, x0:x1]                # a view: no copy of the region
        else:
            v, _, _ = self.region_values(img, kind, x, y, dx, dy)
        if v.size == 0:
            return None
        # computed on the image's own type (no float copy); sums and means in float64
        return dict(mean=float(v.mean(dtype=np.float64)), sd=float(v.std(dtype=np.float64)),
                    min=float(v.min()), max=float(v.max()), sum=float(v.sum(dtype=np.float64)),
                    n=int(v.size), argmax=int(np.argmax(v)))

    def stats(self, img, idx):
        r = self.rois.get(idx)
        if r is None:
            return None
        return self.stats_for(img, r.kind, *r.rect(), width=r.width)

    def profile(self, img, idx, mode="auto"):
        """Returns (x, y, label) or None.
        mode: 'auto' | 'horizontal' | 'vertical'"""
        r = self.rois.get(idx)
        if r is None:
            return None
        if r.kind == "point":
            return None                            # one pixel: its value is in the statistics
        x, y, dx, dy = r.rect()
        if r.kind == "line":
            d, v = line_profile(img, x, y, x + dx, y + dy, r.width)
            return d, v, (tr("ライン") if r.width <= 1 else tr("ライン（幅 {0} 画素の平均）").format(r.width))
        x0, y0, x1, y1 = self._bounds(x, y, dx, dy, img.shape)
        if x1 <= x0 or y1 <= y0:
            return None
        mask = self._ellipse_mask(x, y, dx, dy, (x0, y0, x1, y1)) if r.kind == "ellipse" else None
        sub = img[y0:y1, x0:x1]
        axis = 1 if mode == "vertical" else 0
        if mask is None:
            prof = sub.mean(axis=axis, dtype=np.float64)
        else:       # mean of the pixels inside the ellipse; NaN where a row / column has none
            total = np.sum(sub, axis=axis, dtype=np.float64, where=mask)
            count = np.count_nonzero(mask, axis=axis)
            with np.errstate(invalid="ignore", divide="ignore"):
                prof = np.where(count > 0, total / count, np.nan)
        if mode == "vertical":
            return np.arange(y0, y1), prof, tr("垂直積算（行ごとの平均）")
        return np.arange(x0, x1), prof, tr("水平積算（列ごとの平均）")


def centroid(sub, mask=None, threshold=0.0):
    """Intensity-weighted centre of `sub`: (cx, cy, total weight, pixels used), or None when no
    pixel has a weight. Weight of a pixel = value - threshold, 0 when that is not positive
    (and outside `mask`). cx, cy are pixel indices inside `sub` (0 = centre of the first pixel)."""
    if sub.size == 0:
        return None
    if threshold == 0 and mask is None and sub.dtype.kind == "u":
        w = sub                                    # nothing to subtract or clip: no copy
        n = int(np.count_nonzero(sub))
    else:
        w = sub.astype(np.float64) - float(threshold)
        np.maximum(w, 0, out=w)
        if mask is not None:
            w[~mask] = 0
        n = int(np.count_nonzero(w))
    col = w.sum(axis=0, dtype=np.float64)
    row = w.sum(axis=1, dtype=np.float64)
    total = float(col.sum())
    if n == 0 or not total > 0:
        return None
    cx = float(np.dot(col, np.arange(col.size)) / total)
    cy = float(np.dot(row, np.arange(row.size)) / total)
    return cx, cy, total, n


def line_profile(img, x0, y0, x1, y1, width=1):
    """Bilinear-interpolated profile along a line, one sample per pixel length.
    width > 1: mean of `width` parallel lines one pixel apart, centred on the line.
    Returns (distance, values)."""
    d, v = line_samples(img, x0, y0, x1, y1, width)
    return d, (v[0] if v.shape[0] == 1 else v.mean(axis=0))


def line_samples(img, x0, y0, x1, y1, width=1):
    """Samples of a line `width` pixels wide: (distance[n], values[width, n])."""
    length = math.hypot(x1 - x0, y1 - y0)
    n = max(int(round(length)) + 1, 2)
    t = np.linspace(0.0, 1.0, n)
    width = max(1, int(width))
    off = np.arange(width) - (width - 1) / 2.0          # offsets across the line
    if length > 0:
        nx, ny = -(y1 - y0) / length, (x1 - x0) / length
    else:
        nx, ny = 0.0, 1.0
    # pixel centres are at +0.5 in display coordinates
    xs = (x0 + t * (x1 - x0) - 0.5)[None, :] + off[:, None] * nx
    ys = (y0 + t * (y1 - y0) - 0.5)[None, :] + off[:, None] * ny
    h, w = img.shape
    xs = np.clip(xs, 0, w - 1)
    ys = np.clip(ys, 0, h - 1)
    xi = np.floor(xs).astype(int)
    yi = np.floor(ys).astype(int)
    xi1 = np.minimum(xi + 1, w - 1)
    yi1 = np.minimum(yi + 1, h - 1)
    fx, fy = xs - xi, ys - yi
    a = img[yi, xi] * (1 - fx) + img[yi, xi1] * fx
    b = img[yi1, xi] * (1 - fx) + img[yi1, xi1] * fx
    return t * length, a * (1 - fy) + b * fy


def write_hipic_profile(path, xs, ys, roi_rect, ptype):
    """Write a profile in the HiPic profile file format (*.prf, see HiPic manual appendix).
    ptype: 1=line, 2=integrated horizontal, 3=integrated vertical."""
    x, y, dx, dy = roi_rect
    with open(path, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(';"HiPic 6.2 Profile"\n')
        f.write(';"DCView"\n')
        f.write(f";{int(x)},{int(y)},{int(x + dx)},{int(y + dy)}\n")
        f.write(f";{len(xs)},0,{ptype}\n")
        f.write(';1,1,"pixel",""\n')
        for a, b in zip(xs, ys):
            f.write(f"{a:g},{b:.6g}\n")
