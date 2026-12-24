"""Fail-closed X11 client discovery and geometry normalization.

The pinned Linux game creates an 854x480 X11 client and then asks SDL for a
fullscreen 1280x720 framebuffer.  Under the benchmark's deliberately bare
Xvfb server there is no window manager to apply that fullscreen request, so
the larger framebuffer is otherwise clipped through the smaller client.

This module talks directly to libX11 through :mod:`ctypes`.  It intentionally
supports the narrow display contract owned by the native harness: the game
client must be a direct child of the Xvfb root, carry the launched process's
``_NET_WM_PID``, have no border, and be the sole mapped PID match.  Unexpected
desktop/window-manager layouts fail closed instead of selecting a window by
title or resizing an unrelated client.
"""

from __future__ import annotations

from dataclasses import dataclass
import ctypes
import ctypes.util
import re
import time
from typing import Protocol


_XA_CARDINAL = 6
_IS_VIEWABLE = 2
_SUCCESS = 0
_SCREEN_RE = re.compile(r"^([1-9][0-9]*)x([1-9][0-9]*)x([1-9][0-9]*)$")


class X11ClientError(RuntimeError):
    """The owned Xvfb client could not be identified or normalized safely."""


@dataclass(frozen=True, slots=True)
class X11ClientWindow:
    """Verified root-relative client geometry for one mapped X11 window."""

    window_id: int
    pid: int
    x: int
    y: int
    width: int
    height: int
    border_width: int

    @property
    def imagemagick_id(self) -> str:
        return f"0x{self.window_id:x}"


def parse_xvfb_screen_size(screen: str) -> tuple[int, int]:
    """Return the pixel dimensions from the harness's strict Xvfb screen form."""

    if not isinstance(screen, str):
        raise ValueError("Xvfb screen must be a WIDTHxHEIGHTxDEPTH string")
    match = _SCREEN_RE.fullmatch(screen)
    if match is None:
        raise ValueError("Xvfb screen must be a WIDTHxHEIGHTxDEPTH string")
    return int(match.group(1)), int(match.group(2))


_X_ERROR_HANDLER = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)


class _XWindowAttributes(ctypes.Structure):
    # XWindowAttributes from Xlib.h.  Field order and native C integer widths
    # matter because XGetWindowAttributes fills this structure in libX11.
    _fields_ = [
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("width", ctypes.c_int),
        ("height", ctypes.c_int),
        ("border_width", ctypes.c_int),
        ("depth", ctypes.c_int),
        ("visual", ctypes.c_void_p),
        ("root", ctypes.c_ulong),
        ("class_", ctypes.c_int),
        ("bit_gravity", ctypes.c_int),
        ("win_gravity", ctypes.c_int),
        ("backing_store", ctypes.c_int),
        ("backing_planes", ctypes.c_ulong),
        ("backing_pixel", ctypes.c_ulong),
        ("save_under", ctypes.c_int),
        ("colormap", ctypes.c_ulong),
        ("map_installed", ctypes.c_int),
        ("map_state", ctypes.c_int),
        ("all_event_masks", ctypes.c_long),
        ("your_event_mask", ctypes.c_long),
        ("do_not_propagate_mask", ctypes.c_long),
        ("override_redirect", ctypes.c_int),
        ("screen", ctypes.c_void_p),
    ]


class _Connection(Protocol):
    def direct_children(self) -> tuple[int, ...]: ...

    def window_pid(self, window_id: int) -> int | None: ...

    def is_viewable(self, window_id: int) -> bool: ...

    def geometry(self, window_id: int, *, pid: int) -> X11ClientWindow: ...

    def move_resize(
        self,
        window_id: int,
        *,
        x: int,
        y: int,
        width: int,
        height: int,
    ) -> None: ...

    def sync(self) -> None: ...

    def close(self) -> None: ...


