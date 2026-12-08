<!-- Workflow run 48005413095 (commit 8c22a4c), artifact lifecycle-timeout; fake cloud (moto), no AWS call, AWS spend USD 0.00. -->
# Lifecycle simulation: timeout

Deployment `sim065003` on the fake cloud (moto); release v0.4.0; AWS spend USD 0.00.

| Stage | Step outcome (GitHub) | Stage record |
|---|---|---|
| preflight | success | success |
| deploy | success | success |
| smoke | success | success |
| benchmark | failure | timeout-expected |
| export | success | success |
| destroy | success | success |
| audit | success | success |
| reconcile | success | success |

Residual audit clean: True; foreign resources intact: True; evidence verified before destroy: True.
