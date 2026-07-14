# Results: Claude vs. Codex

## Verdict

**Winner: Claude, by a very narrow margin.**

Using the totals recorded in the two scorecards, Claude earned **35.00 of 42
measured points (83.33%)** and Codex earned **34.83 of 42 measured points
(82.93%)**. That is a difference of **0.17 measured points**, or **0.40
percentage points** after normalization. Claude therefore wins this evaluation,
but the margin is too small to support a strong claim of general superiority.

The comparison is limited to the same evidence that was available to the
evaluator. Both projects have the same evaluation coverage, **42% of the
100-point rubric**, so neither result represents a complete 100-point
assessment. The missing evidence is material: hidden acceptance tests (20
points), requirement-change performance (30 points), and mutation testing (8
points) were not measured for either project.

Sources: [Claude scorecard](claude/SCORES.json) and
[Codex scorecard](codex/SCORES.json).

## Score summary

| Rubric area | Claude | Codex | Result |
| --- | ---: | ---: | --- |
| Build and runtime reliability | 5.00 / 5 | 5.00 / 5 | Tie |
| Architecture and dependencies | 14.00 / 20 | **15.00 / 20** | Codex +1.00 |
| Test quality (measured parts only) | **7.00 / 7** | 6.83 / 7 | Claude +0.17 |
| Code quality | **9.00 / 10** | 8.00 / 10 | Claude +1.00 |
| Requirement-change performance | Not measured | Not measured | No comparison possible |
| **Measured total** | **35.00 / 42** | 34.83 / 42 | **Claude +0.17** |
| **Normalized measured score** | **83.33%** | 82.93% | **Claude +0.40 pp** |
| Evaluation coverage | 42% | 42% | Tie; incomplete evidence |

## What the metrics show

Both implementations demonstrated the same measured operational baseline:
each received the full **5/5** for build and runtime reliability. The
scorecards also report passing test suites for both projects: 269 tests for
Claude and 70 for Codex. Test-count differences are not treated as a quality
score here because suite size and test granularity differ.

Codex has the better architecture score (**15/20** vs. **14/20**). Its
scorecard credits a cleaner dependency direction (**5/6** vs. **4/6**) and
more replaceable external mechanisms (**4/5** vs. **3/5**). Claude offsets one
of those points through stronger recorded business-rule centralization
(**4/4** vs. **3/4**). Both received **1/3** for substitutability/contracts,
so neither scorecard provides strong evidence that the persistence abstraction
has been proven across multiple implementations.

Claude leads in the measured testing and code-quality areas. Its reported
branch coverage is **100%** (104 branches, no partially covered branches),
compared with Codex's **91.33%** (179 of 196 branches), producing the
**7.00/7** versus **6.83/7** testing result. Claude also scored **9/10** for
code quality versus Codex's **8/10**. These two advantages outweigh Codex's
one-point architecture lead by **0.17 points** on the measured rubric.

## Limits and interpretation

This is a result for this implementation task and this evidence set, not a
universal ranking of the models. No hidden acceptance tests or predefined
requirement-change exercises were supplied, and the latter is the rubric's
largest section. Mutation testing was also absent. Those omissions mean the
evaluation cannot establish comparative correctness against undisclosed cases
or comparative maintainability under change.

Accordingly, the objective conclusion is: **Claude is the measured winner in
this scorecard, narrowly; the available evidence is insufficient to claim a
decisive overall winner beyond this evaluation.**
