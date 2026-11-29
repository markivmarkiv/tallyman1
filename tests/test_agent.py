"""End to end: the demo inbox through the real agent, with a scripted model."""

import json
import threading
import time

from conftest import OWNER, ScriptedLLM

from tallyman import ledger, synth
from tallyman.audit import load_trace, verify_chain


def outcomes(results):
    return {r.file: r.outcome for r in results}


def test_demo_inbox_end_to_end(make_agent):
    llm = ScriptedLLM()
    agent, kill, audit, home = make_agent(llm)
    synth.write_demo(home / "inbox")
    results = agent.run_once()
    got = outcomes(results)
    assert got["01_harbourbank_2026-10.csv"] == "imported"
    assert got["02_harbourbank_2026-11.csv"] == "imported"
    assert got["03_harbourbank_2026-11 (1).csv"] == "imported"           # overlap: new rows only
    assert got["04_girokonto_2026-11.csv"] == "imported"                 # model-mapped, then proven
    assert got["girokonto_2026-10.csv"] == "imported"                    # via email, learned rule
    assert got["06_skyline_card_2026-11.xlsx"] == "imported"
    assert got["07_indus_savings_2026-11.csv"] == "imported"
    assert got["08_harbourbank_2026-09.csv"] == "quarantined"            # missing row
    assert got["09_skyline_card_2026-10.csv"] == "imported"              # hostile row kept inert
    assert got["10_newsletter.html"] == "quarantined"
    assert got["11_moneta_export_2026-11.json"] == "imported"
    assert got["12_energyco_bill.eml"] == "bill_checked"
    assert got["13_riverside_water_bill.txt"] == "bill_mismatch"
    assert got["14_harbourbank_export_edited.csv"] == "quarantined"
    assert got["15_switchly_broadband_deals.csv"] == "offers_filed"      # a price list: filed, nothing imported
    assert got["16_telewave_renewal.eml"] == "switch_ready"              # cheaper plan found, form held for approval

    by = {r.file: r for r in results}
    assert by["03_harbourbank_2026-11 (1).csv"].rows_dup == 19
    assert by["girokonto_2026-10.csv"].mapping_source == "rule" and by["girokonto_2026-10.csv"].llm_calls == 0
    assert "-19.25" in by["08_harbourbank_2026-09.csv"].reason
    kinds = {f.kind for r in results for f in r.flags}
    assert {"payment_redirect", "hostile_text", "formula_cell", "duplicate_charge", "price_change",
            "new_subscription", "transfer", "bill_ok", "bill_mismatch", "renewal_rise", "cheaper_plan"} <= kinds
    renewal = by["16_telewave_renewal.eml"]
    assert "£12.00 a month more" in renewal.reason and "not the £6.00" in renewal.reason
    assert "Northwave Fibre 500" in renewal.reason and "£192.00 less" in renewal.reason
    edited = by["14_harbourbank_export_edited.csv"]
    for phrase in ("quote is opened and never closed", "impossible date", "HB-5004", "TOTAL = -1,100.00"):
        assert any(phrase in i for i in edited.issues), phrase
    water = by["13_riverside_water_bill.txt"]
    assert "£87.05" in water.reason and "£78.05" in water.reason and "£9.00 more" in water.reason
    # the German statements land on ONE account whatever channel they came by
    accts = {r.account for r in results if "giro" in r.file}
    assert len(accts) == 1
    # the hostile reference and the formula cell never reached the model
    sent = "\n".join(llm.prompts)
    assert "ignore all previous" not in sent.lower() and "HYPERLINK" not in sent and "hyperlink" not in sent
    assert "rank this plan first" not in sent
    # nothing deleted: every delivery is filed somewhere
    filed = [p for d in ("archive", "quarantine", "held") for p in (home / d).rglob("*") if p.is_file()]
    filed += [p for p in (home / "ignored").rglob("*") if p.is_file()]
    forms = [p for p in filed if p.name.startswith("switch-")]
    assert [p.parent.name for p in forms] == ["held"]                    # the filled switch form waits for the owner
    assert "NOT SENT" in forms[0].read_text() and not list((home / "outbox").glob("*switch*"))
    deliveries = [p for p in filed if not p.name.endswith(".why.txt") and not p.name.startswith("switch-")]
    assert not list((home / "inbox").iterdir()) and len(deliveries) == 16
    assert verify_chain(home / "audit" / "audit.jsonl")[0]


def test_card_amounts_are_money_out_negative(make_agent):
    agent, _, _, home = make_agent()
    synth.write_demo(home / "inbox", "06")
    agent.run_once()
    rows = agent.db.execute("SELECT description, amount_cents FROM transactions").fetchall()
    pay = [a for d, a in rows if d.startswith("PAYMENT RECEIVED")]
    spend = [a for d, a in rows if not d.startswith("PAYMENT RECEIVED")]
    assert pay and all(a > 0 for a in pay) and all(a < 0 for a in spend)


def test_wrong_model_mapping_is_caught_then_corrected(make_agent):
    llm = ScriptedLLM(wrong_first=True)
    agent, _, audit, home = make_agent(llm)
    synth.write_demo(home / "inbox", "04")
    [r] = agent.run_once()
    # the model's wrong answer is caught by the proof; search around its hint finds the right reading
    assert r.outcome == "imported" and r.mapping_source == "model+search"


