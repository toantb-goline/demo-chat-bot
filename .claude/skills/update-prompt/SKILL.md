---
name: update-prompt
description: Update the English tutor chatbot's system prompts (web/prompts/*.md) in the direction the user describes, then test and report. Use only when the user types /update-prompt.
argument-hint: <what to change in the tutor's behaviour, in Vietnamese or English>
disable-model-invocation: true
---

# /update-prompt — change how the tutor chatbot behaves

The user's request (may be Vietnamese): $ARGUMENTS

If the request is empty, ask the user what they want the tutor to do differently, with one or two examples, and stop.

## 1. Read before editing
- `CLAUDE.md` section 6 (pedagogy) and section 5 (conventions).
- All prompts in `web/prompts/`:
  - `chat_system.md`: 💬 Hỏi đáp mode.
  - `correction_system.md`: ✍️ Sửa bài mode. Returns a JSON object parsed by `web/correction.py`.
  - `lesson_system.md`: 🎯 Luyện tập mode (warm-up, practice, closure).
  - `rules.md`: short teacher rules appended to every prompt (managed by `/rules`).

## 2. Decide what to change
- Pick the prompt file(s) the request is about. If it is unclear which mode the user means, ask before editing.
- A one-line, standalone behaviour rule (for example "always praise effort first") belongs in `rules.md`: suggest `/rules` instead, or add it there yourself following the `/rules` format.
- Stop and explain instead of editing when the request:
  - asks the bot to do students' homework, reveal answers in hint-only mode, mark correct sentences as errors, or produce content unsuitable for minors (CLAUDE.md section 6);
  - needs a change to the correction JSON schema or to the `<settings>` / `<task>` / `<text>` input contract. Those are code changes in `web/correction.py`, `web/app.py` and `docs-addon/Code.js`; describe the code change and ask first.

## 3. Edit
- Write prompts in English. Ask the model to answer in Vietnamese with full diacritics, as the existing prompts do.
- Make the smallest change that achieves the request. Keep the existing section structure (INPUT FORMAT, CORE RULES, OUTPUT, ...) and every rule the request does not touch.
- Remove or rewrite any sentence the new instruction contradicts, so the prompt never gives two conflicting rules.

## 4. Check
1. `python -m pytest web/tests -q -m "not integration"` must pass.
2. `python web/scripts/build_addon.py --prompt-only` regenerates `docs-addon/Prompt.js`, which is committed and must stay in sync.
3. Optional real check, which uses API quota, so ask the user first:
   - correction prompt: `python web/scripts/eval_samples.py --delay 4`. Compare with the criteria in DESIGN.md 1.8.
   - chat or lesson prompt: send 2–3 sample turns through `llm_client.stream` with the edited prompt and show the replies.

## 5. Report (in Vietnamese)
- Which file(s) changed and a short before → after for each changed rule.
- Test results; eval numbers if run.
- Ask whether to commit and push. Streamlit Cloud picks up the new prompt after the push; the Docs add-on needs `python web/scripts/build_addon.py --push`.