class _X11Connection:
    """One short-lived connection to the harness-owned Xvfb server."""

    def __init__(self, display_name: str) -> None:
        library_path = ctypes.util.find_library("X11") or "libX11.so.6"
        try:
            self._x11 = ctypes.CDLL(library_path)
        except OSError as exc:
            raise X11ClientError("libX11 is required for native X11 inspection") from exc
        self._configure_signatures()
        self._error_handler = _X_ERROR_HANDLER(lambda _disp, _evt: 0)
        self._x11.XSetErrorHandler(self._error_handler)
        self._display = self._x11.XOpenDisplay(display_name.encode("utf-8"))
        if not self._display:
            raise X11ClientError(f"could not open owned X11 display {display_name!r}")
        self._root = int(self._x11.XDefaultRootWindow(self._display))
        self._pid_atom = int(
            self._x11.XInternAtom(self._display, b"_NET_WM_PID", 0)
        )
        if self._pid_atom == 0:
            self.close()
            raise X11ClientError("X11 server could not intern _NET_WM_PID")

    def _configure_signatures(self) -> None:
        x11 = self._x11
        x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XSetErrorHandler.argtypes = [_X_ERROR_HANDLER]
        x11.XSetErrorHandler.restype = ctypes.c_void_p
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        x11.XCloseDisplay.restype = ctypes.c_int
        x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        x11.XDefaultRootWindow.restype = ctypes.c_ulong
        x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        x11.XInternAtom.restype = ctypes.c_ulong
        x11.XQueryTree.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)),
            ctypes.POINTER(ctypes.c_uint),
        ]
        x11.XQueryTree.restype = ctypes.c_int
        x11.XGetWindowProperty.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_ulong,
            ctypes.c_long,
            ctypes.c_long,
            ctypes.c_int,
            ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.POINTER(ctypes.c_ubyte)),
        ]
        x11.XGetWindowProperty.restype = ctypes.c_int
        x11.XGetWindowAttributes.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.POINTER(_XWindowAttributes),
        ]
        x11.XGetWindowAttributes.restype = ctypes.c_int
        x11.XTranslateCoordinates.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_ulong,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_ulong),
        ]
        x11.XTranslateCoordinates.restype = ctypes.c_int
        x11.XMoveResizeWindow.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
            ctypes.c_uint,
        ]
        x11.XMoveResizeWindow.restype = ctypes.c_int
        x11.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        x11.XSync.restype = ctypes.c_int
        x11.XFree.argtypes = [ctypes.c_void_p]
        x11.XFree.restype = ctypes.c_int

    def direct_children(self) -> tuple[int, ...]:
        root_return = ctypes.c_ulong()
        parent_return = ctypes.c_ulong()
        children = ctypes.POINTER(ctypes.c_ulong)()
        child_count = ctypes.c_uint()
        ok = self._x11.XQueryTree(
            self._display,
            self._root,
            ctypes.byref(root_return),
            ctypes.byref(parent_return),
            ctypes.byref(children),
            ctypes.byref(child_count),
        )
        if ok == 0:
            raise X11ClientError("XQueryTree failed on the owned Xvfb root")
        try:
            return tuple(int(children[index]) for index in range(child_count.value))
        finally:
            if children:
                self._x11.XFree(ctypes.cast(children, ctypes.c_void_p))

    def window_pid(self, window_id: int) -> int | None:
        actual_type = ctypes.c_ulong()
        actual_format = ctypes.c_int()
        item_count = ctypes.c_ulong()
        bytes_after = ctypes.c_ulong()
        raw = ctypes.POINTER(ctypes.c_ubyte)()
        status = self._x11.XGetWindowProperty(
            self._display,
            window_id,
            self._pid_atom,
            0,
            1,
            0,
            _XA_CARDINAL,
            ctypes.byref(actual_type),
            ctypes.byref(actual_format),
            ctypes.byref(item_count),
            ctypes.byref(bytes_after),
            ctypes.byref(raw),
        )
        if status != _SUCCESS:
            raise X11ClientError(
                f"XGetWindowProperty failed for window 0x{window_id:x}"
            )
        try:
            if (
                actual_type.value != _XA_CARDINAL
                or actual_format.value != 32
                or item_count.value != 1
                or not raw
            ):
                return None
            # Xlib exposes format-32 property values as arrays of unsigned
            # long, including their native LP64 padding on 64-bit systems.
            return int(ctypes.cast(raw, ctypes.POINTER(ctypes.c_ulong))[0])
        finally:
            if raw:
                self._x11.XFree(ctypes.cast(raw, ctypes.c_void_p))

    def _attributes(self, window_id: int) -> _XWindowAttributes:
        attributes = _XWindowAttributes()
        if (
            self._x11.XGetWindowAttributes(
                self._display,
                window_id,
                ctypes.byref(attributes),
            )
            == 0
        ):
            raise X11ClientError(
                f"XGetWindowAttributes failed for window 0x{window_id:x}"
            )
        return attributes

    def is_viewable(self, window_id: int) -> bool:
        return self._attributes(window_id).map_state == _IS_VIEWABLE

    def geometry(self, window_id: int, *, pid: int) -> X11ClientWindow:
        attributes = self._attributes(window_id)
        root_x = ctypes.c_int()
        root_y = ctypes.c_int()
        child = ctypes.c_ulong()
        if (
            self._x11.XTranslateCoordinates(
                self._display,
                window_id,
                self._root,
                0,
                0,
                ctypes.byref(root_x),
                ctypes.byref(root_y),
                ctypes.byref(child),
            )
            == 0
        ):
            raise X11ClientError(
                f"XTranslateCoordinates failed for window 0x{window_id:x}"
            )
        return X11ClientWindow(
            window_id=window_id,
            pid=pid,
            x=root_x.value,
            y=root_y.value,
            width=attributes.width,
            height=attributes.height,
            border_width=attributes.border_width,
        )

    def move_resize(
        self,
        window_id: int,
        *,
        x: int,
        y: int,
        width: int,
        height: int,
    ) -> None:
        self._x11.XMoveResizeWindow(
            self._display,
            window_id,
            x,
            y,
            width,
            height,
        )

    def sync(self) -> None:
        self._x11.XSync(self._display, 0)

    def close(self) -> None:
        display = getattr(self, "_display", None)
        if display:
            self._x11.XCloseDisplay(display)
            self._display = None


