"""Export the Core API schema to ``contracts/openapi.yaml`` (ADR-006).

Run ``python -m app.openapi`` to write it; ``python -m app.openapi --check`` exits non-zero
when the contract and the application's generated schema differ.
"""

from __future__ import annotations

import sys

import yaml

from app.core.config import REPO_ROOT

CONTRACT = REPO_ROOT / "contracts" / "openapi.yaml"


def render() -> str:
    from app.main import create_app

    schema = create_app().openapi()
    return yaml.safe_dump(schema, sort_keys=False, allow_unicode=True, width=100)


def main(argv: list[str]) -> int:
    rendered = render()
    if "--check" in argv:
        current = CONTRACT.read_text(encoding="utf-8") if CONTRACT.exists() else ""
        if current != rendered:
            print(f"{CONTRACT} is out of date: run `python -m app.openapi`", file=sys.stderr)
            return 1
        return 0
    CONTRACT.write_text(rendered, encoding="utf-8", newline="\n")
    print(f"wrote {CONTRACT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
