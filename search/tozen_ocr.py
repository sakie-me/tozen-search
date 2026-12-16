#!/usr/bin/env python3
# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""Text of one image, for the content index (Recoll calls it, see content_index.py).
Images too small to hold readable text (icons, buttons) are skipped: the OCR found nothing
useful in them, only noise and work (an Android SDK alone holds over 6,000 icons). The rest goes to
Recoll's own OCR script, which keeps its results in a cache."""
import os
import sys

MIN_SIDE = 100   # pixels: below this on both sides, no line of text is readable
RCLOCR = "/usr/share/recoll/filters/rclocr.py"

try:
    from PIL import Image
    with Image.open(sys.argv[1]) as im:   # reads the header only
        if max(im.size) < MIN_SIDE:
            sys.exit(0)
except Exception:
    pass   # unknown size: let the OCR try
os.execv(sys.executable, [sys.executable, RCLOCR, sys.argv[1]])