def _find_owned_window(
    connection: _Connection,
    *,
    pid: int,
    expected_window_id: int | None,
) -> int:
    candidates = tuple(
        window_id
        for window_id in connection.direct_children()
        if connection.window_pid(window_id) == pid
        and connection.is_viewable(window_id)
    )
    if len(candidates) != 1:
        rendered = ", ".join(f"0x{item:x}" for item in candidates) or "none"
        raise X11ClientError(
            "expected exactly one mapped direct-root X11 client for native "
            f"PID {pid}, found {len(candidates)} ({rendered})"
        )
    window_id = candidates[0]
    if expected_window_id is not None and window_id != expected_window_id:
        raise X11ClientError(
            "native X11 client identity changed: expected "
            f"0x{expected_window_id:x}, found 0x{window_id:x}"
        )
    return window_id


def _normalize_connection_window(
    connection: _Connection,
    *,
    pid: int,
    width: int,
    height: int,
    expected_window_id: int | None,
    timeout: float,
    poll_interval: float,
    stable_polls: int,
) -> X11ClientWindow:
    if isinstance(pid, bool) or not isinstance(pid, int) or pid < 1:
        raise ValueError("native PID must be a positive integer")
    if width < 1 or height < 1:
        raise ValueError("native client dimensions must be positive")
    if timeout <= 0 or poll_interval <= 0 or stable_polls < 1:
        raise ValueError("X11 normalization timing values must be positive")

    deadline = time.monotonic() + timeout
    window_id: int | None = expected_window_id
    while True:
        try:
            window_id = _find_owned_window(
                connection,
                pid=pid,
                expected_window_id=window_id,
            )
            break
        except X11ClientError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(min(poll_interval, max(0.0, deadline - time.monotonic())))
    assert window_id is not None
    connection.move_resize(
        window_id,
        x=0,
        y=0,
        width=width,
        height=height,
    )
    connection.sync()

    stable = 0
    last: X11ClientWindow | None = None
    while True:
        # Recheck both process ownership and direct-root mapping.  This catches
        # a window-manager reparent or SDL window recreation rather than
        # accidentally blessing stale numeric geometry.
        current_id = _find_owned_window(
            connection,
            pid=pid,
            expected_window_id=window_id,
        )
        last = connection.geometry(current_id, pid=pid)
        if (
            last.x == 0
            and last.y == 0
            and last.width == width
            and last.height == height
            and last.border_width == 0
        ):
            stable += 1
            if stable >= stable_polls:
                return last
        else:
            stable = 0
            connection.move_resize(
                current_id,
                x=0,
                y=0,
                width=width,
                height=height,
            )
            connection.sync()

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            detail = "unavailable" if last is None else (
                f"{last.width}x{last.height}+{last.x}+{last.y} "
                f"border={last.border_width}"
            )
            raise X11ClientError(
                "native X11 client did not stabilize at "
                f"{width}x{height}+0+0 border=0; last={detail}"
            )
        time.sleep(min(poll_interval, remaining))


def normalize_x11_process_window(
    display_name: str,
    *,
    pid: int,
    width: int,
    height: int,
    expected_window_id: int | None = None,
    timeout: float = 3.0,
    poll_interval: float = 0.05,
    stable_polls: int = 3,
) -> X11ClientWindow:
    """Force and verify one owned direct-root X11 client at full screen size."""

    if not isinstance(display_name, str) or not display_name:
        raise ValueError("X11 display name must be nonempty")
    connection = _X11Connection(display_name)
    try:
        return _normalize_connection_window(
            connection,
            pid=pid,
            width=width,
            height=height,
            expected_window_id=expected_window_id,
            timeout=timeout,
            poll_interval=poll_interval,
            stable_polls=stable_polls,
        )
    finally:
        connection.close()
