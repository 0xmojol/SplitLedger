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
