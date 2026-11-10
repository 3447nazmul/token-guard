---
name: token-guard
description: |
  Estimate token cost before sending, trim filler from context, and stop
  runaway spend with a circuit-breaker. Use when a task will send a long
  prompt, a big file, or many agent turns, and the user wants to know what
  it costs before it runs.
license: MIT
metadata:
  version: "0.1.0"
---

# Token & Context Cost-Guard

Make every agent session cheaper before it starts and stop runaway spend while it runs. Estimate the tokens, trim the filler, set a budget, and get a receipt. This file is a sample draft (version 0.1.0). The estimator and the circuit-breaker work. The trim rule is one rule only, and the missing pieces are listed at the end.

## Estimate before you send

- Run the estimator on the exact text that will be sent, never on a guess about its size.

- Use the venv Python in this repo, because the system Python has no tokenizer installed.

```text
~/workspace/tools/token-guard/venv/bin/python scripts/estimate.py count --file <path>
```

- Read the `tokens` field from the JSON output. Also read `chars` and `words` when you need to explain where the bulk sits.

- State the tokenizer in every answer. The sample uses tiktoken `cl100k_base`, the OpenAI GPT-4 family BPE. Counts are estimates. Claude and other providers use different tokenizers, so these numbers are not provider-exact billing.

- Never present an estimate as a bill. Say "about 618 tokens by estimate" and name the tokenizer in the same sentence.

## Trim with one rule

- Run the trim command on the same file and compare `before_tokens` with `after_tokens`.

```text
~/workspace/tools/token-guard/venv/bin/python scripts/estimate.py trim --file <path> --out <trimmed-path>
```

- The sample rule drops whole lines that carry no information of their own, collapses repeated blank lines, drops exact duplicate consecutive lines, and strips trailing whitespace. A line is dropped only when the whole line is filler, never when it holds content.

- Report the saving as tokens and percent, plus which rules fired. On the three sample prompts the rule saved 5.5 percent, 0 percent, and 10.0 percent. The 0 percent case is real. The repeated tool list in that file is not consecutive lines, so the rule misses it.

- Do not trim code, data, quoted text, or anything the task needs to run. When a line is borderline, keep it and say you kept it.

- Add new rules only as separate, testable rules with their own before and after counts. Never fold an untested rule into the sample rule.

## Circuit-breaker

- Set the budget before the work starts, in tokens, with the `--max` flag.

```text
~/workspace/tools/token-guard/venv/bin/python scripts/estimate.py budget --file <path> --max 500
```

- Treat the result as a gate. `OK_WITHIN_BUDGET` exits 0 and the work may proceed. `STOP_OVER_BUDGET` exits 2 and prints a STOP message. On STOP, trim context or split the task before sending anything.

- Pick the budget from the task, not from a habit. A short chat turn can take 500 tokens. A code review with a pasted file can take 5,000. Ask the user for the cap when the task has no natural one.

- Keep the breaker local and free. It reads the file and counts tokens. It sends nothing anywhere and needs no API key.

## Cost receipt

- Run the receipt command at the end of a session to record what the session cost by estimate.

```text
~/workspace/tools/token-guard/venv/bin/python scripts/estimate.py receipt --file <path> --max 1000 --price-per-m 5.00
```

- Supply `--price-per-m` only when the user gives a rate. The rate is their assumption, not a real price. Label it as assumed in every receipt and in every answer.

- Never hard-code a model price. Prices change per provider and per model, and a stale price turns an estimate into a false claim.

- Record the receipt as tokens in, tokens after trim, tokens saved, budget, status, and assumed cost. Keep receipts in one log file per project so a week of sessions can be compared.

## Honesty rules

- Say what the tokenizer is, say the numbers are estimates, and say the price is assumed. All three labels stay on every output.

- Show the measured number, never a rounded claim. Write "saved 34 tokens (5.5 percent)" and not "saved a lot".

- When a rule saves nothing, say so and name the reason. A zero is a measurement, not a failure.

- When the estimator cannot run on this machine, say so plainly and do not substitute a guess. A word-count ratio is not a token count.

## What the sample does not cover

- Block-level dedup for repeated paragraphs and tool lists anywhere in the text.

- Filler phrases that open a longer line instead of filling a whole short line.

- Restatement detection for the same instruction said three ways.

- Provider-aware pricing with real per-model input and output rates kept in a config file.

- MCP and tool trimming, depth and token caps for subagent loops, a runaway-loop detector, and cache-aware session resume.

- These pieces belong in the full skill. Build them one at a time, each with its own measured before and after counts.

## Available connectors

- Use `muse.connector_search` to find other connectors and `muse.skill_search` to find related skills.

- If nothing here fits, look on the web for a maintained API or MCP server and set it up with [Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md), or build a custom connector.

## Alternatives for better results

- Split a long task into smaller turns when trimming alone cannot fit the budget. A split task keeps the work and drops the repeated context.

- Cache the parts of a prompt that repeat across turns and send only what changed. Count both versions and show the saving.

- Ask the user for the budget cap before a long job starts. A cap agreed upfront is easier to hold than a cap set mid-run.
