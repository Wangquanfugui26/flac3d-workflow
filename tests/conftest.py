"""Keep one Tk interpreter for the entire desktop acceptance session."""

import gc

import pytest


@pytest.fixture(scope="session")
def tk_session():
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def window(tk_session):
    import tkinter as tk

    errors = []
    tk_session.report_callback_exception = lambda *args: errors.append(args[1])
    win = tk.Toplevel(tk_session)
    win.attributes("-alpha", 0)
    yield win, errors
    win.destroy()
    tk_session.update()
    gc.collect()
    assert not errors, errors
