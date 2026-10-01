"""Tests for the persisted PBP coverage diagnostic CLI."""

from __future__ import annotations

import pytest

from scripts.diagnostics.check_pbp_game_coverage import parse_args


def test_parse_args_requires_seasons() -> None:
    with pytest.raises(SystemExit):
        parse_args([])


def test_parse_args_accepts_one_season() -> None:
    args = parse_args(
        ["--seasons", "2026"],
    )

    assert args.seasons == [2026]


def test_parse_args_accepts_multiple_seasons() -> None:
    args = parse_args(
        [
            "--seasons",
            "2018",
            "2025",
            "2026",
        ],
    )

    assert args.seasons == [
        2018,
        2025,
        2026,
    ]
