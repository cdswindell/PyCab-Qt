"""Standalone Qt Routes launcher."""

from .standalone import main_for_panel


def main(args: list[str] | None = None) -> int:
    return main_for_panel("routes", args)


if __name__ == "__main__":
    raise SystemExit(main())
