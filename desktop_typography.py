"""Private registration of the bundled Inter desktop fonts on Windows."""
import os
from pathlib import Path


def font_family():
    if os.name != "nt":
        return "TkDefaultFont"

    import ctypes
    from ctypes import wintypes

    register = ctypes.windll.gdi32.AddFontResourceExW
    register.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.LPVOID)
    register.restype = ctypes.c_int
    fonts = Path(__file__).resolve().parent / "assets" / "fonts"
    regular = register(str(fonts / "Inter-Regular.ttf"), 0x10, None)  # FR_PRIVATE
    if not regular:
        return "Segoe UI"
    register(str(fonts / "Inter-Bold.ttf"), 0x10, None)
    return "Inter"


FONT = font_family()

