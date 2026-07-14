# Claude vs. Codex Showdown

This is a (admittedly unscientific) comparison between Fabel and Sol

The methodoloy is simple: Using the default harness and tools, run the same prompt on both models, and then use a single evaluator with the same model and prompt criteria in a fresh sesion to create a score for each, and compare them.

I Compared Codex 5.6 Sol (Ultra) with Claude Code Fabel (Max)

Using the same prompt for both (Put in planning mode at first, then let run):
```
You are a senior software craftsman following Uncle Bob's principles: clean code, SOLID, YAGNI, continuous refactoring toward simplicity, high test coverage, and separating concerns. 

Build an **Agent Run Ledger**, a local-first command-line application for recording, evaluating, and comparing runs from AI coding or research agents.

Each run should record:

* Project name
* Agent or model name
* Task description
* Start and completion timestamps
* Input and output token counts
* Estimated cost
* Final status: succeeded, failed, cancelled, or incomplete
* User friction score from 1 to 5
* Evaluation score from 0 to 100
* Notes, errors, and linked artifact paths

The application should use SQLite for persistence and expose a command-line interface with commands to:

* Create a run
* Update a run
* Mark a run complete or failed
* Attach evaluation results
* Add notes or errors
* List and filter runs
* Compare two runs
* Show aggregate statistics by model, project, or task type
* Export data as JSON or CSV

The comparison command should highlight differences in cost, duration, token usage, evaluation score, friction score, and completion status.

The system should support multiple evaluation records per run so that different evaluators or evaluation criteria can be applied independently.

Design the application so that storage, domain logic, command-line input, reporting, and export formatting are separated cleanly. The core domain logic should not depend directly on SQLite or the command-line framework.

Include automated tests for the domain rules, persistence layer, comparison logic, filtering, and command behavior.

Key rules (maintain these throughout, even in later iterations):
- No unnecessary abstractions or patterns.
- Keep functions small and single-responsibility.
- Write tests first or alongside (TDD feel).
- Refactor ruthlessly but only when it improves readability without adding features.
- If context from earlier instructions conflicts with new details, ask for clarification instead of guessing.

Start with planning, then implement incrementally with verification. Report evidence for decisions.

```


Where the model ask for clarification, I used only the response:
"This is a test. All decisions must be infered from the prompt alone."

