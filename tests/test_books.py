from src.common.books import is_spreads_underlying, spreads_underlyings


def test_book_underlyings_are_case_insensitive() -> None:
    assert spreads_underlyings() == frozenset({"SPY", "SPX", "XSP"})
    assert (
        is_spreads_underlying("spy")
        and is_spreads_underlying("xsp")
        and is_spreads_underlying("SPX")
    )


def test_wheel_names_and_missing_symbols_are_not_spreads() -> None:
    assert not is_spreads_underlying("UPRO")
    assert not is_spreads_underlying(None)
    assert not is_spreads_underlying("")


# Review minor — an Activity Statement names an SPX daily by its SPXW root.
def test_an_spxw_root_belongs_to_the_spreads_book() -> None:
    from src.common.books import is_spreads_underlying

    assert is_spreads_underlying("SPXW") and is_spreads_underlying("spx")
    assert not is_spreads_underlying("UPRO")


# --------------------------------------------------------------------------- #
# Shares the ledger cannot explain (audit A10-F01, plan Task 22)
# --------------------------------------------------------------------------- #


def test_unexplained_shares_on_a_shared_name_are_risk_only_shares() -> None:
    from src.common.books import attribute
    from src.common.value_view import ValueHolding

    att = attribute(107, 0, ValueHolding("META", filled=7))
    assert (att.wheel_view, att.unexplained, att.risk_only) == (0.0, 100.0, 100.0)


def test_a_fully_explained_name_has_no_risk_only_shares() -> None:
    from src.common.books import attribute
    from src.common.value_view import ValueHolding

    att = attribute(130, 100, ValueHolding("GOOGL", filled=30))
    assert (att.unexplained, att.risk_only) == (0.0, 0.0)


def test_a_ledger_that_claims_more_than_the_broker_holds_adds_no_risk_only_shares() -> None:
    from src.common.books import attribute
    from src.common.value_view import ValueHolding

    att = attribute(130, 130, ValueHolding("GOOGL", filled=30))  # unexplained -30
    assert (att.unexplained, att.risk_only) == (-30.0, 0.0)


def test_with_the_value_book_unreadable_the_shares_the_wheel_drops_stay_risk_only() -> None:
    from src.common.books import attribute

    agree = attribute(100, 100, None)
    assert (agree.wheel_view, agree.risk_only) == (100.0, 0.0)
    disagree = attribute(130, 100, None)  # the wheel's own 100 are dropped with the 30: all count
    assert (disagree.wheel_view, disagree.risk_only) == (0.0, 130.0)
    short = attribute(50, 100, None)  # the ledger claims more than the broker holds
    assert (short.wheel_view, short.risk_only) == (0.0, 50.0)
    with_les = attribute(130, 100, None, les=30)  # LES shares are counted by the LES book
    assert with_les.risk_only == 0.0
