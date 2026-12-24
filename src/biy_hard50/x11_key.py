#!/usr/bin/env python3
"""Send deterministic synthetic key taps to an X11 display.

This is a bootstrap/debugging fallback for the native game process. Benchmark
plan actions are sent through the Lua bridge; they must not depend on desktop
key-repeat timing.
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import os
import sys
import time


def _load(name: str) -> ctypes.CDLL:
    path = ctypes.util.find_library(name)
    if not path:
        raise RuntimeError(f"required shared library not found: {name}")
    return ctypes.CDLL(path)


def send_key(display_name: str | None, key_name: str, hold_seconds: float = 0.025) -> None:
    x11 = _load("X11")
    xtst = _load("Xtst")

    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    x11.XStringToKeysym.argtypes = [ctypes.c_char_p]
    x11.XStringToKeysym.restype = ctypes.c_ulong
    x11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    x11.XKeysymToKeycode.restype = ctypes.c_uint
    x11.XFlush.argtypes = [ctypes.c_void_p]
    xtst.XTestFakeKeyEvent.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.c_int,
        ctypes.c_ulong,
    ]
    xtst.XTestFakeKeyEvent.restype = ctypes.c_int

    encoded_display = display_name.encode() if display_name else None
    display = x11.XOpenDisplay(encoded_display)
    if not display:
        shown = display_name or os.environ.get("DISPLAY") or "<default>"
        raise RuntimeError(f"could not open X11 display {shown}")

    try:
        keysym = x11.XStringToKeysym(key_name.encode())
        if keysym == 0:
            raise ValueError(f"unknown X11 keysym: {key_name}")
        keycode = x11.XKeysymToKeycode(display, keysym)
        if keycode == 0:
            raise RuntimeError(f"no keycode for X11 keysym: {key_name}")

        if xtst.XTestFakeKeyEvent(display, keycode, 1, 0) == 0:
            raise RuntimeError(f"XTest failed while pressing {key_name}")
        x11.XFlush(display)
        time.sleep(hold_seconds)
        if xtst.XTestFakeKeyEvent(display, keycode, 0, 0) == 0:
            raise RuntimeError(f"XTest failed while releasing {key_name}")
        x11.XFlush(display)
    finally:
        x11.XCloseDisplay(display)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("keys", nargs="+", help="X11 keysyms, e.g. Return Escape")
    parser.add_argument("--display", help="X11 display; defaults to $DISPLAY")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--interval", type=float, default=0.25)
    parser.add_argument(
        "--hold",
        type=float,
        default=0.025,
        help="seconds to hold each key before releasing it",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    if args.repeat < 1:
        raise ValueError("--repeat must be positive")
    if args.interval < 0:
        raise ValueError("--interval must be non-negative")
    if args.hold < 0:
        raise ValueError("--hold must be non-negative")

    display = args.display or os.environ.get("DISPLAY")
    for index in range(args.repeat):
        for key in args.keys:
            send_key(display, key, args.hold)
            time.sleep(args.interval)
        if index + 1 < args.repeat:
            time.sleep(args.interval)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
