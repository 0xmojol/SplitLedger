# SplitLedger

An exact division primitive for GenLayer Intelligent Contracts.

SplitLedger divides a fixed, indivisible pool between parties with integer shares, and
it never loses or invents a unit. The pool, the shares, the base division, the
leftover, the order the leftover is handed out in, and the share ratio reduced to
lowest terms are all computed inside the contract. A model reads a short brief and
reports how many shares each named party claims. That is the only thing it is asked
for.

The problem is older than blockchains: five people owe a bill of 100001 units and hold
shares of 5, 3 and 2. Proportional division gives 50000.5, 30000.3 and 20000.2. The
unit that cannot be split has to go somewhere, and whoever writes the code decides
silently. SplitLedger makes that decision a named policy, counts the leftover, reports
who received it, and makes the whole allocation reproducible by every validator. Two
different readers of the same brief have to arrive at the same unit counts, or the
write does not finalise.

## Why this needs consensus at all

The arithmetic is not the hard part. Reading the brief is. Somebody writes "ana takes
half the invoice, bo three parts in ten, cy two parts in ten, and nobody carries more
than that", and the share table has to come out of that sentence. That is a language
task, so it belongs to the model. Everything after the share table is a numeric
consequence, so it belongs to code.

GenLayer gives the contract both halves in one place: a non deterministic read for the
shares, then a validator that re-reads the same brief, rebuilds the allocation from its
own reading, and compares. The comparison is not on the wording. It is on the party by
party unit counts, the leftover count, the order the leftover was handed out, the
reduced ratio and the conserved total. Two readings that happen to word things
differently but hand the same parties the same units agree.

## The arithmetic

All values are integers. Nothing is estimated and nothing is rounded away.

For every party:

- `exact_numerator = total_units * shares`
- `base_units = exact_numerator // share_sum`
- `remainder_num` is the exact numerator minus `base_units * share_sum`
- `leftover` is the pool minus the sum of every `base_units`

The leftover is always smaller than the number of parties, because the sum of the
individual floors can fall short of the total by less than one unit per party. It is
then handed out by the policy:

- `LARGEST_REMAINDER`: one unit at a time, in order of decreasing `remainder_num`,
  ties broken by party name in ascending order.
- `LARGEST_SHARE_HOLDER`: the whole leftover goes to the party with the largest share,
  ties broken by party name in ascending order.

Both policies conserve the pool. They differ only in who absorbs the fractional
remainder, and the difference is visible in the store:

    pool 999983, shares ANA 7, BO 11, CY 13

    LARGEST_REMAINDER      ANA 225802  BO 354833  CY 419348   leftover 2, order [CY, BO]
    LARGEST_SHARE_HOLDER   ANA 225802  BO 354832  CY 419349   leftover 2, order [CY]

The share ratio is reduced with the greatest common divisor, so shares of 4 and 2 are
reported as `2:1` together with `share_gcd = 2`. The reduced ratio is what the
validator compares, which is why a reader that says 2 and 2 agrees with a reader that
says 5 and 5 for the same pool: the consequence is the same.

## State machine

    open_split       any account        OPEN
    challenge_split  any account        OPEN stays OPEN when the re-read agrees and the
                                        challenger is the opener (recorded, never a
                                        second signature)
                                        OPEN becomes CONFIRMED when a second account
                                        re-reads and the allocation matches
                                        OPEN or CONFIRMED becomes CHALLENGED when the
                                        allocations differ
    confirm_split    a second account   OPEN becomes CONFIRMED
    settle_split     opener or the      CONFIRMED becomes SETTLED, numbers frozen
                     confirming account

Finality is bilateral on purpose. One account writing an allocation is a proposal. A
second account confirming it, or re-reading the brief independently and landing on the
same units, is what makes it settleable. A disagreement does not pick a winner: it
records the exact delta for every party, keeps the original allocation untouched, and
puts the split in `CHALLENGED` where nothing can be settled.

## Methods

| Method | Kind | What it does |
| --- | --- | --- |
| `open_split(split_id, policy, parties, total_units, brief)` | write | Reads the brief through consensus and stores the allocation |
| `challenge_split(split_id, brief)` | write | Re-reads from another brief, records per party deltas |
| `confirm_split(split_id)` | write | Second account confirms the stored allocation |
| `settle_split(split_id)` | write | Freezes a confirmed allocation |
| `get_policies()` | view | The leftover policies, readable with nothing stored |
| `get_split(split_id)` | view | The whole record, including every challenge |
| `get_allocation(split_id)` | view | The numbers only |
| `get_challenges(split_id)` | view | The challenge log |
| `get_totals()` | view | Counts across all splits |

A stored allocation looks like this:

    {
      "policy": "LARGEST_REMAINDER",
      "parties": ["ANA", "BO", "CY"],
      "total_units": 100001,
      "allocation": {
        "share_sum": 10,
        "share_gcd": 1,
        "share_ratio": "5:3:2",
        "leftover_units": 1,
        "leftover_order": ["ANA"],
        "assigned_units": 100001,
        "conserved": true,
        "rows": [
          {"party": "ANA", "base_units": 50000, "extra_units": 1, "units": 50001, "remainder_num": 5},
          {"party": "BO", "base_units": 30000, "extra_units": 0, "units": 30000, "remainder_num": 3},
          {"party": "CY", "base_units": 20000, "extra_units": 0, "units": 20000, "remainder_num": 2}
        ]
      },
      "status": "OPEN"
    }

