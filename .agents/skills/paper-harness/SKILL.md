---
name: paper-harness
description: "Write or continue a complete research paper from data, code, papers or notes. 整篇论文写作、根据实验写论文、接着写我的论文、综述写作、跨章一致性。Route by manuscript type, claim and section. Also coordinate project setup, substantive review, revision and submission checks; honor local-only editing requests."
---

# Paper Harness

Coordinate the requested work through clear inputs, stage ownership and checkable outputs.
Use only the stages needed for the user's task.

## Read the project context

For every manuscript writing, post-draft validation, substantive review or revision within the requested scope, apply the argument-progression and deletion-counterfactual test: omit purely preventive defensive sentences with no substantive function, but preserve the exact core conclusions, evidence, experimental/proof progression, limitations, negative results, and reproducibility. Route the test to paper-draft, paper-voice/paper-revision, and paper-redteam or Paper Review Atlas as applicable; reviewers must check the function and dependencies, not ban words.

Read applicable AGENTS.md instructions, the task and current manuscript or notes.
If present, read research/PROJECT.json and research/state.json.
For project setup or a full cycle, read the project RESEARCH_HARNESS.md; use references/workflow-contract.md when no project manual exists.
For a question about which skills to install or use, consult SKILL_GUIDE.md when present. Explain the relevant choice without initializing a paper workflow merely to answer that question.

Do not ask the author to restate materials already available. Infer routine paths from the actual project. A template path is not evidence that a manuscript exists there.

For quantitative drafting or verification, reuse recorded measurements and run [local source discovery](../paper-evidence-audit/references/auto-evidence.md) on the authorized project roots. Map each material claim and table row to its run and field. Keep unresolved versions visible. Never rerun an experiment to populate missing receipts during a read-only review.

When the venue is known, give paper-draft the journal, article type, actual research task and intended section. Apply the [target-journal paper workflow](../paper-draft/references/target-journal-papers.md) once and reuse its results across relevant sections. For a full survey, hand pertinent sources and section examples to ReviewCraft; its inclusion criteria govern survey evidence. Keep separate profiles for different candidate venues until a target is chosen.

## Select the entry point

| Task | Entry point and necessary follow-through |
| --- | --- |
| “Set this up for my project” | Install/merge the project rules and selected skills; preserve existing files; show the actual changes. |
| “Is this claim worth a paper?” | paper-positioning; obtain evidence for a novelty claim before asserting it. |
| “根据这些结果写论文 / 继续我的论文” | Identify the paper type and open the current draft, evidence and venue instructions. For empirical, systems or theory papers use paper-draft and its [section guide](../paper-draft/references/writing-with-evidence.md). For a whole paper, map each promised contribution to its experiment, proof, artifact or original source, plan sections around those links, then write all supported sections. Resume at the existing stage. |
| “写综述” | Use ReviewCraft if available (see the section guide for source and fallback). Organize sources around the review question and reconcile differences in tasks and evidence. A related-work section inside an empirical paper stays with paper-draft. |
| “写结果 / 帮我写这一节 / 写口述笔记” | Use paper-draft for this section. Open the underlying records relevant to any quantitative or literature claim. Apply voice guidance before composing. Return manuscript prose. |
| “Only polish this paragraph” | paper-voice; no full review, new ledgers or new experiments. |
| “Rewrite this matched paragraph” | paper-rewrite; preserve attribution and distinguish report types. |
| “Review this manuscript” | paper-redteam; use paper-evidence-audit for evidence needed to assess a concrete issue. Do not rewrite unless requested. |
| “Review and fix the paper” | Review, triage, paper-revision, then recheck affected claims and evidence. |
| “Prepare for submission” | Perform the requested final scope: substantive review, supported repairs, evidence/numerical/citation audit and final text check. |

Read a selected skill before applying it. Do not load all references by default.
An automatic match is a routing aid, not proof that a workflow executed.

## Route citation verification at two gates

For drafting and literature positioning, pass any new or materially changed cited claim through paper-evidence-audit's [admission protocol](../paper-evidence-audit/references/citation-verification.md) before paper-draft writes it. Reuse evidence with unchanged claim scope and version. For full submission review, inventory all citation occurrences and run the same protocol in submission mode; where genuine isolated review is available, assign a fresh skeptical reviewer. Attach the actual reports to the citations check, reconcile coverage and current hashes, and leave readiness incomplete for unresolved material issues. Require complete full-text access for every cited paper plus the verified supporting passage for each occurrence; replace inaccessible or unsupported references under the protocol and recheck the actual revised manuscript, not only a patch. For a ReviewCraft handoff, pass this protocol and scoped evidence if available; do not assume another installed skill ran it. Optional upstream adapters must actually be installed, authorized and invoked; do not auto-download or claim independent review without evidence.

