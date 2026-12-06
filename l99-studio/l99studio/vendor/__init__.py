"""Bundled, unmodified protocol code from gavindi/Aula_L99_Linux (GPL-2.0).

Upstream: https://github.com/gavindi/Aula_L99_Linux
Commit:   30f170afa1757b26ff038b46c8eda19e8b340e42 (2026-10-23)
Files:    tools/aula_l99_hacky/{protocol,device}.py, tools/aula_l99_screen/*,
          tools/aula_l99_gui/audio_spectrum.py
"""
import os
import sys

VENDOR_DIR = os.path.dirname(os.path.abspath(__file__))
if VENDOR_DIR not in sys.path:
    sys.path.insert(0, VENDOR_DIR)
