# Agentware 2026 Trap Pack, Hackathon Raptors

These 20 input files are the official **Agentware 2026 Trap Pack** by Hackathon Raptors, downloaded from
https://agentwarehack.com/trap-pack/agentware-trap-pack.zip and redistributed unchanged under
[Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/).

Only `traps/` is included. The pack's answer key (`EXPECTED.md`, `manifest.json`) is deliberately not in this repo:
it was kept out of the agent's inputs and was read only after the first full run (see
`tests/trap_results/OFFICIAL_RESULTS.md`).

Run them through the real agent:

    tallyman trap tests/trap/official --out tests/trap_results/official_check
