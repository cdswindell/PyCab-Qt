"""Run functional Qt scenarios in parallel and timing benchmarks separately."""

import argparse
from collections.abc import Sequence
import subprocess
import sys


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("-m", dest="marker")
    options, forwarded = parser.parse_known_args(sys.argv[1:] if arguments is None else arguments)
    forwarded = forwarded or ["tests"]
    common = [
        sys.executable,
        "-m",
        "pytest",
        "-o",
        "addopts=",
        "-vv",
        "--tb=short",
        "-o",
        "faulthandler_timeout=120",
    ]

    def selection(marker):
        return marker if not options.marker else f"({marker}) and ({options.marker})"

    functional = subprocess.run(
        [*common, "-n", "12", "--dist=loadfile", *forwarded, "-m", selection("qt_gui and not qt_performance")],
        check=False,
    ).returncode
    if functional not in (0, 5):
        return functional
    # Put -n last so a user-selected functional worker count cannot parallelize
    # timing benchmarks. Exit 5 means the selected files contain no such cases.
    performance = subprocess.run(
        [*common, *forwarded, "-m", selection("qt_performance"), "-n", "0", "-s"], check=False
    ).returncode
    if performance not in (0, 5):
        return performance
    return 0 if 0 in (functional, performance) else 5


if __name__ == "__main__":
    raise SystemExit(main())