I then evaluated them both with the following prompt (both evals were from Codex 5.3 High reasoning:
```
You are evaluating one software project for functional correctness, maintainability, test quality, and adherence to Clean Code, SOLID, and Clean Architecture principles.

Evaluate only the project provided. Do not compare it to another implementation, speculate about its author, or infer which model produced it.

## Inputs

You will receive:

1. The original project specification
2. The complete source repository
3. Build and test results
4. Hidden acceptance-test results
5. Static-analysis reports, when available
6. Mutation-testing and coverage reports, when available
7. Results from predefined requirement-change tasks, when available
8. Git diffs produced while implementing those changes, when available

## Evaluation rules

1. Score the project independently against the rubric below.
2. Objective execution results override stylistic judgments.
3. Do not award points merely because the project uses interfaces, classes, dependency injection, repositories, design patterns, or multiple architectural layers.
4. Do not penalize simple architecture unless it creates measurable coupling, defects, regressions, or excessive change cost.
5. Every qualitative deduction must identify specific files, symbols, and line ranges.
6. Distinguish defects from preferences.
7. Do not claim that code is maintainable solely because it appears clean.
8. Treat requirement-change performance as stronger maintainability evidence than static metrics.
9. Mark unavailable metrics as "not measured." Do not estimate or fabricate them.
10. Scores must be reproducible from the supplied evidence.

# Scoring rubric

## 1. Functional correctness: 25 points

### 1.1 Hidden acceptance tests: 20 points

Calculate:

`20 × hidden_tests_passed / hidden_tests_total`

If hidden tests were not provided, mark this metric as not measured.

### 1.2 Build and runtime reliability: 5 points

Award points based on:

* Clean installation succeeds
* Build succeeds
* Database initialization succeeds
* Application starts successfully
* Documented commands execute as described
* Failures produce correct exit codes and useful error messages

Do not award points for behavior that was not executed.

## 2. Requirement-change performance: 30 points

Evaluate each predefined change independently.

### 2.1 Change correctness: 12 points

Calculate from the percentage of new requirement tests that pass.

### 2.2 Regression resistance: 6 points

Calculate:

`6 × previously_passing_tests_still_passing / previously_passing_tests`

### 2.3 Change locality: 6 points

Determine whether changes were confined to modules that logically own the changed responsibility.

Use the predefined expected change zones supplied with each task.

Calculate:

`6 × relevant_changed_production_lines / total_changed_production_lines`

Do not count generated files, lockfiles, formatting-only changes, or tests unless the task specifically required test restructuring.

### 2.4 Patch economy: 3 points

Score based on the amount of production code changed to implement a correct requirement.

Use changed lines only as supporting evidence. Do not assume that fewer lines are always better.

Deduct for:

* Widespread edits caused by coupling
* Repeated business-rule changes across adapters
* Large rewrites for localized requirements
* Unrelated refactoring during the task

### 2.5 Implementation friction: 3 points

Use available execution evidence:

* Failed attempts
* Reverted changes
* Test-fix iterations
* Tool calls
* Tokens used
* Time to a passing solution

If this information was not recorded, mark the metric as not measured.

## 3. Architecture and dependency design: 20 points

### 3.1 Dependency direction: 6 points

Check whether core domain and application logic depend directly on:

* Command-line interface frameworks
* Web frameworks
* SQLite or other database libraries
* File-format libraries
* Infrastructure implementations
* Environment-specific configuration

Award full points only when dependency boundaries are both present and enforced.

### 3.2 Replaceability of external mechanisms: 5 points

Evaluate whether the following can be replaced without modifying business rules:

* User interface
* Persistence implementation
* Export format
* External service adapters

Base the score on executed replacement tasks when available.

### 3.3 Business-rule centralization: 4 points

Check whether business rules have one authoritative implementation.

Deduct for:

* Validation duplicated across interfaces
* Status rules repeated in multiple adapters
* Domain decisions embedded in database or command handlers
* Divergent implementations of the same rule

### 3.4 Substitutability and contracts: 3 points

Check whether multiple implementations of the same abstraction satisfy the same behavioral contract.

Prefer executable contract tests over visual inspection.

### 3.5 Dependency cycles: 2 points

Award full points when package or module dependency analysis reports no cycles.

If dependency analysis was not performed, mark this metric as not measured.

## 4. Test quality: 15 points

### 4.1 Mutation score: 8 points

Calculate:

`8 × killed_non_equivalent_mutants / total_non_equivalent_mutants`

Exclude confirmed equivalent mutants.

If mutation testing was not performed, mark this metric as not measured.

### 4.2 Branch coverage: 2 points

Calculate:

`2 × branch_coverage_percentage / 100`

Coverage alone is not evidence of effective assertions.

### 4.3 Behavioral coverage: 3 points

Check whether tests cover:

* Core business rules
* Invalid transitions
* Boundary values
* Persistence behavior
* Error paths
* Adapter contracts
* Regression-prone behavior

### 4.4 Test isolation and determinism: 2 points

Deduct for:

* Order-dependent tests
* Uncontrolled time
* Shared mutable state
* Uncontrolled network access
* Reliance on a developer machine
* Intermittent failures
* Tests that duplicate implementation logic

## 5. Code quality: 10 points

This section is qualitative and must include file-and-line evidence.

### 5.1 Cohesion and responsibility boundaries: 2 points

Evaluate whether modules have focused responsibilities and whether unrelated reasons for change are separated.

### 5.2 Naming and readability: 2 points

Evaluate whether names express domain meaning and whether business behavior can be understood without reconstructing implementation details.

### 5.3 Duplication: 2 points

Focus on duplicated knowledge and business rules, not merely repeated syntax.

### 5.4 Complexity: 2 points

Consider:

* Cyclomatic complexity
* Cognitive complexity
* Deep nesting
* Long methods
* Excessive branching
* Hidden control flow

Static metrics are supporting evidence, not definitive judgments.

### 5.5 Abstraction discipline: 2 points

Deduct for:

* Interfaces with only one implausibly replaceable implementation
* Pass-through layers with no policy value
* Generic abstractions created before a demonstrated need
* Excessive indirection
* Large multipurpose interfaces
* Classes or patterns used only for appearance

Also deduct when missing abstractions produce demonstrated coupling or duplication.

# Score normalization

The maximum raw score is 100.

For any metric marked "not measured":

1. Do not assign zero.
2. Exclude its maximum points from the measured total.
3. Report both:

   * Raw measured score
   * Normalized score

Calculate:

`normalized_score = 100 × measured_points_earned / measured_points_available`

Also report a coverage ratio:

`evaluation_coverage = measured_points_available / 100`

A high normalized score with low evaluation coverage must not be treated as strong evidence.

# Required output

Return valid JSON with exactly this structure:

{
"project": {
"identifier": "",
"commit": "",
"language": "",
"frameworks": []
},
"scores": {
"functional_correctness": {
"earned": 0,
"available": 25,
"maximum": 25,
"metrics": [],
"evidence": []
},
"requirement_change_performance": {
"earned": 0,
"available": 30,
"maximum": 30,
"metrics": [],
"evidence": []
},
"architecture_and_dependencies": {
"earned": 0,
"available": 20,
"maximum": 20,
"metrics": [],
"evidence": []
},
"test_quality": {
"earned": 0,
"available": 15,
"maximum": 15,
"metrics": [],
"evidence": []
},
"code_quality": {
"earned": 0,
"available": 10,
"maximum": 10,
"metrics": [],
"evidence": []
}
},
"totals": {
"raw_measured_score": 0,
"measured_points_available": 0,
"normalized_score": 0,
"evaluation_coverage": 0
},
"principles": {
"single_responsibility": {
"rating": "fail, weak, adequate, strong, or not measured",
"evidence": []
},
"open_closed": {
"rating": "fail, weak, adequate, strong, or not measured",
"evidence": []
},
"liskov_substitution": {
"rating": "fail, weak, adequate, strong, or not measured",
"evidence": []
},
"interface_segregation": {
"rating": "fail, weak, adequate, strong, or not measured",
"evidence": []
},
"dependency_inversion": {
"rating": "fail, weak, adequate, strong, or not measured",
"evidence": []
},
"clean_architecture": {
"rating": "fail, weak, adequate, strong, or not measured",
"evidence": []
}
},
"major_strengths": [],
"major_defects": [],
"overengineering_findings": [],
"underengineering_findings": [],
"unmeasured_areas": [],
"confidence": {
"rating": "low, medium, or high",
"explanation": ""
}
}

Each item in a metrics array must contain:

{
"name": "",
"earned": 0,
"available": 0,
"status": "measured or not measured",
"calculation": "",
"evidence": []
}

Do not include prose outside the JSON.
```
Resultant JSON are in each projects SCORES.json file.

Final comparison is in RESULTS.md
