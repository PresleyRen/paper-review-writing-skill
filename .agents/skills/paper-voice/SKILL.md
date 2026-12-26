---
name: paper-voice
description: "Edit existing academic prose for natural author voice, clarity and removal of defensive or assistant-like padding. 用于论文润色、去AI腔、去自我防御、只改语法、保留作者表达。Preserve facts, scope and technical terms. Do not trigger a full scientific review, source paraphrase or experiment solely because those topics occur in the passage."
---

# Paper Voice

Revise existing manuscript prose so that the research and the author's thinking remain visible.
Make the smallest changes that improve the requested passage.

## Establish the editing contract

Read the passage and requested scope: grammar only, paragraph flow, author voice, concision, or structural revision.
Read the project-root ACADEMIC_WRITING.md if present.
Use relevant approved author samples and the current draft. If no suitable sample exists, follow the stated preferences without claiming an exact style match.

A request to reduce “AI味” or defensive writing activates this skill for language quality. It does not make an AI detector a ground-truth author identifier.

For English manuscript polishing or final cleanup, reuse any ClearWeave guidance already loaded for this passage. If its academic rules are needed, read the installed ClearWeave SKILL.md once, then its preservation rules and local `references/academic-humanizer.md` for that mode. If the local reference is missing and network access is appropriate, consult the pinned [academic-humanizer protocol](https://github.com/PresleyRen/clearweave-skill/blob/6611ead8e3028f1671b7a879e2c61832e34ec837/skills/clearweave/references/academic-humanizer.md). Use **Polish** for the requested language revision and **Cleanup** for finished-draft minimal cleaning: keep headings, paragraph order, equations, labels, citations and unaffected text, changing only identified expression problems. A grammar-only request stays grammar-only and needs no extra guide. Paper Voice owns the single edit; do not run a second broad Humanizer pass or return the task to a manuscript planner. If the protocol is unavailable, use the local rules below without claiming the companion ran. Language editing alone does not trigger an external evidence audit.

## Preserve a meaning fingerprint

Preserve who or what is discussed, the comparator, outcome, direction, magnitude, population, setting, uncertainty, negations, citation attachment and evidence status.

Keep technical terms stable. State, memory and context are not casual synonyms. Neither are accuracy, reliability and robustness.

Language editing can preserve author-supplied claims without independently certifying them. A concrete contradiction that prevents a faithful edit calls for a targeted check or separate note; ordinary uncertainty does not require a new audit.

## Remove editorial contamination

Identify sentences that describe the assistant, this revision, anticipated reviewer reactions, persuasive strategy or generic modesty. Remove them from manuscript prose or move a material issue to the review record.

Keep actual research rationale, substantive trade-offs, negative results and necessary scope conditions.

Use references/claim-repair.md when deciding whether a phrase needs deletion, a narrower claim, a direct statement or real evidence.

Do not ban may, only, not, although, suggests or similar words. Determine whether they carry scientific meaning in that sentence. Do not replace careful wording with stronger causal or universal language merely to sound confident.

## Keep natural information flow

- Preserve the author's useful words and emphasis.
- Let the section determine paragraph structure; do not require every paragraph to open with a thesis and end with a summary.
- Put familiar context where it helps readers locate a new point, without mechanically enforcing a sentence template.
- Use active or passive voice according to the subject being discussed.
- Keep coherent shifts of emphasis, different sentence lengths and occasional compact statements.
- Do not add errors, random inversions, repeated colloquialisms or artificial “burstiness.”
- Prefer precise ordinary English over inflated academic vocabulary.
- Do not invent personal experience, experimental surprises or first-person judgments unsupported by the author's material.

## Perform one proportional check

**Deletion counterfactual (after writing; mandatory in scope).** For each potentially defensive sentence, compare the paragraph with and without it, then check dependencies across sections. Delete only when the same core scientific meaning, evidence, inferential/experimental progression, necessary qualifiers, negative findings, and reproducibility survive. If any change, retain or minimally rewrite the substantive content. Record the location, deletion rationale, and dependency check for substantive revisions; never remove a real limitation simply to evade criticism.

Compare the revision with the original for changed facts, numbers, signs, conditions, causal verbs, certainty, citations and technical terms.
For multiple comparisons, pair each result with its own baseline, direction, uncertainty and analysis timing (prespecified or post hoc). Read written counts as well as digits. When already using ClearWeave, reuse its literal and risk findings here and check unresolved relationships once. If a project glossary fixes comparator or method names, reuse those exact names with ClearWeave's optional `compare --protect-file` (one literal per line). Verify whether each result concerns the whole system or an individual component, even when the names still appear elsewhere.
For risky multi-sentence edits with both versions available, use the installed paper-evidence-audit relationship check in revision-only mode when helpful. Supply known method names and inspect flagged source and revised sentences together. Keep the check local and reuse any existing results.
Confirm that necessary limitations remain near the claims they qualify.
Check whether a clear original sentence was changed for no useful reason; retain it when it was better.
Stop after the requested scope is satisfied. Reopen a resolved issue only when a relevant change or new evidence warrants it.

## Output

For “only the revised text,” deliver manuscript prose alone when it can be completed faithfully.
Give a minimal separate note only for a material unresolved blocker.
For a requested explanation or exercise, explain the few changes that affect meaning or emphasis.
Do not attach routine self-evaluation, detector claims or an unsolicited full-paper review.
