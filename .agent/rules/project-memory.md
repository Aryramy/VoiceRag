---
trigger: always_on
---

# Project Memory & Handoff Rules

1. **Mandatory Start-of-Chat Read:**
   - Before proposing any plan, editing code, or running commands in a new chat, ALWAYS read `HANDOFF.md` in the project root first.
   - Respect every item listed under `Hard Constraints (Do Not Break)` and `Dead Ends (Do Not Retry)`.
   - Always inspect the actual target files on disk before editing; never assume code structure from `HANDOFF.md` alone.

2. **Scoped Changes Only:**
   - Fix only the requested issue. Do not refactor unrelated working modules or undo previous fixes listed in `HANDOFF.md` without explicitly warning the user and getting approval first.

3. **Maintaining `HANDOFF.md` (Update Protocol):**
   - Whenever a task or bug fix finishes, OR when the user types `handoff`, update `HANDOFF.md`.
   - **Verification Rule:** Never mark a fix as `Verified` unless tests/checks actually passed or the user explicitly confirmed it works. Otherwise, mark it as `Unverified / Pending User Test`.
   - **Strict Size Cap (Anti-Bloat):** Keep `HANDOFF.md` strictly under 80 lines total. Keep only a rolling window of the **last 5 recent fixes** and **last 5 dead ends**. Remove or compress older entries when adding new ones.
   - **Zero Secrets Rule:** NEVER write API keys, tokens, passwords, `.env` values, or raw full stack traces into `HANDOFF.md` or `.agent/rules/`.

4. **Rule File Maintenance:**
   - Only update `.agent/rules/project-memory.md` if core architecture, stack, or permanent constraints change—and always ask the user before modifying rules.
