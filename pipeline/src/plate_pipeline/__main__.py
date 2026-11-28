"""Allow ``python -m plate_pipeline`` execution."""

from .cli import main


if __name__ == "__main__":
    raise SystemExit(main())
