# -*- coding: utf-8 -*-
"""Compatibility entry point; maintained behavior/artifact verifier lives in tools."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from local.tools.verify_release import main

if __name__ == "__main__":
    main()
