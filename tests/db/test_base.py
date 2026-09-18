from nfl_quant.db.base import Base


def test_base_exposes_metadata() -> None:
    assert Base.metadata is not None