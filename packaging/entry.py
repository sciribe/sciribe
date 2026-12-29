"""The installed app's entry point (PLAN.md Phase 12, PyInstaller): the editor, or with
--window-host the window process the editor starts (windows.py)."""

import multiprocessing
import os
import sys


def _background_on_mac() -> None:
    """macOS starts Sciribe.app's program and shows it in the Dock, bouncing until it
    opens a window, which the editor never does (its window process does, from the
    same program). The editor says it's a background process: one Dock icon, the
    window process's."""
    if sys.platform != "darwin":
        return
    try:
        from AppKit import NSApplication, NSApplicationActivationPolicyProhibited

        NSApplication.sharedApplication().setActivationPolicy_(
            NSApplicationActivationPolicyProhibited
        )
    except Exception:  # noqa: BLE001 - only the Dock icon
        pass


def _streams() -> None:
    """A Windows app without a console has no stdout/stderr: logging and prints would
    fail. The window process keeps its pipes (the editor talks to it through them)."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if len(sys.argv) > 1 and sys.argv[1] == "--window-host":
        if sys.stdout is None and sys.platform.startswith("win"):
            # The pipe the editor gave us, opened by hand when Python didn't.
            import msvcrt

            handle = msvcrt.open_osfhandle(
                __import__("ctypes").windll.kernel32.GetStdHandle(-11), os.O_WRONLY
            )
            sys.stdout = open(handle, "w", encoding="utf-8", buffering=1)  # noqa: SIM115
        if sys.stdin is None and sys.platform.startswith("win"):
            import msvcrt

            handle = msvcrt.open_osfhandle(
                __import__("ctypes").windll.kernel32.GetStdHandle(-10), os.O_RDONLY
            )
            sys.stdin = open(handle, encoding="utf-8")  # noqa: SIM115
        _streams()
        sys.argv = [sys.argv[0], *sys.argv[2:]]
        from sciribe.ui.shell import window_host

        window_host.main()
    elif len(sys.argv) > 2 and sys.argv[1] == "--self-test":
        _streams()
        from sciribe.services.self_test import main as self_test

        sys.exit(self_test(sys.argv[2]))
    else:
        _streams()
        if "--browser" not in sys.argv:
            _background_on_mac()
        from sciribe.app import main

        main()
