"""Allow running the package via `python -m ios_battery_forensics`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
