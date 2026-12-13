# Quantitative claim regression

Run from the repository root with Python 3.10 or newer.

```sh
python3 evals/run_claim_benchmark.py evals/claim-cases/cases.json --root evals/claim-cases --check
```

The public corpus is synthetic. Keep real excerpts, result paths and generated reports outside this repository. Use a separate private directory and omit --check for exploratory comparisons. Add --clearweave pointing to a trusted installed ClearWeave scripts directory to include literal, previous (literal or risk) and combined (previous or relationship) checks. The runner imports Python code only from the repository and that explicitly supplied installation. No model calls or external retrieval.

Use cases.json as the format. Each quote must occur exactly once in paper. Give the source file, unit, display multiplier and expected pointer and printed value. For repeated printed values give the zero-based occurrence. Transcribe reference answers independently of the tested code. Each mutation replaces the first occurrence of old in the original quote. Include legitimate paraphrases and preserve failures. Optional labels, field_aliases and entities follow the skill guide. Declare them before evaluating either arm. The scorer withholds the expected pointer and value from candidate search. An out-of-date excerpt or missing target field invalidates the evaluation.

Compare only the same corpus, source and paper hashes and settings. value_only uses unique unit-compatible numeric matches. ranked permits the unique top result, even when weak. anchored requires a contextual cue. Separate correct, wrong and abstain. For each change detector report flagged faults and flagged controls with their denominators. A flag only requests inspection. Related edits are clustered by passage. Report first use on unseen passages separately from regressions after tuning. Never infer paper quality or scientific validity from a pass.
