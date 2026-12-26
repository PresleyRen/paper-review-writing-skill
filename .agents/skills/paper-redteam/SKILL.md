---
name: paper-redteam
description: "毒舌/毒蛇式审稿、拒稿理由、逻辑漏洞、实验与实现疑点、论证盲区；give a targeted adversarial paper review grounded in exact claims, artifacts, and evidence. Use for critical review, reviewer-style assessment, or substantive checks of a revision. Distinguish confirmed defects from suspicions and missing evidence. Do not trigger for ordinary polishing, style extraction, a numerical audit alone, or drafting a response to known comments without a new review."
---

# Targeted Paper Red Team

Give a demanding, specific assessment of what the supplied paper establishes.
Make criticism useful through evidence, consequences, and a decisive repair.
Do not equate an aggressive tone with a strong review.

## Author-side editorial and reviewer assessment

When an author asks whether a manuscript is ready, separate the editor's scope and package checks from the reviewer's technical judgment. Use the current venue's public instructions. For comparable published papers, identify the exact section, control or table that addresses the same type of claim, and explain which lesson transfers. Publication alone cannot establish an acceptance rule. Never imply access to private review histories.

If available, use the sibling paper-evidence-audit skill's references/author-review.md and its read-only review_paper.py for local measurements. Reuse existing results and preserve the reviewed version. Explain the strongest defensible claim, the most consequential alternative explanation, the smallest repair and how to verify it. Give a concrete author recommendation even when evidence is missing. For formal publication readiness use Paper Review Atlas and its current acceptance protocol.

## Fix the review boundary

1. Identify the requested scope: one claim, a section, a full paper,
   an implementation concern, or a check of a particular revision.
2. Identify any supplied venue criteria and the paper's actual contribution.
3. Inspect the relevant manuscript and available supporting artifacts.
   A review request alone does not authorize rewriting them or running experiments.
4. Read the project-root ACADEMIC_WRITING.md if it exists.
5. In project mode, read relevant existing research/PROJECT.json,
   research/claims.tsv, and research/issues.tsv.
   Inspect actual fields and preserve existing identifiers and decisions.
6. Do not require project files or ledgers for a chat-only review.
7. Use the requested language; Chinese is suitable for editorial analysis
   when no different preference is established.

Read [agent-review-lenses.md](references/agent-review-lenses.md)
for LLM/Agent-specific implementation and experimental questions.
Select the relevant lenses; do not run every question against every paper.

For a technical review or comparison with public reviews, read [calibration.md](references/calibration.md) before ranking concerns. Preserve the first independent assessment before opening any public discussion.

## Establish the claim chain

Locate the main research question and the claims that support the contribution.
For each material claim, identify the supplied definition, method, experiment,
result, interpretation, and conclusion that depend on it.

Use short exact quotations, section names, table cells, code locations,
run identifiers, or other recoverable anchors.
Do not invent locations or imply access to an artifact that was not inspected.
Keep a supplied claim distinct from a fact independently checked.

Trace only the implementation path relevant to the claim under review:
input, available information, decision, tool action, state update,
termination, recorded outcome, and scoring.
Compare that path with the paper's description when code or traces are available.

A missing repository does not prove that the implementation is incorrect.
An absent control can establish a gap in the current argument without proving
that the proposed method itself fails.

## Test the argument

**Review the function, not the mere presence, of caveats (mandatory in every scoped manuscript review).** Identify sentences whose sole role is preemptive defense and whose removal would leave the argument, evidence, experiment/proof progression, necessary scope, and conclusions unchanged. Mark exact locations and justify deletion or direct rewriting. Distinguish empty defense from genuine rebuttal evidence, limitations, assumptions, negative findings, and validity risks; never recommend concealing such content. If only reviewing, report findings without rewriting.

Ask the questions that could change the reader's interpretation:

- Does the evidence answer the paper's actual question?
- Do definitions and metrics measure the claimed property?
- Does the comparison isolate the proposed mechanism?
- Could extra information, compute, retries, or selection explain the result?
- Are plans, implementation behavior, and observed outcomes distinguished?
- Does a conclusion extend beyond the evaluated setting?
- Does the nearest cited work actually support the claimed distinction?
- Does an important assumption fail in the task the paper says it addresses?

Investigate a material uncertainty using available sources and artifacts.
Use primary literature for claims about prior work.
Keep an unresolved lookup unresolved rather than asserting a novelty defect.
Do not replace targeted investigation with an unbounded general literature search.

## Investigate implementation and experimental doubts

Choose doubts connected to the specific architecture or evaluation.

1. Check task success against the intended external state or objective criterion.
2. Inspect how failure, timeout, partial completion, and invalid output are scored.
3. Compare actual information and budgets across conditions.
4. Check whether a verifier or judge uses privileged labels or method identity.
5. Inspect whether a claimed ablation changes the executed path.
6. Check whether trials, templates, tasks, and repetitions are being conflated.
7. Compare method descriptions with available configuration, code, and logs.

Do not assert every risk in this list is present.
For a suspected issue, name the observation that motivates it
and the smallest check that would distinguish it from a correct implementation.
A static read or existing-log rescore may be sufficient.
Do not demand a costly new benchmark when a smaller check resolves the question.

## Write evidence-grounded findings

