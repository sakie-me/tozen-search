#!/usr/bin/env python3
# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""Removes Tozen Search and gives the Meta key back to what it opened before.

    python3 uninstall.py         keeps the settings
    python3 uninstall.py --all   removes them too
"""
import sys

sys.dont_write_bytecode = True
import install  # noqa: E402

if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--all"]):
        sys.exit(__doc__)
    sys.exit(install.main(lambda: install.uninstall(everything="--all" in sys.argv)))
