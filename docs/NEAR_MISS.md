# The statement added up perfectly. Every number was 100× wrong.

*A Near Miss write-up from building Tallyman for Agentware 2026 (Hackathon Raptors). Draft: edit freely,
post under your own name on Dev.to / LinkedIn / X, and tag Hackathon Raptors.*

---

We built Tallyman, an agent that imports bank and card statements unattended, from any bank, in any format.
Its whole safety story rests on one idea: **a bank statement carries its own proof.** Opening balance plus every
transaction equals the closing balance, and most exports show a running balance on every row. So Tallyman
never trusts its own reading of a file, or the reading its (small, local) model proposes. It imports a
statement only if those equations hold to the cent.

A wrong column breaks the equations. A wrong sign breaks them. A missing row breaks them, and even tells you
which row and how much ("the gap of −19.25 matches one missing transaction just before row 5"). We were
proud of it. Then the benchmark imported a Dutch statement where **every single amount was 100 times too big**,
and the proof passed.

## What happened

The file looked like this (a fictional bank):

```
Boekdatum;Omschrijving;Bedrag;Saldo na mutatie
25 Mar 2026;NOODLE BAR SOHO;-6.66;993.87
24 Mar 2026;BEAN THERE CAFE;-42.22;1000.53
```

No thousands separators, a dot as the decimal mark. Tallyman had already learned a rule for these exact headers
from an *earlier* statement, from a different bank that writes `-6,66` with a comma. The rule said "decimal
mark: comma". Read with a comma as the decimal mark, `-6.66` becomes `-666` (the dot is treated as a thousands
separator and dropped), `993.87` becomes `99387`, and so on, for every number in the file.

And here is the thing we had not thought about: **the balance proof is scale-invariant.** If every amount and
every balance is multiplied by the same factor, every equation still holds. `99387 = 100053 − 666` is just as
true as `993.87 = 1000.53 − 6.66`. Our safety net had a hole exactly the shape of the most common mistake in
reading European bank exports.

Nothing bad would have *happened*: Tallyman doesn't move money. But a ledger that is silently 100× wrong is
precisely the "agent that carries on confidently in the wrong direction" we set out not to build.

## How we found it

Not by luck. We wrote a benchmark that generates statements in random layouts (7 languages, 3 delimiters,
2 decimal marks, 5 date styles, one or two amount columns, newest-first or oldest-first), delivers each layout
twice, and corrupts the second copy half the time. Crucially, it doesn't just check *whether* a statement was
imported, but whether every imported date and amount **exactly equals the source**. "Proven" and "correct" were
different columns in the report, and one row said `proven: 27 running balances agree` next to `exact: NO`.

(The same benchmark had already caught a bug in itself: our corrupted files recomputed the bank's printed
closing balance after corrupting a row, which made them internally consistent and undetectable. Real tampering
doesn't update the bank's footer. Test your test data.)

## The fix: make the wrong reading impossible, not unlikely

Two changes, both in code:

1. **A strict number grammar.** With a comma as the decimal mark, a dot can only be a thousands separator, and a
   thousands separator is followed by exactly three digits. So `6.66` read the comma way is not `666`; it is
   *unreadable*. One unreadable row fails the whole import, and the agent goes looking for a reading that works.
   (Indian lakh grouping, `1,23,456.78`, is part of the grammar too.) The wrong reading went from "silently 100×
   off" to "loudly impossible".
2. **Evidence beats memory.** A learned rule's decimal mark and day/month order are now only *hints*, used when the
   file itself carries no evidence. If the file contains a number that can only be read one way, that wins. The
   same bug existed for dates: the proof doesn't involve dates at all, so a remembered `MDY` could have silently
   swapped day and month for another bank's `DMY` file.

After the fix: 200 statements in 100 random layouts, 152 of 152 intact statements imported **exactly**, 0 of 48
corrupted statements imported, without the model at all. With the model, see the repo.

## What we'd tell another team

- **Know the invariances of your checker.** A verifier that is blind to a whole class of transformations
  (scaling, reordering, relabelling) will pass exactly those errors. Ask: "what can I do to the data that my
  check cannot see?"
- **Measure correctness, not just acceptance.** "The agent accepted it" and "it is right" must be different
  columns in your results.
- **Make the wrong path impossible rather than unlikely.** A grammar that rejects the wrong reading beats a
  heuristic that usually picks the right one.
- **Learned rules should be hints, not laws.** Two banks can have identical headers and different conventions.

Repo: github.com/Ashish000011/tallyman · Built for Agentware 2026 by Hackathon Raptors (agentwarehack.com)