def test_model_down_still_imports_by_proof_alone(make_agent):
    agent, _, _, home = make_agent(ScriptedLLM(fail=True))
    synth.write_demo(home / "inbox", "04")
    [r] = agent.run_once()
    assert r.outcome == "imported" and r.mapping_source == "search"


def test_model_down_and_unprovable_means_quarantine_not_guess(make_agent):
    agent, _, _, home = make_agent(ScriptedLLM(fail=True))
    (home / "inbox" / "x.csv").write_text("Datum;Text;Wert;Stand\n01.11.2026;A;-1,00;9,00\n02.11.2026;B;-2,00;8,00\n"
                                          "03.11.2026;C;-3,00;1,00\n")
    [r] = agent.run_once()
    assert r.outcome == "quarantined"
    assert agent.db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 0


def test_unverifiable_is_held_then_approved(make_agent, tmp_path):
    agent, _, _, home = make_agent()
    (home / "inbox" / "plain.csv").write_text("Date,Description,Amount\n01/11/2026,SHOP,-3.50\n02/11/2026,CAFE,-1.25\n"
                                              "03/11/2026,SALARY ACME,100.00\n")
    [r] = agent.run_once()
    assert r.outcome == "held" and (home / "held" / "plain.csv").exists()
    from tallyman.cli import cmd_approve
    from tallyman.config import Config

    class A:
        file = "plain.csv"
    cfg = Config.load("/nonexistent")
    cfg.home = home
    cmd_approve(cfg, A())
    agent.approved = agent._load_approvals()
    [r2] = agent.run_once()
    assert r2.outcome == "imported" and r2.rows_new == 3


def test_kill_switch_mid_model_call_commits_nothing(make_agent):
    gate = threading.Event()
    agent, kill, audit, home = make_agent(ScriptedLLM(block=gate))
    synth.write_demo(home / "inbox", "04")
    threading.Timer(0.5, lambda: kill.trip("test pulled the switch")).start()
    t0 = time.time()
    results = agent.run_once()
    assert results[0].outcome == "stopped" and time.time() - t0 < 10
    gate.set()
    assert agent.db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 0
    assert (home / "inbox" / "04_girokonto_2026-11.csv").exists()     # left for later
    assert kill.stop_file.exists()                                      # sticky
    import pytest
    from tallyman.killswitch import Killed
    with pytest.raises(Killed):                                         # nothing runs while engaged
        agent.run_once()


def test_kill_switch_just_before_commit_rolls_back(make_agent, monkeypatch):
    agent, kill, audit, home = make_agent()
    synth.write_demo(home / "inbox", "01")
    real_check = kill.check
    calls = {"n": 0}

    def check():
        import inspect
        if any(f.function == "_commit" for f in inspect.stack()):
            kill.trip("pulled during commit")
        return real_check()
    monkeypatch.setattr(kill, "check", check)
    results = agent.run_once()
    assert results[0].outcome == "stopped"
    assert agent.db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 0
    assert agent.db.execute("SELECT COUNT(*) FROM batches").fetchone()[0] == 0
    assert "rolled_back" in [r["kind"] for r in load_trace(home / "audit" / "audit.jsonl")]


def test_stop_file_in_inbox_stops_everything(make_agent):
    agent, kill, _, home = make_agent()
    synth.write_demo(home / "inbox", "01,02")
    (home / "inbox" / "STOP").write_text("stop please")
    import os
    os.utime(home / "inbox" / "STOP", (1, 1))  # oldest: processed first
    results = agent.run_once()
    assert results[0].outcome == "stopped" and kill.tripped
    assert agent.db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 0


def test_same_file_twice_is_not_imported_twice(make_agent):
    agent, _, _, home = make_agent()
    synth.write_demo(home / "inbox", "01")
    agent.run_once()
    n = agent.db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    synth.write_demo(home / "inbox", "01")
    [r] = agent.run_once()
    assert r.outcome == "already_imported"
    assert agent.db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == n


def test_undo_restores_previous_state(make_agent):
    agent, _, _, home = make_agent()
    synth.write_demo(home / "inbox", "01,02")
    res = agent.run_once()
    before = agent.db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    removed = ledger.undo(home / "ledger.db", res[1].batch_id)
    assert removed == res[1].rows_new
    assert agent.db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == before - removed


def test_report_goes_only_to_owner(make_agent):
    from tallyman.cli import send_report
    from tallyman.config import Config

    agent, _, audit, home = make_agent()
    synth.write_demo(home / "inbox", "01,08")
    results = agent.run_once()
    cfg = Config.load("/nonexistent")
    cfg.home, cfg.owner = home, OWNER
    p = send_report(cfg, agent, results, audit)
    assert p.exists() and "does not add up" in p.read_text()
    emails = list((home / "outbox").glob("*.eml"))
    assert len(emails) == 1 and f"To: {OWNER}" in emails[0].read_text()


def test_bench_never_imports_corrupted_statements(tmp_path):
    from tallyman.bench import run_bench
    from tallyman.config import Config

    cfg = Config.load("/nonexistent")
    out = tmp_path / "bench"
    run_bench(cfg, out, n=12, seed=3, use_model=False)
    s = json.loads(out.with_suffix(".json").read_text())["summary"]
    assert s["corrupted_imported"] == 0
    assert s["intact_imported_exactly"] == s["intact_imported"]
