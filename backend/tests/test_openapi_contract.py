"""ADR-006: the committed contract matches the Core API's generated schema."""

from app.openapi import CONTRACT, render


def test_contract_matches_the_application() -> None:
    assert CONTRACT.read_text(encoding="utf-8") == render(), (
        "contracts/openapi.yaml is out of date: run `python -m app.openapi` in backend/"
    )
