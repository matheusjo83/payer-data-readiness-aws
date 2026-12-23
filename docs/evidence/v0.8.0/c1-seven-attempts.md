# C1-smoke: seven attempts, from rc.1 to the first functional success

Recorded 2026-12-22 as source material for the project's articles. It summarizes the records linked below, which are not
changed; the analysis of rc.1 to rc.5 is in the [validation evolution](c1-validation-evolution.md). Durations are measured from GitHub
Actions; costs are booked estimates at gross list prices, not bills.

## 1. The attempts

| Candidate | Date (UTC) | Run, dispatch to end | Reached | Cause of the stop | Correction | Booked, USD |
|---|---|---|---|---|---|---|
| [rc.1](c1-attempt-1.md) | 12-13 | 3 min 31 s | plan | a Terraform rule refused the candidate's version format | version rule; recovery path | 0.01 |
| [rc.2](c1-rc2-cycle-1.md) | 12-14 | 5 min 42 s | apply, 45 resources | our own IAM deny refused tags written at creation | tag condition (ADR 0015) | 0.01 |
| [rc.3](c1-rc3-cycle-1.md) | 12-15 | 11 min 50 s | apply, 125 of 130 | IAM: the provider's definition validation call was not allowed | the action, for deploy and cleanup | 0.25 |
| [rc.4](c1-rc4-cycle-1.md) | 12-16 | 22 min 06 s | first task | the image wrote outside `/scratch` on a read-only root | working copy, declared volumes | 0.25 |
| [rc.5](c1-rc5-execution-1.md) | 12-22 | 25 min 15 s | third task | the staged inputs never reached the task | locked inputs through S3 | 0.16 |
| [rc.6](c1-rc6-execution-1.md) | 12-22 | 21 min 15 s | fourth task's state machine | the permissions boundary refused a call the role allowed | one action in the boundary | 0.14 |
| [**rc.7**](c1-rc7-execution-1.md) | 12-22 | 30 min 41 s | **the whole workload** | none | none | 0.20 |

Total booked: **USD 1.02** of the USD 4.00 allocation. USD 0.50 of it is rc.3 and rc.4, whose resources stayed up for about 2.8 h
each because the first destroy was refused. Provisional billing for those two together is USD 0.41 gross; rc.5 to rc.7 are not billed yet.

## 2. What the pattern shows

- **Each attempt got further, and none failed twice for the same cause.** Every defect was ours: configuration, IAM, container
  or integration. None was an AWS fault, and upstream was not changed.
- **Three of the six failures were IAM**, each on a different layer: an explicit deny (rc.2), a missing allow for a call the
  provider makes by itself (rc.3), and a ceiling over a correct allow (rc.6).
- **Teardown matured with the workload.** rc.1 to rc.4 needed recovery outside the campaign. rc.5, rc.6 and rc.7 exported,
  destroyed and audited by themselves.

| | rc.3 | rc.4 | rc.5 | rc.6 | rc.7 |
|---|---|---|---|---|---|
| Required indicators recorded, of 58 | 40 | 51 | 57 | 57 | **58** |
| Functional success | no | no | no | no | **yes** |
| Infrastructure active, h | about 2.75 | about 2.8 | 0.376 | 0.325 | 0.461 |

## 3. How validation changed

| After | What was added | What it would have caught |
|---|---|---|
| rc.2, rc.3 | creation context and the provider's own calls in the IAM matrix | rc.2, rc.3 |
| rc.4 | image tests on a read-only root | rc.4 |
| rc.5 | the contract rendered from Terraform, run locally with nothing added by hand | rc.5, and 0.8-91 before it reached AWS |
| rc.6 | every grant evaluated together with the boundary, and the calls the state machines make themselves; then the same in the AWS policy simulator with the live boundary | rc.6 |

The review before rc.6 was broad and still missed the boundary: it checked the role's policy, and the contract run applied the
boundary only to the tasks. It had concluded that no IAM change was needed. That conclusion was wrong, and cost one attempt of USD 0.14.

## 4. Engineering lessons

1. **Check the effective permission, not the policy.** An allow is real only after boundaries and denies are applied to it.
2. **A simulation proves only what it takes from the deployed configuration.** List every substitution; never substitute a requirement.
3. **"Not blocking" and "no change needed" are hypotheses.** Both were wrong once here; each needed a test.
4. **A step that never ran hides the defects behind it.** Review to the end of the chain, not to the last failure.
5. **Turn each failure into a check that reproduces it** before correcting it. The check for rc.6 reported exactly the refused call.
6. **Clean teardown is what makes failing affordable.** Once destroy worked, an attempt cost USD 0.14 to 0.20.
7. **Coverage of evidence is not success.** rc.5 and rc.6 recorded 57 of 58 indicators and failed.

## 5. What is still not shown

One successful run at the smallest scale: no repetition, no variance, no comparison with the reference. CDC took only its initial
snapshot; continuous capture is not proven. The API, the dashboard and the SMART flows were not run. **NOT SHOWN EQUIVALENT** stands. The
owner's time was not recorded, so no effort figure is given for it.
