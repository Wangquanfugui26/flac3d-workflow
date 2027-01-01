"""Handoff to a separate 0.20 process. Never submit a job automatically."""

import sys
from pathlib import Path
import tkinter as tk
from flac3d_workflow.desktop import Workbench


def open_classic(root, action, path):
    app = Workbench(root)
    if action == "import":
        app.import_file()
    elif action == "export":
        app.load(Path(path))
    else:
        app.open_project(Path(path))
        if action == "study":
            app.open_study()
        elif action != "workspace":
            app.focus_node(action)
            app.pick()
    return app


if __name__ == "__main__":
    root = tk.Tk()
    app = open_classic(root, *sys.argv[1:])
    root.mainloop()
