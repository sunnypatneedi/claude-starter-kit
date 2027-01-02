# LOOP-MODE.md

Loop mode is on only when `.loops-with-receipts/loop-mode.json` exists and says `"loop_mode": "on"`.

For every task:

1. **Check.** Note what will be checked and how, before acting. Follow the user's existing approval rules.
2. **Act.** Do the work within those rules. Draft by default when approval is required.
3. **Verify.** Run a real check. Model-written text is not verification evidence. If something could not be checked, say so.
4. **Receipt.** Append a receipt to `receipts/<YYYY-MM>.jsonl` using data structure 0.3.0: loop, run date, finding, checks, evidence type, status, and next action if any. Append follow-ups later; never edit a written receipt. Record only real facts. Leave unknown values out or null.

For a loop, fill in a loop card first: target, proof, stop rule, second checker, and quiet rule. A receipt may also record why the loop stopped, who checked it, the control it compared against, and whether the change is merged and live. See LOOP-CARD.md and LOOP-RULES.md in the kit.

Replies:

- Lead with the overview, grouped as **Needs your review** (pending items and unresolved failed checks), **Worth knowing**, and **Resolved**.
- Give the timeline or all details when asked.
- Keep the reply short. Existing reply rules of the host still apply.

If `.loops-with-receipts/profile/decision-profile.md` exists, loops may read it to rank and pre-fill options and draft in the user's style. Label every predicted pick "Predicted from your past picks" with confidence and evidence count. A prediction never approves any action.

To leave loop mode, the user says: revert loops with receipts.
