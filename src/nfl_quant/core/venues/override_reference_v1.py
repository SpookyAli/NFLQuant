"""Frozen source-game venue corrections for Venue Correction V1."""

from dataclasses import dataclass

from nfl_quant.ingestion.hashing import build_source_record_hash

REFERENCE_SOURCE = (
    "NFL.com:"
    "nfl-announces-2025-international-games-"
    "to-feature-seven-games-in-five-countries"
)

REFERENCE_VERSION = (
    "published-2025-05-13_updated-2025-05-14"
)

REASON_CODE = "incorrect_raw_stadium_id"


@dataclass(frozen=True, slots=True)
class GameVenueOverrideReference:
    source_code: str
    source_game_id: str
    venue_key: str
    reason_code: str

    @property
    def source_fingerprint(self) -> str:
        """Hash the semantic correction evidence."""

        return build_source_record_hash(
            {
                "source_code": self.source_code,
                "source_game_id": self.source_game_id,
                "venue_key": self.venue_key,
                "reason_code": self.reason_code,
                "reference_source": REFERENCE_SOURCE,
                "reference_version": REFERENCE_VERSION,
            }
        )


GAME_VENUE_OVERRIDES = (
    GameVenueOverrideReference(
        source_code="nflverse",
        source_game_id="2025_01_KC_LAC",
        venue_key="venue_000034",
        reason_code=REASON_CODE,
    ),
    GameVenueOverrideReference(
        source_code="nflverse",
        source_game_id="2025_04_MIN_PIT",
        venue_key="venue_000040",
        reason_code=REASON_CODE,
    ),
    GameVenueOverrideReference(
        source_code="nflverse",
        source_game_id="2025_05_MIN_CLE",
        venue_key="venue_000023",
        reason_code=REASON_CODE,
    ),
    GameVenueOverrideReference(
        source_code="nflverse",
        source_game_id="2025_06_DEN_NYJ",
        venue_key="venue_000023",
        reason_code=REASON_CODE,
    ),
    GameVenueOverrideReference(
        source_code="nflverse",
        source_game_id="2025_07_LA_JAX",
        venue_key="venue_000022",
        reason_code=REASON_CODE,
    ),
    GameVenueOverrideReference(
        source_code="nflverse",
        source_game_id="2025_10_ATL_IND",
        venue_key="venue_000041",
        reason_code=REASON_CODE,
    ),
    GameVenueOverrideReference(
        source_code="nflverse",
        source_game_id="2025_11_WAS_MIA",
        venue_key="venue_000042",
        reason_code=REASON_CODE,
    ),
)


GAME_VENUE_OVERRIDE_BY_SOURCE_GAME = {
    (
        override.source_code,
        override.source_game_id,
    ): override
    for override in GAME_VENUE_OVERRIDES
}


EXPECTED_OVERRIDE_MAP = {
    "2025_01_KC_LAC": "venue_000034",
    "2025_04_MIN_PIT": "venue_000040",
    "2025_05_MIN_CLE": "venue_000023",
    "2025_06_DEN_NYJ": "venue_000023",
    "2025_07_LA_JAX": "venue_000022",
    "2025_10_ATL_IND": "venue_000041",
    "2025_11_WAS_MIA": "venue_000042",
}


def validate_override_reference_contract() -> None:
    """Validate the frozen Venue Correction V1 mapping."""

    if len(GAME_VENUE_OVERRIDES) != 7:
        raise ValueError(
            "Venue Correction V1 must contain exactly "
            "seven source-game overrides"
        )

    if (
        len(
            GAME_VENUE_OVERRIDE_BY_SOURCE_GAME
        )
        != len(
            GAME_VENUE_OVERRIDES
        )
    ):
        raise ValueError(
            "Duplicate source-game venue override"
        )

    actual_map = {
        override.source_game_id: override.venue_key
        for override in GAME_VENUE_OVERRIDES
    }

    if actual_map != EXPECTED_OVERRIDE_MAP:
        raise ValueError(
            "Venue Correction V1 mapping differs "
            "from the frozen contract"
        )

    fingerprints: set[str] = set()

    for override in GAME_VENUE_OVERRIDES:
        if override.source_code != "nflverse":
            raise ValueError(
                "Venue Correction V1 currently supports "
                "only nflverse corrections"
            )

        if not override.source_game_id.strip():
            raise ValueError(
                "Empty source_game_id in venue override"
            )

        if (
            len(override.venue_key) != 12
            or not override.venue_key.startswith(
                "venue_"
            )
            or not override.venue_key[
                6:
            ].isdigit()
        ):
            raise ValueError(
                "Invalid canonical venue_key: "
                f"{override.venue_key!r}"
            )

        if not override.reason_code.strip():
            raise ValueError(
                "Empty reason_code in venue override"
            )

        if (
            override.source_fingerprint
            in fingerprints
        ):
            raise ValueError(
                "Duplicate venue override fingerprint"
            )

        fingerprints.add(
            override.source_fingerprint
        )