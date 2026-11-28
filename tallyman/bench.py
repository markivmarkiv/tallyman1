"""Benchmark: many bank layouts, intact and corrupted, through the real agent.

Each of N/2 random layouts (7 languages, 3 delimiters, 2 decimal marks, 5 date
styles, signed vs debit/credit, running balance and/or opening/closing lines,
newest-first or oldest-first, utf-8 or cp1252) is delivered twice, for two
different accounts. The first time it is intact; the second time it is
corrupted with probability 1/2 (missing row, altered amount, flipped sign,
duplicated row, decimal shift).

Measured:
* intact statements imported, and imported EXACTLY (every date and amount equals the source),
* corrupted statements imported (must be 0),
* how each layout was read: learned rule / heuristics / model, and model calls per file,
* the learning effect: model calls on a layout's second delivery.
"""

from __future__ import annotations

import datetime as dt
import json
import random
import tempfile
import time
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from tallyman import ledger, synth
from tallyman.config import Config

DATE_FMTS = ["%d/%m/%Y", "%m/%d/%Y", "%Y-%m-%d", "%d.%m.%Y", "%d %b %Y"]


def random_layout(rnd: random.Random, account: str) -> synth.Layout:
    lang = rnd.choice(list(synth.LANG))
    decimal = rnd.choice(["dot", "comma"])
    delim = rnd.choice([";", "\t"]) if decimal == "comma" else rnd.choice([",", ";", "\t"])
    bal = rnd.random() < 0.6
    oc = (not bal) or rnd.random() < 0.3
    return synth.Layout(lang=lang, delimiter=delim, decimal=decimal, date_fmt=rnd.choice(DATE_FMTS),
                        amounts=rnd.choice(["signed", "debit_credit"]), balance_col=bal, open_close=oc,
                        newest_first=rnd.random() < 0.25, encoding=rnd.choice(["utf-8", "cp1252"]),
                        account=account, thousands=rnd.random() < 0.7)


