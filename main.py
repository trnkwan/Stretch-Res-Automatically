import ctypes
import logging
import subprocess
import sys

from core.instance import SingleInstance
from ui.app import StretchResApp

logger = logging.getLogger(__name__)


def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except (AttributeError, OSError):
        return False


if __name__ == "__main__":
    if getattr(sys, "frozen", False) and not is_admin():
        try:
            ctypes.windll.shell32.ShellExecuteW(
                None,
                "runas",
                sys.executable,
                subprocess.list2cmdline(sys.argv[1:]),
                None,
                1,
            )
        except (AttributeError, OSError):
            logger.exception("Failed to relaunch VASR as administrator")
            sys.exit(1)
        sys.exit(0)

    instance = SingleInstance()
    try:
        if instance.is_primary:
            app = StretchResApp()

            def check_restore():
                if instance.restore_requested():
                    app.restore_from_tray()
                app.after(200, check_restore)

            app.after(200, check_restore)
            app.mainloop()
    finally:
        instance.close()
