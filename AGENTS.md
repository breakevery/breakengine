# BreakEngine engineering rules

[简体中文](AGENTS.zh-CN.md)

Use Charter v1.1 chapters 04 and 05 as the boundary. See the candidate mapping in BREAKENGINE_CONTRACT.md. Preserve existing changes, sources, locks and historical vectors.

- Deny by default. Declarations, applications, parameters and events confer no authority. Keep audit mandatory and close admission when durability is uncertain.
- Route managed changes through the bus. Core depends only on host-api. Keep platform code, domain types, graphics and AI out of core. Never persist an independently writable derived field.
- Keep full tests and record outcomes in docs/progress/BE-001.md. Keep credentials, personal paths and unreviewed logs out of samples.
- Draft an ADR for specification changes. Do not approve, freeze or release on behalf of the owner. Push only within explicit user authorization. Never rewrite history.
- Write primary documentation in English and pair each authored document with a Simplified Chinese version. Index both under docs/. Keep original source artifacts unchanged.
