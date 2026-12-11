"""Standalone Qt LCS module configuration launcher."""

from .standalone import main_for_panel


def main(args: list[str] | None = None) -> int:
    return main_for_panel("lcs", args)


if __name__ == "__main__":
    raise SystemExit(main())
