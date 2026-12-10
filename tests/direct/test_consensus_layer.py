**`tests/direct/test_consensus_layer.py`**

```
"""Consensus layer: the model reports the shares, the network agrees on the allocation.

Agreement is defined on the computed allocation. A validator refuses a party that is
not in its own roster, a duplicated party, a share that is not a whole positive
number, a share table that leaves a party out, or a mismatch on the split, on the
read that produced it, or on the pool it divides. It re-reads the brief itself,
recomputes the base division, the leftover and the reduced ratio, and compares them.

Two readings that hand the same parties the same shares are interchangeable, and a
ratio written in larger numbers is the same ratio once it is reduced. A reading that
moves a unit from one party to another is refused even when the pool is identical,
because the whole point of the primitive is that the pool cannot move.
"""

import json

import pytest


BRIEF = "ana takes three shares, bo takes one, and nobody argues about the rest"


@pytest.fixture()
def ledger(direct_deploy):
    return direct_deploy("contracts/split_ledger.py")


def mock_shares(direct_vm, rows):
    direct_vm.clear_mocks()
    direct_vm.mock_llm(r"SPLIT_LEDGER", json.dumps({"a": rows}))


def open_split(
    ledger,
    split_id="split-1",
    policy="LARGEST_REMAINDER",
    parties="ana, bo",
    total_units=1000,
    brief=BRIEF,
):
    return json.loads(ledger.open_split(split_id, policy, parties, total_units, brief))


def payload(share_rows, split="split-1", kind="OPEN", allocation=None):
    return json.dumps(
        {
            "split": split,
            "kind": kind,
            "share_rows": share_rows,
            "allocation": allocation,
        }
    )


# ---------------------------------------------------------------------------
# agreement
# ---------------------------------------------------------------------------


def test_validator_agrees_on_the_same_reading(direct_vm, ledger):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    record = open_split(ledger)
    assert record["allocation"]["assigned_units"] == 1000

    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    assert direct_vm.run_validator() is True


def test_validator_agrees_when_the_parties_are_named_in_another_order(direct_vm, ledger):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    open_split(ledger)

    mock_shares(direct_vm, [{"p": "BO", "w": 1}, {"p": "ANA", "w": 3}])
    reversed_rows = payload(
        [{"party": "BO", "shares": 1}, {"party": "ANA", "shares": 3}]
    )
    assert direct_vm.run_validator(leader_result=reversed_rows) is True


def test_validator_agrees_when_the_same_ratio_is_written_in_larger_numbers(direct_vm, ledger):
    mock_shares(direct_vm, [{"p": "ANA", "w": 2}, {"p": "BO", "w": 2}])
    record = open_split(ledger)
    assert record["allocation"]["share_ratio"] == "1:1"
    assert [row["units"] for row in record["allocation"]["rows"]] == [500, 500]

    mock_shares(direct_vm, [{"p": "ANA", "w": 5}, {"p": "BO", "w": 5}])
    larger = payload([{"party": "ANA", "shares": 5}, {"party": "BO", "shares": 5}])
    assert direct_vm.run_validator(leader_result=larger) is True


def test_validator_agrees_on_a_pool_with_two_leftover_units(direct_vm, ledger):
    rows = [{"p": "ANA", "w": 7}, {"p": "BO", "w": 11}, {"p": "CY", "w": 13}]
    mock_shares(direct_vm, rows)
    record = open_split(ledger, parties="ana, bo, cy", total_units=999_983)
    assert record["allocation"]["leftover_order"] == ["CY", "BO"]

    mock_shares(direct_vm, rows)
    assert direct_vm.run_validator() is True


def test_validator_agrees_on_the_second_policy(direct_vm, ledger):
    rows = [{"p": "ANA", "w": 7}, {"p": "BO", "w": 11}, {"p": "CY", "w": 13}]
    mock_shares(direct_vm, rows)
    record = open_split(
        ledger, policy="LARGEST_SHARE_HOLDER", parties="ana, bo, cy", total_units=999_983
    )
    assert record["allocation"]["leftover_order"] == ["CY"]

    mock_shares(direct_vm, rows)
    assert direct_vm.run_validator() is True


def test_validator_agrees_on_a_challenge_read(direct_vm, ledger, direct_alice):
    mock_shares(direct_vm, [{"p": "ANA", "w": 1}, {"p": "BO", "w": 1}])
    open_split(ledger)

    mock_shares(direct_vm, [{"p": "ANA", "w": 1}, {"p": "BO", "w": 1}])
    direct_vm.sender = direct_alice
    record = json.loads(
        ledger.challenge_split("split-1", "the two of them take one share each, no more")
    )
    assert record["challenges"][0]["outcome"] == "AGREED"

    mock_shares(direct_vm, [{"p": "BO", "w": 1}, {"p": "ANA", "w": 1}])
    challenge_payload = payload(
        [{"party": "BO", "shares": 1}, {"party": "ANA", "shares": 1}], kind="CHALLENGE"
    )
    assert direct_vm.run_validator(leader_result=challenge_payload) is True


# ---------------------------------------------------------------------------
# refusal on the answer space
# ---------------------------------------------------------------------------


def test_validator_refuses_a_party_outside_the_roster(direct_vm, ledger):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    open_split(ledger)
    forged = payload([{"party": "ANA", "shares": 3}, {"party": "ZED", "shares": 1}])
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_a_duplicated_party(direct_vm, ledger):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    open_split(ledger)
    forged = payload(
        [{"party": "ANA", "shares": 3}, {"party": "ANA", "shares": 1}, {"party": "BO", "shares": 1}]
    )
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_a_zero_share(direct_vm, ledger):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    open_split(ledger)
    forged = payload([{"party": "ANA", "shares": 3}, {"party": "BO", "shares": 0}])
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_a_non_numeric_share(direct_vm, ledger):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    open_split(ledger)
    forged = payload(
        [{"party": "ANA", "shares": 3}, {"party": "BO", "shares": "one third"}]
    )
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_a_share_table_that_leaves_a_party_out(direct_vm, ledger):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    open_split(ledger)
    forged = payload([{"party": "ANA", "shares": 3}])
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_a_wrong_split(direct_vm, ledger):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    open_split(ledger)
    forged = payload(
        [{"party": "ANA", "shares": 3}, {"party": "BO", "shares": 1}], split="split-other"
    )
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_a_payload_from_another_read(direct_vm, ledger):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    open_split(ledger)
    forged = payload(
        [{"party": "ANA", "shares": 3}, {"party": "BO", "shares": 1}], kind="CHALLENGE"
    )
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_a_leader_that_gave_up(direct_vm, ledger):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    open_split(ledger)
    assert direct_vm.run_validator(leader_result=payload([])) is False


def test_validator_refuses_a_non_return_leader_result(direct_vm, ledger):
    mock_shares(direct_vm, [{"p": "ANA", "w": 3}, {"p": "BO", "w": 1}])
    open_split(ledger)
    assert direct_vm.run_validator(leader_error=RuntimeError("boom")) is False


# ---------------------------------------------------------------------------
# refusal on the consequence
# ---------------------------------------------------------------------------


def test_validator_refuses_a_share_table_that_moves_units(direct_vm, ledger):
    """The reader insists on three shares against one; this validator read one and one."""
    mock_shares(direct_vm, [{"p": "ANA", "w": 1}, {"p": "BO", "w": 1}])
    open_split(ledger)

    # the validator re-reads the same brief and sees one share each
    forged = payload([{"party": "ANA", "shares": 3}, {"party": "BO", "shares": 1}])
    assert direct_vm.run_validator(leader_result=forged) is False


def test_validator_refuses_a_fraction_of_a_unit(direct_vm, ledger):
    mock_shares(direct_vm, [{"p": "ANA", "w": 1}, {"p": "BO", "w": 1}])
    open_split(ledger)
    forged = payload(
        [{"party": "ANA", "shares": 1.5}, {"party": "BO", "shares": 1}]
    )
    assert direct_vm.run_validator(leader_result=forged) is False


def test_a_forged_allocation_block_is_ignored_and_the_code_recomputes(direct_vm, ledger):
    """The validator reads the shares, not the numbers the leader wrote next to them."""
    mock_shares(direct_vm, [{"p": "ANA", "w": 1}, {"p": "BO", "w": 1}])
    open_split(ledger)

    claimed = {
        "rows": [
            {"party": "ANA", "base_units": 300, "extra_units": 0, "units": 300, "remainder_num": 0},
            {"party": "BO", "base_units": 700, "extra_units": 0, "units": 700, "remainder_num": 0},
        ],
        "leftover_units": 0,
        "leftover_order": [],
        "share_sum": 2,
        "share_gcd": 2,
        "share_ratio": "1:1",
        "assigned_units": 1000,
        "conserved": True,
    }
    forged = payload(
        [{"party": "ANA", "shares": 1}, {"party": "BO", "shares": 1}], allocation=claimed
    )
    assert direct_vm.run_validator(leader_result=forged) is True

    stored = json.loads(ledger.get_allocation("split-1"))
    by_party = {row["party"]: row["units"] for row in stored["rows"]}
    assert by_party == {"ANA": 500, "BO": 500}
    assert stored["rows"][0]["base_units"] == 500
```
