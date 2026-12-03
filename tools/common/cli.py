"""Optional helper for toolkit entry points."""
from .core import run_command


def main(handler):
    raise SystemExit(run_command(handler))
