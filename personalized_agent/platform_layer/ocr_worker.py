"""RapidOCR, in a process of its own (the user, 2026-12-22: "那这样吧 ... 读控件慢就走ocr"; Windows' own OCR not
needed - the application reads Chinese and English, RapidOCR reads both in one model).

MEASURED ON A KNOWN PAGE (2026-12-22, 40 lines of Chinese and English, prose and 12.5 px monospace, at 100 % and
150 %): Windows' own OCR 70-75 % of the characters right, 2-3 lines whole; RapidOCR as it comes 86-90 %; with its
direction check off (`use_cls` - a line on a screen is never upside down, and the check turned good lines over)
98.7-98.9 %, 29-36 lines whole. Its memory peaked with the picture its detection read: 320 MB at 100 %, 580 MB at
150 % - the detection's picture at most DETECT_SIDE on its longer side (the recognition still reading each line cut
from the picture as it is), 220-230 MB, the accuracy the same, 4-5 s a screen on two threads (the user: "能降到
200-300吗").

It runs here, in a child started when there is a picture to read and ended when none has come for a while
(platform_layer/rapid_ocr.py) - the memory goes with it. Below normal priority: a reading waits, the user does not.

Run as a script, by its path, so it needs nothing from the package. One request a line on stdin, one answer a line
on stdout:

    -> {"path": "C:/.../picture.png"}
    <- {"lines": [["text", x, y, w, h], ...], "ms": 4100}

The first line it writes says whether the model loaded. End of input ends it.
"""

from __future__ import annotations

import json
import os
import sys
import time

if sys.platform == "win32":     # no WMI for `platform` - see personalized_agent/__init__.py (run as a file, not by it)
    sys.modules.setdefault("_wmi", None)

#: The detection's picture at most this on its longer side (above).
DETECT_SIDE = 800
#: Threads for each model: two kept the speed of four (2026-12-22) and leave the rest to the user.
THREADS = 2


def _below_normal() -> None:
    if sys.platform.startswith("win"):
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), 0x4000)   # BELOW_NORMAL_PRIORITY_CLASS
        except Exception:
            pass
    else:
        try:
            os.nice(10)
        except Exception:
            pass


def _engine():
    from rapidocr_onnxruntime import RapidOCR
    from rapidocr_onnxruntime.ch_ppocr_det import text_detect
    from rapidocr_onnxruntime.ch_ppocr_det.utils import DetPreProcess

    # Its own "max" picks 960, 1500 or 2000 by the picture's size: the side is held to DETECT_SIDE here.
    def _held(self, _max_wh):
        return DetPreProcess(DETECT_SIDE, "max", self.mean, self.std)

    text_detect.TextDetector.get_preprocess = _held
    return RapidOCR(use_cls=False, intra_op_num_threads=THREADS, inter_op_num_threads=1,
                    det_limit_type="max", det_limit_side_len=DETECT_SIDE)


def _say(answer: dict) -> None:
    # ASCII ALONE ON THE PIPE: its Chinese as \\u escapes - a pipe's own encoding on Windows is the system's code page,
    # which has no Chinese (2026-12-22, measured: every picture with Chinese failed to be said).
    sys.stdout.write(json.dumps(answer, ensure_ascii=True) + "\n")
    sys.stdout.flush()


def serve() -> int:
    _below_normal()
    try:
        engine = _engine()
    except Exception as exc:
        _say({"ready": False, "error": f"{type(exc).__name__}: {str(exc)[:300]}"})
        return 1
    _say({"ready": True})
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        began = time.perf_counter()
        try:
            asked = json.loads(line)
            result, _elapsed = engine(str(asked["path"]))
            lines = []
            for box, text, _score in result or []:
                xs = [float(point[0]) for point in box]
                ys = [float(point[1]) for point in box]
                lines.append([str(text), int(min(xs)), int(min(ys)),
                              int(max(xs) - min(xs)), int(max(ys) - min(ys))])
            _say({"lines": lines, "ms": int((time.perf_counter() - began) * 1000)})
        except Exception as exc:
            _say({"error": f"{type(exc).__name__}: {str(exc)[:300]}"})
    return 0


if __name__ == "__main__":
    sys.exit(serve())
