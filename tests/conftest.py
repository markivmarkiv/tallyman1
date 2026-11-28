"""Offline harness: the real agent, ledger, firewall, policy and kill switch; only the model is scripted."""

from __future__ import annotations

import re
import threading

import pytest

from tallyman.agent import Agent
from tallyman.audit import AuditLog
from tallyman.killswitch import KillSwitch
from tallyman.llm import LLMError, LLMReply
from tallyman.policy import Policy

OWNER = "me@localhost"

DE = {"date": "Buchungstag", "description": ["Auftraggeber / Empfänger"], "amount": "Betrag (EUR)",
      "date_order": "DMY", "decimal": "comma", "opening_label": "Anfangssaldo", "closing_label": "Endsaldo",
      "account_label": "Kontonummer", "currency_code": "EUR"}
JSON = {"date": "bookedAt", "description": ["counterparty.name", "reference"], "amount": "amount.value",
        "balance": "balanceAfter", "currency": "amount.currency", "date_order": "YMD", "decimal": "dot",
        "account_label": "account.iban"}


class ScriptedLLM:
    model = "scripted"
    timeout = 20
    retries = 0

    def __init__(self, block: threading.Event | None = None, fail: bool = False, wrong_first: bool = False):
        self.block, self.fail, self.wrong_first = block, fail, wrong_first
        self.prompts: list[str] = []

    def chat_json(self, system, user, required, max_tokens=700):
        self.prompts.append(user)
        if self.block is not None:
            self.block.wait(20)
        if self.fail:
            raise LLMError("bad JSON: no JSON object in reply")
        if "Map the columns" in user:
            headers = re.findall(r"^- (.+)$", user.split("First rows")[0], re.M)
            data = DE if "Buchungstag" in headers else JSON if "bookedAt" in headers else {"date": headers[0]}
            if self.wrong_first and "previous mapping was wrong" not in user:
                data = dict(data, amount=data["description"][0])  # a text column as the amount: really wrong
            return LLMReply(data, "{}", 120, 60, 0.01, 1)
        return LLMReply({}, "{}", 50, 10, 0.01, 1)  # categories: nothing -> 'other'

    def cost(self, tokens):
        return 0.0


@pytest.fixture
def make_agent(tmp_path):
    def _make(llm=None, trusted=None):
        home = tmp_path / "home"
        kill = KillSwitch(home / "state")
        audit = AuditLog(home / "audit", home / "traces")
        agent = Agent(home, llm or ScriptedLLM(), Policy(home, OWNER), audit, kill, trusted or [])
        return agent, kill, audit, home

    return _make
