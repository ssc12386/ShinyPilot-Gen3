"""Queue Explorer drops in Tk, outside Python's native window message callbacks."""
from pathlib import Path
import sys
import tkinter as tk


def install(root, receive):
    interp = root.tk
    bundled = Path(sys.executable).parent / 'tcl' / 'tkdnd2.10.3'
    if bundled.is_dir():
        interp.call('lappend', 'auto_path', bundled.as_posix())
    try:
        interp.call('package', 'require', 'tkdnd')
    except tk.TclError:
        # Source installs may use the optional PyPI distribution instead.
        try:
            from tkinterdnd2 import TkinterDnD
            TkinterDnD._require(root)
        except (ImportError, RuntimeError, tk.TclError) as exc:
            raise OSError('TkDND is unavailable') from exc

    # Do not subclass Tk's HWND in Python. Native window messages can arrive
    # while Tcl owns the thread state, even during the initial layout.
    interp.call('set', '::pilotDrops', '')
    interp.call('tkdnd::drop_target', 'register', root._w, 'DND_Files')
    interp.call('bind', root._w, '<<Drop:DND_Files>>',
                'lappend ::pilotDrops %D\nset ::pilotAction copy')

    def drain():
        try:
            batches = interp.splitlist(interp.call('set', '::pilotDrops'))
            if batches:
                interp.call('set', '::pilotDrops', '')
                for batch in batches:
                    paths = list(interp.splitlist(batch))
                    if paths:
                        receive(paths)
        finally:
            if root.winfo_exists():
                root.after(120, drain)

    root.after(120, drain)
    return root.winfo_id()