## Coordinate independent roles

For complete manuscripts and substantive revisions, read [parallel writing and review workflows](references/parallel-writing-review.md) before drafting or review. Follow the manuscript-specific writing route, concurrent local checks, evidence-preserving candidate comparison, versioned rechecks and final whole-manuscript review. For narrowly scoped work, apply only the relevant parts.

When tools support delegation and the task benefits from it:

- Give a skeptical reviewer the manuscript, research question, relevant methods and evidence.
- Give an evidence reviewer the original records and exact claims to verify.
- Give the editor accepted findings, source material and the writing rules.
- Keep the reviewer independent of the editor's self-assessment; do not prime reviewers with a desired decision.
- Assign one owner for shared manuscript edits. Others return located findings.
- Make dependencies sequential: do not let an editor invent evidence while waiting for an auditor.

For small tasks or without delegation tools, perform separate sequential passes and describe them honestly. Do not claim multiple independent agents ran if they did not.

## Maintain durable state proportionately

For multi-stage project work, update only relevant records:

- research/claims.tsv: claim text, location, evidence status, support and boundary.
- research/issues.tsv: located issue, basis, consequence, repair and closure.
- research/state.json: current stage, actual checks, remaining blockers and the version of checked inputs.
- research/sources.tsv: citation source, locator and what it supports.

Use these project templates if present; otherwise use a concise equivalent.
Keep records outside manuscript prose. Do not create paperwork for a clean sentence edit.

## Execute the authorized repairs

Complete edits that existing evidence supports.
A missing control can lead to a design task, a narrower claim or an explicitly unresolved issue.
A test plan is not a completed test. Do not run costly or destructive experiments merely because a review suggested them.

Keep the original notes and raw evidence intact. Preserve unrelated user changes.
Do not stop after a plan when supported work remains.

## Unified final publication acceptance

For any complete manuscript intended for journal/conference submission or camera-ready release, use Paper Review Atlas as the single final acceptance owner: https://github.com/PresleyRen/paper-review-atlas/blob/main/skills/paper-review-atlas/references/acceptance-gates.md . Load the installed/current Atlas protocol and perform its 18 applicable checks against the actual manuscript, original experiment data/code/logs, citations, figures, target official requirements and upload artifacts. Transfer existing evidence and specialist reports instead of duplicating experiments or ledgers. Preserve stable issue IDs; repair, actually recheck and invalidate dependent prior approvals after any change. Before calling a package ready, execute Atlas acceptance_gate.py with --publication --venue and repeated --submission-file options for the actual complete target package; preserve the actual receipt. A local specialist check, model self-assessment, planned experiment, hash alone or missing dependency is not a pass. If the Atlas module or required evidence is unavailable, complete useful scoped work, explicitly mark final readiness blocked, and do not auto-install, upload or submit. Separate scientific validity, contribution, venue fit, and author authorization; a record-level pass only means ready for author confirmation within the checked scope. Recheck before authorized submission, resubmission or camera-ready delivery. A proof-stage change affecting scientific content requires affected rechecks. No automatic publication or guarantee of acceptance.

When this project uses paper_gate.py, run it as well; its four legacy checks are component records, not a substitute for Atlas. Use the actual Atlas ledger and output as check artifacts without creating incompatible duplicate issue states.

## Exit and verification

Use the exit criteria in the project harness. For a submission task, verify sources, numerical associations, claim boundaries, citations and the final manuscript separately from prose polish.

When available, run the project's paper_gate.py to check record completeness and snapshot freshness. It cannot establish scientific truth, detect all errors or predict acceptance. Never make a missing gate pass by deleting a finding, fabricating a record or changing a status without its evidence.

Stop when the requested work is complete or the remaining task specifically needs unavailable evidence. Report that exact gap and deliver the supported work.

If setting up this starter project, use its tools/install_project.py with --dry-run first and then the authorized installation. Do not infer that this skill alone contains or installed all companion skills. If the complete project source is unavailable, use assets/project-rules.md as a minimal instruction fragment and state which companion files are still absent.
