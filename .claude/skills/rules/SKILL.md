---
name: rules
description: Add, list or remove teacher rules for the English tutor chatbot in web/prompts/rules.md (appended to every tutor prompt). Use only when the user types /rules.
argument-hint: <rule to add> | list | remove <number or text>
disable-model-invocation: true
---

# /rules — manage the tutor chatbot's teacher rules

The user's input (may be Vietnamese): $ARGUMENTS

`web/prompts/rules.md` holds short rules that `web/llm_client.py` (`load_system_prompt`) appends to every tutor prompt: chat, correction and lesson, and the Docs add-on via `build_addon.py`. Only bullet lines (`- ...`) count. Headings and `<!-- -->` comments are ignored.

## Commands
- Empty input or `list`: show the current rules as a numbered list, in Vietnamese, with a one-line explanation of each. Do not edit anything.
- `remove <number or text>`: remove that bullet, then run the checks below.
- Anything else: a new rule to add, handled as follows.

## Adding a rule
1. Read `CLAUDE.md` section 6, `web/prompts/rules.md` and the three prompts `chat_system.md`, `correction_system.md`, `lesson_system.md`.
2. Rewrite the request as ONE short, concrete, testable rule in English: imperative, one sentence. Keep Vietnamese words in quotes when the exact wording matters, for example the phrase the bot must use. If the request contains several rules, add one bullet per rule.
3. Do not add the rule, and explain in Vietnamese why, when it:
   - duplicates an existing rule or prompt instruction (point to it);
   - contradicts a prompt or another rule. Offer to change the prompt with `/update-prompt` instead;
   - breaks CLAUDE.md section 6: doing homework for students, revealing answers in hint-only mode, marking correct sentences as errors, content unsuitable for minors;
   - would change the correction JSON format. Rules cannot override the OUTPUT format.
4. If the rule applies to only one mode, start it with the mode, for example "In lesson mode, ..." or "When correcting writing, ...".
5. Append it as a `- ` bullet at the end of `web/prompts/rules.md`. Never edit the comment block.

## Checks
1. `python -m pytest web/tests -q -m "not integration"` must pass.
2. `python web/scripts/build_addon.py --prompt-only` keeps `docs-addon/Prompt.js` in sync.
3. Optional, uses API quota, so ask first: one or two sample turns through `llm_client.stream` or `request_correction` to show the rule working.

## Report (in Vietnamese)
- The rule as added (English) and what it means in Vietnamese.
- Test result.
- Ask whether to commit and push. The web app uses the rule after the push; the Docs add-on after `python web/scripts/build_addon.py --push`.
