"""python3 -m posts scan"""
import os, sys, traceback


def quiet(kind, value, trace):
    """The log is public: show the kind of an error and the line of code, never its message."""
    if os.environ.get("RADAR_SHOW") == "1":
        return traceback.print_exception(kind, value, trace)
    from radar.vault import Locked
    if issubclass(kind, Locked):                                 # messages written by this program, without private data
        return print("stopped:", value)
    print("stopped:", kind.__name__, "at", " < ".join(f"{os.path.basename(f.filename)}:{f.lineno}" for f in reversed(traceback.extract_tb(trace)[-5:])))


def main(args):
    sys.excepthook = quiet
    if args != ["scan"]:
        sys.exit(__doc__)
    from . import run
    run.main(os.environ.get("MODE") or "normal")


main(sys.argv[1:])
