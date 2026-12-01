# AI Trading Intelligence: Multi-Market Trading Advisor

A personal advisory system for the Saudi Exchange (Tadawul) and US equities (NASDAQ/NYSE).
It analyses markets, proposes trades and enforces a hard risk policy. **It never places orders.**
The investor carries out every trade by hand and records it in the ledger.

> **Status: v0.6, investment engine intel-1** (see [docs/INVESTMENT_ENGINE.md](docs/INVESTMENT_ENGINE.md)). Primary market: US.
> Runs on the investor's Windows laptop: see [docs/DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md).
> Nothing in this repository is investment advice, and no performance figure has been measured yet.

## Start here

| Document | Purpose |
|---|---|
| [docs/FEASIBILITY_STUDY.md](docs/FEASIBILITY_STUDY.md) | **Read first.** Findings, cost economics and the decisions that need approval |
| [docs/DATA_PROVIDERS.md](docs/DATA_PROVIDERS.md) | Market-data provider comparison, with sources and verification status |
| [docs/BROKER_RESEARCH.md](docs/BROKER_RESEARCH.md) | Broker API, paper-trading and eligibility research |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System design: modular monolith, workers, signal pipeline |
| [docs/RISK_POLICY.md](docs/RISK_POLICY.md) | Hard risk rules that no agent or model can override |
| [docs/STRATEGY_DOCUMENTATION.md](docs/STRATEGY_DOCUMENTATION.md) | Strategy families, rules and the validation gates each must pass |
| [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) | Draft data model |
| [docs/SECURITY.md](docs/SECURITY.md) | Security and execution policy |
| [docs/PROJECT_PLAN.md](docs/PROJECT_PLAN.md) | Milestones, acceptance criteria, backlog, decision log |
| [docs/CHANGELOG.md](docs/CHANGELOG.md) | Change history |

These documents are placeholders until their milestone starts: `API_DOCUMENTATION.md`,
`BACKTESTING_REPORTS.md`, `DEPLOYMENT_GUIDE.md` and `TESTING_REPORT.md`.