## Bounds

| Bound | Value |
| --- | --- |
| Parties per split | 2 to 10 |
| Shares per party | 1 to 1000000 |
| Sum of shares | at most 10000000 |
| Pool | 1 to 1000000000000 units |
| Brief | 12 to 600 characters, at most 90 words |
| Challenges per split | 3 |

The pool and the shares are the caller's numbers, not the model's. The model can only
report shares inside these bounds, and it cannot add a party that is not in the roster,
cannot leave one out, and cannot report a share twice.

## What a validator refuses

A validator refuses a leader result when:

- a party is outside its own roster
- the same party appears twice
- a party from the roster is missing
- a share is not a whole positive number inside the bounds
- the split identifier or the kind of read does not match
- the leader gave up while the validator could read the brief
- the allocation rebuilt from the leader's shares differs from the allocation rebuilt
  from its own reading, in any party's unit count, the leftover count, the order the
  leftover was handed out in, the reduced ratio, the assigned total, or conservation
- the leader result is an error rather than a return

What it deliberately does not do: it does not read the numbers a leader writes next to
its share table. The allocation is recomputed from the shares by the code on both
sides, so a fabricated allocation block is ignored rather than trusted.

## Tests

    python -m pytest tests/direct -q
    54 passed

`tests/direct/test_deterministic_layer.py` covers the arithmetic and the state machine
with mocked readings: base and leftover placement, the tie break, the greatest common
divisor, both policies, the leftover bound, refusals for unknown, duplicated, zero,
fractional and missing shares, roster bounds, pool bounds, brief bounds, the bilateral
confirmation, settlement, and the challenge path including the limit.

`tests/direct/test_consensus_layer.py` covers agreement and refusal at the consensus
step: same reading, reordered parties, a ratio written in larger numbers, a pool with
two leftover units, both policies, a challenge read, and refusals for a party outside
the roster, a duplicated party, a zero or fractional share, a missing party, a wrong
split, a wrong kind of read, a leader that gave up, a leader error, and a share table
that moves units.

`tests/integration/test_deploy.py` deploys against a running network and asserts five
validators agree.

## Deployed

Studionet, contract `0x576977b6A440F4d6c0c1FBb0AF7F4a2463eD2869`. Every value below was
read back from the chain with `eth_getTransactionByHash` against
`https://studio.genlayer.com/api`, not copied from a receipt by hand.

| Call | Method | Transaction | Observed |
| --- | --- | --- | --- |
| deploy | `__init__` | `0x81e0df3794246ea1bf130a9519d7ab141035b047d17d90071a1609ea3d5c70eb` | FINALIZED, MAJORITY_AGREE, leader SUCCESS, 3 agree and 2 idle |
| 1 | `open_split` | `0xab51e847ac86b7493520c35d4a769e1ab42ee8a183ea213cf99c8ca75443945a` | pool 100001 over 5:3:2 gives 50001, 30000, 20000, leftover 1 to ANA, conserved |
| 2 | `challenge_split` | `0xef5ea51c52ee741c90ea1a9d9cbdb96774c5003020c3b8fce56d2436b816a436` | AGREED, 0 parties diverged, opener re-read recorded, status stays OPEN |
| 3 | `open_split` | `0x1d76df62a0388d844e7ef6f6724f1d724f54f8b2020f85cbd4f7ece06dc05239` | pool 999983 over 7:11:13 under LARGEST_SHARE_HOLDER gives 225802, 354832, 419349, leftover 2 to CY |
| 4 | `challenge_split` | `0xe961f3362cf02faecbfb24bba1e914afcb9e9b92ca4714fba4da89be0326a12f` | DIVERGED, 3 parties, deltas 374189, -154836, -219353, status CHALLENGED, stored allocation unchanged |
| 5 | `open_split` | `0x1f027788eca5111ca302b405f12841021c0e407975d86024edbe03987487b6fe` | pool 2401 over 4:2 reduces to 2:1 with gcd 2 and gives 1601, 800, leftover 1 to ANA |

Every transaction above is also at `https://explorer-studio.genlayer.com/tx/<hash>`.

## Limitations

SplitLedger records an agreement. It does not move funds, does not hold collateral, and
a settled allocation is a signed off statement rather than a transfer. The policies,
the tie breaks and the bounds in this file are an illustrative teaching table, not an
accounting standard, a tax allocation method, or legal advice. Two policies are shipped
because two are enough to show that the leftover rule is a choice made by the contract
and not by the model; adding more is a matter of adding a row to `POLICIES` and a
branch in `_apportion`.

## Repo layout

    SplitLedger/
      contracts/split_ledger.py
      tests/direct/test_deterministic_layer.py
      tests/direct/test_consensus_layer.py
      tests/integration/test_deploy.py
      requirements.txt
      .gitignore
      LICENSE
      README.md

## Reading order

1. `contracts/split_ledger.py`, module docstring, then `_apportion`.
2. `_consensus_shares`, which is the only place a model is asked anything.
3. `challenge_split`, which is the part that differs from a normal verification.
4. `tests/direct/test_deterministic_layer.py`, the arithmetic cases.
5. `tests/direct/test_consensus_layer.py`, the refusals.
