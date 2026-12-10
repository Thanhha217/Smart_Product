"""BiRefNet foreground mask + crop of catalogue pictures, for the Marqo picture index only.

Copied from the offline evaluation that measured the shipped configuration (ranking_system/evaluation/
image_backbone_eval.py, branch feature/image-crop-index-only: crop_box, crop_on_white, birefnet_input,
birefnet_mask; docs/research/image-backbone-eval.md §1, §9), so the production index is built exactly
as measured. Only catalogue pictures are cropped (once, when the index is built); a user's photo is
embedded uncropped: BiRefNet takes ~7.8 s per picture on CPU, too slow for a live query.

Mask model: BiRefNet-general (MIT, https://github.com/ZhengPeng7/BiRefNet), the ONNX export rembg ships
as `birefnet-general` (release v0.0.0 BiRefNet-general-epoch_244.onnx), run with onnxruntime alone.
Pre/post-processing re-implement rembg 2.0.67 sessions/birefnet_general.py + sessions/base.py::normalize.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

BIREFNET_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/BiRefNet-general-epoch_244.onnx"
BIREFNET_MD5 = "7a35a0141cbbc80de11d9c9a28f52697"
BIREFNET_SHA256 = "58f621f00f5d756097615970a88a791584600dcf7c45b18a0a6267535a1ebd3c"
BIREFNET_SIZE = (1024, 1024)

# crop parameters, fixed before the first evaluation run (pre-registration) -- do not tune
MASK_THRESHOLD = 128          # mask byte value counted as foreground (0.5)
CROP_MARGIN = 0.04            # of the box side, each side
MIN_FOREGROUND = 0.01         # below this share of the picture the original picture is used

CROP_PARAMS = {"mask_threshold": MASK_THRESHOLD, "crop_margin": CROP_MARGIN, "min_foreground": MIN_FOREGROUND,
               "background": "white", "pad": "centred white square", "mask_input_size": list(BIREFNET_SIZE)}


def crop_box(mask, threshold: int = MASK_THRESHOLD, margin: float = CROP_MARGIN,
             min_foreground: float = MIN_FOREGROUND):
    """(left, top, right, bottom) of the foreground of a 2-D uint8 mask, widened by `margin` of the
    box side on each side and clipped to the picture; None when the foreground covers less than
    `min_foreground` of the picture (the caller then keeps the original picture)."""
    import numpy as np
    m = np.asarray(mask) >= threshold
    h, w = m.shape
    if m.sum() < min_foreground * h * w:
        return None
    rows, cols = np.where(m.any(axis=1))[0], np.where(m.any(axis=0))[0]
    top, bottom, left, right = int(rows[0]), int(rows[-1]) + 1, int(cols[0]), int(cols[-1]) + 1
    dx, dy = round((right - left) * margin), round((bottom - top) * margin)
    return max(0, left - dx), max(0, top - dy), min(w, right + dx), min(h, bottom + dy)


def crop_on_white(picture, mask):
    """Picture composited over white with the soft mask, cut to crop_box, padded to a white square.
    Returns (PIL RGB picture, cropped: bool)."""
    from PIL import Image
    rgb = picture.convert("RGB")
    box = crop_box(mask)
    if box is None:
        return rgb, False
    alpha = mask if isinstance(mask, Image.Image) else Image.fromarray(mask)
    white = Image.new("RGB", rgb.size, (255, 255, 255))
    comp = Image.composite(rgb, white, alpha.convert("L").resize(rgb.size)).crop(box)
    side = max(comp.size)
    square = Image.new("RGB", (side, side), (255, 255, 255))
    square.paste(comp, ((side - comp.size[0]) // 2, (side - comp.size[1]) // 2))
    return square, True


def birefnet_input(picture, size=BIREFNET_SIZE, mean=(0.485, 0.456, 0.406), std=(0.229, 0.224, 0.225)):
    """rembg BaseSession.normalize: RGB, Lanczos resize, divide by the picture's max, ImageNet mean/std, NCHW."""
    import numpy as np
    from PIL import Image
    im = np.array(picture.convert("RGB").resize(size, Image.Resampling.LANCZOS)).astype("float64")
    im = im / max(np.max(im), 1e-6)
    im = (im - np.array(mean)) / np.array(std)
    return np.expand_dims(im.transpose((2, 0, 1)), 0).astype(np.float32)


def birefnet_mask(output, picture_size):
    """rembg BiRefNetSessionGeneral.predict: sigmoid, min-max to 0..255, Lanczos resize to the picture."""
    import numpy as np
    from PIL import Image
    pred = 1 / (1 + np.exp(-output[:, 0, :, :]))
    pred = (pred - pred.min()) / max(pred.max() - pred.min(), 1e-12)
    mask = Image.fromarray((np.squeeze(pred) * 255).astype("uint8"), mode="L")
    return mask.resize(picture_size, Image.Resampling.LANCZOS)


def file_digests(path: Path) -> tuple[str, str]:
    """(md5, sha256) of a file, read once."""
    md5, sha = hashlib.md5(), hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            md5.update(chunk)
            sha.update(chunk)
    return md5.hexdigest(), sha.hexdigest()


class MaskModel:
    """BiRefNet-general ONNX on CPU onnxruntime, opened on first use (most runs only read cached masks)."""

    def __init__(self, model_file: Path, threads: int = 4, session_factory=None):
        self.model_file, self.threads = Path(model_file), threads
        self._factory = session_factory
        self._session = None
        self.md5 = self.sha256 = None
        self.onnxruntime_version = None

    def verify(self) -> None:
        """md5 + sha256 of the model file against the pinned ones (SystemExit otherwise)."""
        if self.sha256 is not None:
            return
        md5, sha = file_digests(self.model_file)
        if md5 != BIREFNET_MD5 or sha != BIREFNET_SHA256:
            raise SystemExit(f"{self.model_file}: md5 {md5} / sha256 {sha} is not rembg's birefnet-general "
                             f"({BIREFNET_MD5} / {BIREFNET_SHA256})")
        self.md5, self.sha256 = md5, sha
        try:
            import onnxruntime as ort
            self.onnxruntime_version = ort.__version__
        except ImportError:
            pass

    def _open(self):
        if self._session is not None:
            return
        self.verify()
        if self._factory is not None:
            self._session = self._factory(str(self.model_file))
            return
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.intra_op_num_threads = self.threads
        options.inter_op_num_threads = 1
        self._session = ort.InferenceSession(str(self.model_file), sess_options=options,
                                             providers=["CPUExecutionProvider"])
        self.onnxruntime_version = ort.__version__

    def mask(self, picture):
        """Soft mask (PIL 'L', picture size) of a PIL picture, as image_backbone_eval cmd_masks computes it."""
        self._open()
        rgb = picture.convert("RGB")
        name = self._session.get_inputs()[0].name
        return birefnet_mask(self._session.run(None, {name: birefnet_input(rgb)})[0], rgb.size)
