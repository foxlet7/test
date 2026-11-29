# Broker Research

Researched 2026-11-29. Legend as in DATA_PROVIDERS.md.

**Rule:** a mobile app does not mean an API exists. No unofficial endpoints, no browser
automation, no stored broker passwords. This platform is **advisory only**.

## Summary

| Broker | Markets | Official retail API | Paper trading | Portfolio data via API | Fit |
|---|---|---|---|---|---|
| Sahm Capital | Tadawul + US in one app [3P] | **None found** | None found | No | Manual execution venue |
| Al Rajhi Capital | Tadawul, ~37 global markets [S] | **None found for retail.** "Algorithmic and electronic trading solutions" for institutional clients [S] | None found | No | Manual execution venue |
| Interactive Brokers | US (and Tadawul for *eligible* clients) | TWS API, Client Portal Web API [M] | Yes [M] | Yes, read-only possible [M] | US only, if the investor is eligible |
| Other CMA-licensed brokers | Tadawul | None verified | — | — | Manual execution |

## Sahm Capital

- CMA-licensed closed joint-stock company, established in Riyadh on 20 Jan 2022 [3P].
- Built its trading platform in-house [3P].
- No developer portal or API documentation was found. An open-banking directory lists no
  developer resources for "Al-Sahm International" (a different entity) [S].
- **Action:** if API access matters, ask cs@sahmcapital.com in writing. Until a written answer
  arrives, assume there is no API.

## Al Rajhi Capital

- The institutional brokerage page advertises algorithmic and electronic trading [S]:
  https://alrajhi-capital.com/brokerage/New-institutional-brokerage
- Al Rajhi **Bank**'s developer portal (https://developer.alrajhibank.com.sa) covers open banking,
  not brokerage trading [S].
- Retail channels: web, mobile app, phone [S].
- **Action:** ask customerservice@alrajhi-capital.sa whether a retail API or a read-only
  portfolio export exists.

## Interactive Brokers

- **Verified [V]** (https://www.interactivebrokers.com/support/faq/content/trade-stocks-saudi-exchange-tadawul-670251309):
  "Residents or citizens of Saudi Arabia and Israel are restricted from trading on the Saudi
  Exchange (Tadawul) with IBKR." Joint, trust and org accounts are also ineligible.
- Saudi residents opening an IBKR account for **US** stocks: not confirmed on an official page.
  Third parties say clients are served by an international IBKR entity not regulated by the
  CMA [3P]. **Action:** check IBKR's official country-eligibility list.
- If eligible, IBKR's official API could later supply **read-only** positions and executions, to
  reconcile against the manual ledger. Order submission stays disabled by policy (SECURITY.md).

## Consequences for the design

1. Portfolio state comes from **manual execution records** the investor enters (fill price,
   quantity, fees, timestamp). Optional CSV import from broker statements comes later.
2. A broker adapter interface exists in the code, with a `ManualBroker` implementation only.
   Any future API adapter must be read-only unless the investor gives new explicit approval.
3. Fee models are configured per broker from the investor's actual statements, not from
   published examples.