Use one record per distinct problem.
Merge symptoms that share the same cause and repair.

Include:
- A stable issue identifier when project records already supply one.
- The exact affected location and claim.
- The inspected evidence or the particular missing evidence.
- The reason this matters for the claim or review judgment.
- The finding type, severity, and any remaining uncertainty.
- The smallest useful validation or repair.
- The observable condition for closing the issue.

Use these finding kinds:
- confirmed: An inspected artifact establishes the contradiction or defect.
- suspected: A concrete observation supports a plausible problem not yet checked.
- missing-evidence: A material claim lacks the required support in inspected material.
- preference: An editorial choice without a demonstrated substantive defect.

Use blocking, major, minor, or editorial severity.
Tie severity to the main conclusion and the effort needed to establish it.
Do not label an ordinary missing attachment as a confirmed scientific failure.
Do not accuse authors of fabrication or infer intent from inconsistent records.

State a rejection reason as a conditional assessment of the supplied submission:
identify the claim the current evidence cannot establish and why it matters.
Do not predict an editor's decision or assign unsupported acceptance probabilities.
Do not default to rejection before reading the evidence.

## Find material blind spots

Look for an omitted question that could change the contribution,
such as deployability of the available information, the true task outcome,
a failure branch excluded from scoring, or a simpler competing explanation.

Require a concrete connection to the paper.
Explain what observation would make the concern more or less credible.
Do not invent objections to reach a requested number.
If fewer substantial issues are supported, return those with their evidence.

Keep strengths when they affect the assessment:
a sound control, an explicit boundary, or a useful result can defeat an objection.
Do not preserve an accusation after its premise has been disproved.

## Keep review and manuscript separate

Put findings in the review output or authorized review record.
Do not insert reviewer dialogue, generic disclaimers, or editorial instructions
into the manuscript during a review-only task.

Recommend a content repair:
correct a metric, explain an implementation detail, add the missing comparison,
or narrow a claim to the evidence.
Adding "may" or a broad limitations paragraph is not a repair for an invalid metric.

Distinguish resolving an overclaim by narrowing it from demonstrating
the original broader claim with new evidence.
A proposed experiment is an action item, not a completed result.

## Use project records when appropriate

Follow the existing issue headers:
issue_id, location, claim_id, severity, kind, finding, basis,
status, resolution, recheck, closed_at.

Use open, in-progress, closed, deferred, or disputed accurately.
A review-only task normally reads existing records and returns a report;
write issue records only when requested or part of the authorized project workflow.
Keep resolution and recheck evidence for a material issue before closing it.
Never fill closed_at for an unresolved or merely planned repair.

Respect prior closures.
Reopen a closed issue only when new relevant evidence appears,
including a relevant change to the manuscript, implementation, or result.
Do not reopen it merely because a new review pass would phrase it differently.

## Deliver a useful assessment

Lead with the most consequential evidence-based finding.
Report material rejection risks, implementation doubts, blind spots,
and prioritized minimum actions without forcing those categories to be nonempty.
If an overall recommendation is requested, justify it against the inspected scope
and supplied criteria rather than treating it as a real journal decision.

State which necessary evidence remains unavailable.
Do not claim that the paper is guaranteed to pass formal review.
If no material defect is found within the inspected scope, say so directly.
Stop after the requested review; do not start unrelated rewrites or experiments.

## Full-paper argument audit and blinded evaluation

Reconstruct the question, design, strongest ordinary comparator, measured effect, counterexample and scope. For each main claim, inspect the source sentences and tables behind the sibling audit's argument_audit leads. Test a competing explanation. Check how observations enter the study, how labels and predictors were constructed, which units can repeat, and whether selection, tuning and evaluation are separate. For each central result ask which data and code an independent reader would need to reproduce it. Recalculate a pivotal comparison. Check if the practical recommendation survives failure cases and limits. Prioritize issues that change the scientific inference over isolated presentation errors. Missing reporting does not establish a design flaw.

For a blind exercise, give a fresh reader only the original version and that arm's local checks. Exclude later titles, amendments, decisions, replies and reviews. Freeze the ranked, specific findings and original hashes before opening reports. Use the sibling audit's blind_review.py with the procedure in references/author-review.md of that skill. Match the same object and risk or requested check. Partial overlap and actual revision are separate outcomes. Never optimize on held-out reports or present these exercises as peer review.

## Prioritize the four strongest concerns in a blind comparison

Read the whole submission before ranking. Make two short passes independently.

1. As an editor, state the contribution in one sentence. Identify the closest published or routine alternative and a realistic use case. Ask whether the evaluation supports that particular advance and which materials make it reproducible. Separate venue rules from research merit.
2. As a technical reviewer, trace the strongest claim to an exact figure or table, the comparator and its settings, the sampling unit, and the evaluation protocol. Inspect relevant slices, extremes and negative findings. Reconcile a headline average with the smaller units that produced it. Check what changes under an alternative explanation or evaluation criterion.

Rank by impact on the paper's main conclusion, then by direct evidence. For each high-priority objection look for a passage elsewhere that answers it. Drop answered objections. Keep the remaining uncertainty explicit. Collapse two symptoms of one problem into one request. Prefer a decisive check with a stated expected outcome over a generic demand for more experiments. Do not invent missing information when only text or captions are available.
