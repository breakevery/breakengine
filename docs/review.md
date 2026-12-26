# Owner review checklist

[简体中文](review.zh-CN.md)

This checklist separates reproducible engineering results from decisions that only the owner can make. All items below remain open. Use a fresh `check` report tied to a source digest.

## Examine the evidence

- [ ] Compare `environment.json`, `sources.json` and the intended revision. Require the exact clean source tree, no unreviewed files, all cases accounted for, and a second project under `fresh/`.
- [ ] Check the real dispatch trace against the receipt references and independent reconstruction. Inspect the two nested interruptions and the case with an unknown simulated external effect.
- [ ] Inspect the live grant change between INTENT and commit, the NTFS denial probes, and the first-error positions in mutated copies. Keep independent anchors outside the exports.
- [ ] Review [the threat model](security-model.md). Decide whether the tested OS and fixed identities meet the intended deployment. The synthetic owner option is not production authentication.
- [ ] Review the [license inventory](dependencies.md), selected runtime dependencies and actual distribution plan. Configure a private [security channel](../SECURITY.md) before requesting sensitive reports.

## Reconcile sources and decisions

- [ ] Obtain the original reference package in a separate folder and check its transfer manifest. Compare the full Charter v1.1 digest with [the cited value](history/README.md). Record differences for chapters 04, 05, 08–12, 16–17, 19–20 and appendices B and D.
- [ ] Locate the v1.0 project record, CONTRACT v0.2, approval history, original d1 text and fixtures. Keep any conflicting original. Reconcile numbering from authentic material only.
- [ ] Evaluate the R2 proposals about file tiers, the 2027-01-06 23:59 Beijing review point or earlier formal review, and possible reconstruction if records stay missing. No v1.2 or CONTRACT v0.3 has been adopted here.
- [ ] Review [the candidate map](../BREAKENGINE_CONTRACT.md) and [twelve ADRs](adr/README.md). In particular decide the trust root, authority and isolation model, retention and independent checkpoint custody before any freeze.
- [ ] Keep [T11–T20](testing.md#t11) separate. Interface freeze, migration support, formal G1 acceptance, merge and release each require their own decision.

The working branch is for review. CI contains no publication step. A green run gives no automatic approval.
