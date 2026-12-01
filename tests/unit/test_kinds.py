from professor.kinds import AD_PATHFINDING_KINDS, KNOWN_KINDS, is_traversable


def test_ce_pathfinding_kinds_are_traversable() -> None:
    for kind in ("GenericAll", "MemberOf", "ADCSESC1", "AZAddSecret", "SyncedToEntraUser"):
        assert is_traversable(kind)


def test_known_fact_kinds_are_not_traversable() -> None:
    for kind in (
        "Enroll",
        "GetChanges",
        "GetChangesAll",
        "LocalToComputer",
        "AZScopedTo",
        "OwnsRaw",
        "DelegatedEnrollmentAgent",
    ):
        assert kind in KNOWN_KINDS
        assert not is_traversable(kind)


def test_unknown_custom_kinds_are_traversable() -> None:
    assert is_traversable("SaaSOwns")
    assert AD_PATHFINDING_KINDS <= KNOWN_KINDS