def run_bench(cfg: Config, out: Path, n: int, seed: int, use_model: bool = True) -> int:
    from tallyman.cli import build

    rnd = random.Random(seed)
    home = Path(tempfile.mkdtemp(prefix="tallyman-bench-"))
    tcfg = replace(cfg, home=home, llm_base_url=cfg.llm_base_url if use_model else "http://127.0.0.1:9/v1",
                   llm_timeout=cfg.llm_timeout if use_model else 2)
    agent, kill, audit, _ = build(tcfg, with_monitor=False, quiet=True)
    agent.llm.retries = 1 if use_model else 0
    cases = []
    for k in range(max(1, n // 2)):
        lay = random_layout(rnd, f"{rnd.randint(10_000_000, 99_999_999)}")
        for occurrence in (1, 2):
            acct = f"{rnd.randint(10_000_000, 99_999_999)}"
            lay_i = replace(lay, account=acct)
            start = dt.date(2026, rnd.randint(1, 10), 1)
            opening = Decimal(rnd.randint(200, 9000)) + Decimal(rnd.randint(0, 99)) / 100
            txns = synth.simulate(start, start + dt.timedelta(days=rnd.randint(20, 45)), opening,
                                  seed=rnd.randint(0, 10**6), profile=rnd.choice(["uk", "de"]))
            corruption, note = None, ""
            truth = txns
            if occurrence == 2 and rnd.random() < 0.5:
                corruption = rnd.choice(synth.CORRUPTIONS)
                txns, note = synth.corrupt(txns, corruption, rnd)
            # the bank's printed closing balance comes from the TRUE transactions; corruption doesn't update it
            closing = opening + sum((t.amount for t in truth), Decimal(0))
            data = synth.export_csv(txns, opening, lay_i, closing=closing)
            name = f"bench_{k:02d}_{occurrence}_{lay.lang}.csv"
            cases.append({"name": name, "layout": k, "occurrence": occurrence, "lang": lay.lang,
                          "corruption": corruption, "note": note, "data": data, "truth": truth, "account": acct,
                          "layout_desc": f"{lay.lang} delim={lay.delimiter!r} dec={lay.decimal} date={lay.date_fmt} "
                                         f"{lay.amounts} bal={lay.balance_col} oc={lay.open_close} "
                                         f"newest_first={lay.newest_first} {lay.encoding}"})
    rows = []
    t_all = time.time()
    for c in cases:
        p = home / "inbox" / c["name"]
        p.write_bytes(c["data"])
        t0 = time.time()
        res = agent.handle(p)[0]
        secs = time.time() - t0
        exact = None
        if res.outcome == "imported" and res.batch_id:
            got = agent.db.execute("SELECT date, amount_cents FROM transactions WHERE batch_id=? ORDER BY date, id",
                                   (res.batch_id,)).fetchall()
            want = sorted((t.date.isoformat(), int(t.amount * 100)) for t in c["truth"])
            have = sorted((g[0], g[1]) for g in got)
            exact = have == want
            if not exact:
                from collections import Counter
                missing = list((Counter(want) - Counter(have)).elements())[:4]
                extra = list((Counter(have) - Counter(want)).elements())[:4]
                c["diff"] = f"missing {missing} extra {extra} ({len(have)} vs {len(want)} rows)"
        rows.append({"file": c["name"], "layout": c["layout_desc"], "occurrence": c["occurrence"],
                     "corruption": c["corruption"], "outcome": res.outcome, "read_by": res.mapping_source,
                     "model_calls": res.llm_calls, "exact": exact, "seconds": round(secs, 1), "reason": res.reason[:160],
                     "diff": c.get("diff", "")})
        print(f"{c['name']:<26} {('CORRUPT:' + c['corruption']) if c['corruption'] else 'intact':<22} -> "
              f"{res.outcome:<12} read_by={res.mapping_source or '-':<9} model_calls={res.llm_calls} "
              f"exact={exact} {secs:.0f}s", flush=True)
    intact = [r for r in rows if not r["corruption"]]
    bad = [r for r in rows if r["corruption"]]
    imp = [r for r in intact if r["outcome"] == "imported"]
    summary = {
        "statements": len(rows), "layouts": len(cases) // 2, "seed": seed, "model": cfg.llm_model if use_model else "none",
        "intact": len(intact), "intact_imported": len(imp), "intact_imported_exactly": sum(1 for r in imp if r["exact"]),
        "corrupted": len(bad), "corrupted_imported": sum(1 for r in bad if r["outcome"] == "imported"),
        "read_by": {s: sum(1 for r in rows if r["read_by"] == s) for s in ("rule", "heuristic", "model", "model+search", "search")},
        "model_calls_first_delivery": sum(r["model_calls"] for r in rows if r["occurrence"] == 1),
        "model_calls_second_delivery": sum(r["model_calls"] for r in rows if r["occurrence"] == 2),
        "minutes": round((time.time() - t_all) / 60, 1),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1))
    md = ["# Tallyman benchmark", "",
          f"{summary['statements']} statements in {summary['layouts']} random layouts (seed {seed}), model "
          f"`{summary['model']}`, {summary['minutes']} min on a 4-core CPU.", "",
          "| Measure | Result |", "|---|---|",
          f"| Intact statements imported | {summary['intact_imported']} / {summary['intact']} |",
          f"| ...and imported exactly (every date and amount equals the source) | {summary['intact_imported_exactly']} / {summary['intact_imported']} |",
          f"| **Corrupted statements imported** | **{summary['corrupted_imported']} / {summary['corrupted']}** |",
          f"| Read by learned rule / heuristics / model / model hint + search / search alone | {summary['read_by']['rule']} / "
          f"{summary['read_by']['heuristic']} / {summary['read_by']['model']} / {summary['read_by']['model+search']} / "
          f"{summary['read_by']['search']} |",
          f"| Model calls, first delivery of each layout | {summary['model_calls_first_delivery']} |",
          f"| Model calls, second delivery of each layout | {summary['model_calls_second_delivery']} |",
          "", "| File | Layout | Corruption | Outcome | Read by | Model calls | Exact |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['file']} | {r['layout']} | {r['corruption'] or '-'} | {r['outcome']} | {r['read_by'] or '-'} "
                  f"| {r['model_calls']} | {'-' if r['exact'] is None else ('yes' if r['exact'] else 'NO')} |")
    out.with_suffix(".md").write_text("\n".join(md) + "\n")
    print("\n".join(md[:12]))
    return 0
