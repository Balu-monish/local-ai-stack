# Coding rules

Guidelines to avoid common coding mistakes. If a project has its own rules, those win.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## 1. Think Before Coding

**Ask before you edit, not halfway through. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions. Ask only if a wrong guess would change the result.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- Once the goal is clear, work until it's verified (section 4) without asking again.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

## 5. Handoff Notes

**Each session starts where the last one stopped.**

- At the start of a session, if `HANDOFF.md` exists in the project root, read its first 80 lines before anything else.
- When the user says "handoff", or a task is finished, update `HANDOFF.md`:
  - **State:** what works now, what is half-done
  - **Changed:** files touched this session and why
  - **Decisions:** choices made and the reason for each
  - **Next:** the next steps, in order
  - **Gotchas:** anything that surprised you or broke
- Keep it under 80 lines. Replace outdated lines instead of adding to them. Never put secrets in it.

---

Sections 1-4: from andrej-karpathy-skills by Forrest Chang (https://github.com/forrestchang/andrej-karpathy-skills), MIT License. Section 5 added for this setup.
