**`tests/direct/test_deterministic_layer.py`**

```
"""Deterministic layer: parties, shares, apportionment, conservation, state machine.

Every model answer here is mocked, so what is under test is the arithmetic the
contract does after the answer arrives: which parties survive the filter, how the
base division behaves, who receives the leftover, how the ratio is reduced, and
whether the allocation always adds back up to the pool it came from.
"""

import json

import pytest


def mock_shares(direct_vm, rows):
    direct_vm.clear_mocks()
    direct_vm.mock_llm(r"SPLIT_LEDGER", json.dumps({"a": rows}))


BRIEF = "ana takes three shares, bo takes one, and nobody argues about the rest"


@pytest.fixture()
def ledger(direct_deploy):
    return direct_deploy("contracts/split_ledger.py")


def open_split(
    ledger,
    split_id="split-1",
    policy="LARGEST_REMAINDER",
    parties="ana, bo",
    total_units=1000,
    brief=BRIEF,
):
    return json.loads(ledger.open_split(split_id, policy, parties, total_units, brief))


# ---------------------------------------------------------------------------
# the policy table, readable with no split stored
# ---------------------------------------------------------------------------


def test_the_policies_are_readable_without_a_split(ledger):
    payload = json.loads(ledger.get_policies())
    codes = [row["policy"] for row in payload["policies"]]
    assert codes == ["LARGEST_REMAINDER", "LARGEST_SHARE_HOLDER"]
    assert payload["max_total_units"] == 1_000_000_000_000
    assert "decreasing division remainder" in payload["policies"][0]["leftover_rule"]


# ---------------------------------------------------------------------------
# the arithmetic
# ---------------------------------------------------------------------------


def test_an_exact_split_has_no_leftover(ledger, direct_vm):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    record = open_split(ledger)

    allocation = record["allocation"]
    assert allocation["leftover_units"] == 0
    assert allocation["leftover_order"] == []
    assert allocation["share_sum"] == 4
    assert allocation["share_gcd"] == 1
    assert allocation["share_ratio"] == "3:1"
    assert allocation["assigned_units"] == 1000
    assert allocation["conserved"] is True

    rows = {row["party"]: row for row in allocation["rows"]}
    assert rows["ANA"]["base_units"] == 750
    assert rows["ANA"]["extra_units"] == 0
    assert rows["ANA"]["units"] == 750
    assert rows["BO"]["units"] == 250


def test_the_leftover_goes_to_the_largest_remainder(ledger, direct_vm):
    mock_shares(
        direct_vm,
        [{"p": "ANA", "w": 1}, {"p": "BO", "w": 1}, {"p": "CY", "w": 1}],
    )
    record = open_split(ledger, parties="ana, bo, cy", total_units=1000)

    allocation = record["allocation"]
    assert allocation["leftover_units"] == 1
    assert allocation["leftover_order"] == ["ANA"]
    rows = {row["party"]: row for row in allocation["rows"]}
    assert rows["ANA"]["base_units"] == 333
    assert rows["ANA"]["extra_units"] == 1
    assert rows["ANA"]["units"] == 334
    assert rows["BO"]["units"] == 333
    assert rows["CY"]["units"] == 333
    assert allocation["assigned_units"] == 1000


def test_the_tie_break_is_the_party_name(ledger, direct_vm):
    """All three remainders are 1. The code breaks the tie, not the model."""
    mock_shares(
        direct_vm,
        [{"p": "CY", "w": 1}, {"p": "BO", "w": 1}, {"p": "ANA", "w": 1}],
    )
    record = open_split(ledger, parties="cy, bo, ana", total_units=1000)
    allocation = record["allocation"]
    assert allocation["leftover_order"] == ["ANA"]
    rows = {row["party"]: row for row in allocation["rows"]}
    assert rows["ANA"]["units"] == 334
    assert rows["BO"]["units"] == 333
    assert rows["CY"]["units"] == 333


def test_the_ratio_is_reduced_with_the_greatest_common_divisor(ledger, direct_vm):
    mock_shares(direct_vm, [{"p": "ANA", "w": 4}, {"p": "BO", "w": 2}])
    record = open_split(ledger)

    allocation = record["allocation"]
    assert allocation["share_sum"] == 6
    assert allocation["share_gcd"] == 2
    assert allocation["share_ratio"] == "2:1"
    rows = {row["party"]: row for row in allocation["rows"]}
    assert rows["ANA"]["base_units"] == 666
    assert rows["ANA"]["extra_units"] == 1
    assert rows["ANA"]["units"] == 667
    assert rows["BO"]["units"] == 333


def test_the_second_policy_gives_the_whole_leftover_to_the_largest_share(ledger, direct_vm):
    mock_shares(
        direct_vm,
        [{"p": "ANA", "w": 7}, {"p": "BO", "w": 11}, {"p": "CY", "w": 13}],
    )
    record = open_split(
        ledger,
        policy="LARGEST_SHARE_HOLDER",
        parties="ana, bo, cy",
        total_units=999_983,
    )

    allocation = record["allocation"]
    assert allocation["leftover_units"] == 2
    assert allocation["leftover_order"] == ["CY"]
    rows = {row["party"]: row for row in allocation["rows"]}
    assert rows["ANA"]["units"] == 225_802
    assert rows["BO"]["units"] == 354_832
    assert rows["CY"]["base_units"] == 419_347
    assert rows["CY"]["extra_units"] == 2
    assert rows["CY"]["units"] == 419_349
    assert allocation["assigned_units"] == 999_983


def test_the_two_policies_differ_only_in_who_takes_the_leftover(ledger, direct_vm):
    rows = [{"p": "ANA", "w": 7}, {"p": "BO", "w": 11}, {"p": "CY", "w": 13}]

    mock_shares(direct_vm, rows)
    first = open_split(
        ledger, split_id="a", parties="ana, bo, cy", total_units=999_983
    )["allocation"]
    mock_shares(direct_vm, rows)
    second = open_split(
        ledger,
        split_id="b",
        policy="LARGEST_SHARE_HOLDER",
        parties="ana, bo, cy",
        total_units=999_983,
    )["allocation"]

    assert first["leftover_order"] == ["CY", "BO"]
    assert second["leftover_order"] == ["CY"]
    assert first["assigned_units"] == second["assigned_units"] == 999_983
    by_party_first = {row["party"]: row["units"] for row in first["rows"]}
    by_party_second = {row["party"]: row["units"] for row in second["rows"]}
    assert by_party_first["ANA"] == by_party_second["ANA"]
    assert by_party_first["BO"] == 354_833
    assert by_party_second["BO"] == 354_832
    assert by_party_first["CY"] == 419_348
    assert by_party_second["CY"] == 419_349


def test_the_leftover_is_always_smaller_than_the_number_of_parties(ledger, direct_vm):
    mock_shares(
        direct_vm,
        [{"p": "ANA", "w": 1}, {"p": "BO", "w": 1}, {"p": "CY", "w": 1}],
    )
    for total in (7, 100, 2500, 1_000_001):
        record = open_split(
            ledger,
            split_id="split-" + str(total),
            parties="ana, bo, cy",
            total_units=total,
        )
        allocation = record["allocation"]
        assert allocation["leftover_units"] < len(record["parties"])
        assert allocation["assigned_units"] == total
        assert allocation["conserved"] is True


def test_every_row_carries_base_extra_and_final_units(ledger, direct_vm):
    mock_shares(direct_vm, [{"p": "ANA", "w": 1}, {"p": "BO", "w": 2}])
    record = open_split(ledger, total_units=7)

    rows = {row["party"]: row for row in record["allocation"]["rows"]}
    assert rows["ANA"]["base_units"] == 2
    assert rows["ANA"]["extra_units"] == 0
    assert rows["ANA"]["remainder_num"] == 1
    assert rows["BO"]["base_units"] == 4
    assert rows["BO"]["extra_units"] == 1
    assert rows["BO"]["remainder_num"] == 2
    assert rows["BO"]["units"] == 5


def test_shares_written_as_strings_are_read(ledger, direct_vm):
    mock_shares(direct_vm, [{"p": "ANA", "w": "3"}, {"p": "BO", "w": "1"}])
    record = open_split(ledger)
    rows = {row["party"]: row for row in record["allocation"]["rows"]}
    assert rows["ANA"]["units"] == 750


# ---------------------------------------------------------------------------
# the answer space belongs to the code
# ---------------------------------------------------------------------------


def test_an_unknown_party_resolves_to_no_split(ledger, direct_vm):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "ZED", "w": 1}])
    with pytest.raises(Exception, match="no usable split"):
        open_split(ledger)
    with pytest.raises(Exception, match="not found"):
        ledger.get_split("split-1")


def test_a_duplicated_party_in_the_answer_is_refused(ledger, direct_vm):
    mock_shares(
        direct_vm,
        [{"p": "ANA", "w": 3}, {"p": "ANA", "w": 1}, {"p": "BO", "w": 1}],
    )
    record = open_split(ledger)
    rows = {row["party"]: row for row in record["allocation"]["rows"]}
    assert len(rows) == 2
    assert rows["ANA"]["units"] == 750
    assert rows["BO"]["units"] == 250


def test_a_zero_share_is_refused(ledger, direct_vm):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 0}])
    with pytest.raises(Exception, match="no usable split"):
        open_split(ledger)


def test_a_fractional_share_is_refused(ledger, direct_vm):
    mock_shares(direct_vm, [{"p": "ANA", "w": 1.5}, {"p": "BO", "w": 1}])
    with pytest.raises(Exception, match="no usable split"):
        open_split(ledger)


def test_a_missing_party_is_refused(ledger, direct_vm):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}])
    with pytest.raises(Exception, match="no usable split"):
        open_split(ledger)


def test_a_duplicated_party_in_the_roster_is_refused(ledger, direct_vm):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    with pytest.raises(Exception, match="2-10 unique codes"):
        open_split(ledger, parties="ana, ANA")


def test_a_single_party_roster_is_refused(ledger, direct_vm):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}])
    with pytest.raises(Exception, match="2-10 unique codes"):
        open_split(ledger, parties="ana")


def test_eleven_parties_are_refused(ledger, direct_vm):
    roster = ", ".join(["p" + str(index) for index in range(11)])
    with pytest.raises(Exception, match="2-10 unique codes"):
        open_split(ledger, parties=roster)


def test_an_unknown_policy_is_refused(ledger, direct_vm):
    with pytest.raises(Exception, match="unknown policy"):
        open_split(ledger, policy="ROUND_ROBIN")


def test_a_zero_pool_is_refused(ledger, direct_vm):
    with pytest.raises(Exception, match="whole number of at least 1"):
        open_split(ledger, total_units=0)


def test_a_negative_pool_is_refused(ledger, direct_vm):
    with pytest.raises(Exception, match="whole number of at least 1"):
        open_split(ledger, total_units=-5)


def test_a_short_brief_is_refused(ledger, direct_vm):
    with pytest.raises(Exception, match="12-600"):
        open_split(ledger, brief="split it")


def test_a_brief_with_too_many_words_is_refused(ledger, direct_vm):
    with pytest.raises(Exception, match="at most 90 words"):
        open_split(ledger, brief="word " * 95)


def test_a_reused_split_id_is_refused(ledger, direct_vm):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    open_split(ledger)
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    with pytest.raises(Exception, match="already opened"):
        open_split(ledger)


# ---------------------------------------------------------------------------
# bilateral finality
# ---------------------------------------------------------------------------


def test_the_opener_cannot_confirm_their_own_split(ledger, direct_vm):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    open_split(ledger)
    with pytest.raises(Exception, match="cannot confirm their own"):
        ledger.confirm_split("split-1")


def test_confirmation_needs_a_second_account_and_is_recorded(ledger, direct_vm, direct_alice):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    open_split(ledger)

    direct_vm.sender = direct_alice
    record = json.loads(ledger.confirm_split("split-1"))

    assert record["status"] == "CONFIRMED"
    assert record["confirmed_by"] == direct_alice.as_hex.lower()
    assert record["confirmed_by"] != record["opened_by"]
    assert record["allocation"]["conserved"] is True


def test_a_split_cannot_be_settled_before_it_is_confirmed(ledger, direct_vm):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    open_split(ledger)
    with pytest.raises(Exception, match="confirmed before settlement"):
        ledger.settle_split("split-1")


def test_a_settled_split_keeps_the_numbers(ledger, direct_vm, direct_alice):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    open_split(ledger)
    direct_vm.sender = direct_alice
    ledger.confirm_split("split-1")
    settled = json.loads(ledger.settle_split("split-1"))

    assert settled["status"] == "SETTLED"
    assert settled["settled_units"] == 1000
    assert settled["settled_by"] == direct_alice.as_hex.lower()
    rows = {row["party"]: row["units"] for row in settled["settled_rows"]}
    assert rows == {"ANA": 750, "BO": 250}
    assert sum(rows.values()) == settled["settled_units"]


def test_a_settled_split_takes_no_further_writes(ledger, direct_vm, direct_alice):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    open_split(ledger)
    direct_vm.sender = direct_alice
    ledger.confirm_split("split-1")
    ledger.settle_split("split-1")

    with pytest.raises(Exception, match="settled"):
        ledger.settle_split("split-1")
    with pytest.raises(Exception, match="settled"):
        ledger.challenge_split("split-1", "bo insists the shares are two to one the other way")


# ---------------------------------------------------------------------------
# the challenge path: a re-reading, not an argument
# ---------------------------------------------------------------------------


def test_a_challenge_with_the_same_reading_confirms_the_split(ledger, direct_vm, direct_alice):
    mock_shares(direct_vm, [{"p": "ANA", "w": 1}, {"p": "BO", "w": 1}])
    open_split(ledger)

    mock_shares(direct_vm, [{"p": "BO", "w": 1}, {"p": "ANA", "w": 1}])
    direct_vm.sender = direct_alice
    record = json.loads(
        ledger.challenge_split("split-1", "the two of them take one share each, no more")
    )

    assert record["status"] == "CONFIRMED"
    assert record["confirmed_by"] == direct_alice.as_hex.lower()
    entry = record["challenges"][0]
    assert entry["outcome"] == "AGREED"
    assert entry["diverged_parties"] == 0
    assert entry["deltas"] == [
        {"party": "ANA", "stored_units": 500, "other_units": 500, "delta_units": 0},
        {"party": "BO", "stored_units": 500, "other_units": 500, "delta_units": 0},
    ]


def test_a_challenge_with_a_different_reading_records_the_exact_deltas(
    ledger, direct_vm, direct_alice
):
    mock_shares(direct_vm, [{"p": "ANA", "w": 1}, {"p": "BO", "w": 1}])
    open_split(ledger)

    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    direct_vm.sender = direct_alice
    record = json.loads(
        ledger.challenge_split("split-1", "ana actually carries three shares against one")
    )

    assert record["status"] == "CHALLENGED"
    assert record["confirmed_by"] == ""
    entry = record["challenges"][0]
    assert entry["outcome"] == "DIVERGED"
    assert entry["diverged_parties"] == 2
    assert entry["conserved"] is True
    assert entry["deltas"] == [
        {"party": "ANA", "stored_units": 500, "other_units": 750, "delta_units": 250},
        {"party": "BO", "stored_units": 500, "other_units": 250, "delta_units": -250},
    ]
    # the stored allocation is untouched: a challenge records, it does not overwrite
    stored = json.loads(ledger.get_allocation("split-1"))
    assert stored["rows"][0]["units"] == 500
    assert stored["rows"][1]["units"] == 500


def test_a_self_reread_is_recorded_but_never_confirms(ledger, direct_vm, direct_alice):
    """The opener can re-read their own split, but that is not a second signature."""
    mock_shares(direct_vm, [{"p": "ANA", "w": 1}, {"p": "BO", "w": 1}])
    open_split(ledger)

    mock_shares(direct_vm, [{"p": "BO", "w": 1}, {"p": "ANA", "w": 1}])
    record = json.loads(
        ledger.challenge_split("split-1", "the shares were one and one as written above")
    )

    assert record["status"] == "OPEN"
    assert record["confirmed_by"] == ""
    entry = record["challenges"][0]
    assert entry["outcome"] == "AGREED"
    assert entry["self_reread"] is True

    direct_vm.sender = direct_alice
    confirmed = json.loads(ledger.confirm_split("split-1"))
    assert confirmed["status"] == "CONFIRMED"
    assert confirmed["challenges"][0]["self_reread"] is True


def test_a_challenged_split_cannot_be_confirmed_or_settled(ledger, direct_vm, direct_alice):
    mock_shares(direct_vm, [{"p": "ANA", "w": 1}, {"p": "BO", "w": 1}])
    open_split(ledger)

    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    direct_vm.sender = direct_alice
    ledger.challenge_split("split-1", "ana actually carries three shares against one")

    with pytest.raises(Exception, match="only an open split can be confirmed"):
        ledger.confirm_split("split-1")
    with pytest.raises(Exception, match="confirmed before settlement"):
        ledger.settle_split("split-1")


def test_the_challenge_limit_is_enforced(ledger, direct_vm, direct_alice):
    mock_shares(direct_vm, [{"p": "ANA", "w": 1}, {"p": "BO", "w": 1}])
    open_split(ledger)

    direct_vm.sender = direct_alice
    for _ in range(3):
        mock_shares(direct_vm, [{"p": "ANA", "w": 1}, {"p": "BO", "w": 1}])
        ledger.challenge_split("split-1", "the two of them take one share each, no more")

    mock_shares(direct_vm, [{"p": "ANA", "w": 1}, {"p": "BO", "w": 1}])
    with pytest.raises(Exception, match="challenge limit"):
        ledger.challenge_split("split-1", "the two of them take one share each, no more")


def test_the_challenge_log_is_readable_separately(ledger, direct_vm, direct_alice):
    mock_shares(direct_vm, [{"p": "ANA", "w": 1}, {"p": "BO", "w": 1}])
    open_split(ledger)
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    direct_vm.sender = direct_alice
    ledger.challenge_split("split-1", "ana actually carries three shares against one")

    payload = json.loads(ledger.get_challenges("split-1"))
    assert payload["status"] == "CHALLENGED"
    assert len(payload["challenges"]) == 1
    assert payload["challenges"][0]["share_rows"] == [
        {"party": "ANA", "shares": 3},
        {"party": "BO", "shares": 1},
    ]


# ---------------------------------------------------------------------------
# totals
# ---------------------------------------------------------------------------


def test_totals_add_up_across_splits(ledger, direct_vm, direct_alice, direct_owner):
    direct_vm.sender = direct_owner
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    open_split(ledger, split_id="settled-one")

    direct_vm.sender = direct_alice
    ledger.confirm_split("settled-one")
    ledger.settle_split("settled-one")

    direct_vm.sender = direct_owner
    mock_shares(
        direct_vm,
        [{"p": "ANA", "w": 1}, {"p": "BO", "w": 1}, {"p": "CY", "w": 1}],
    )
    open_split(ledger, split_id="open-one", parties="ana, bo, cy", total_units=1000)

    mock_shares(direct_vm, [{"p": "ANA", "w": 1}, {"p": "BO", "w": 1}])
    open_split(ledger, split_id="challenged-one", total_units=1000)

    direct_vm.sender = direct_alice
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    ledger.challenge_split("challenged-one", "ana actually carries three shares against one")

    totals = json.loads(ledger.get_totals())
    assert totals["splits"] == 3
    assert totals["settled"] == 1
    assert totals["open"] == 1
    assert totals["challenged"] == 1
    assert totals["confirmed"] == 0
    assert totals["total_units"] == 3000
    assert totals["leftover_units"] == 1
    assert totals["challenges"] == 1
    assert totals["diverged"] == 1
```
