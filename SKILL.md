---
name: token-guard
description: |
  Estimate token cost before sending, trim filler from context, price a
  request from real provider rates, trim tool catalogs, stop runaway
  subagent loops, and resume sessions cheaply with a per-session cost
  receipt log. Use when a task will send a long prompt, a big file, many
  agent turns, or a large tool list, and the user wants to know what it
  costs before it runs.
license: MIT
metadata:
  version: "1.0.0"
---

# Token & Context Cost-Guard

Make every agent session cheaper before it starts and stop runaway spend while it runs. Estimate the tokens, trim the filler, price the request from real rates, trim the tools, guard the loops, resume cheaply, and get a receipt. Version 1.0.0 — all seven pieces from the sample's missing list are built and measured (see `MEASUREMENTS.md`).

## Run it

Use the venv Python in this repo, because the system Python has no tokenizer installed.

```text
~/workspace/tools/token-guard/venv/bin/python scripts/estimate.py <command>
```

The tool is local only. No API key, no network call, nothing billed by the tool itself.

## Estimate before you send

- Run the estimator on the exact text that will be sent, never on a guess about its size.

```text
.../estimate.py count --file <path>
```

- Read the `tokens` field from the JSON output. Also read `chars` and `words` when you need to explain where the bulk sits.

- State the tokenizer in every answer. The skill uses tiktoken `cl100k_base`, the OpenAI GPT-4 family BPE. Counts are estimates. Claude and other providers use different tokenizers — Claude models from 4.7 onward count about 30% more tokens for the same text — so these numbers are not provider-exact billing.

- Never present an estimate as a bill. Say "about 618 tokens by estimate" and name the tokenizer in the same sentence.

## Trim: five rules, each measured alone

```text
.../estimate.py trim --file <path> --out <trimmed-path>
.../estimate.py trim --file <path> --rules block
```

- `trim` runs all five rules by default and reports which fired. `--rules` runs a comma list, so one rule can be measured in isolation.
- `line` — the v0.1.0 rule: drop whole lines that are only filler (under 140 chars), collapse repeated blank lines, drop exact duplicate consecutive lines, strip trailing whitespace.
- `phrases` — strip pure-filler sentences from the start and end of a long line (e.g. "Of course! … Let me know if you need anything else."). The middle of a line is never touched.
- `block` — drop a whole repeated paragraph, anywhere in the file, keeping the first occurrence. Only blocks of 40+ normalized characters qualify.
- `line_anywhere` — drop an exact duplicate line wherever it appears (40+ chars only), so short repeated lines that carry meaning are never touched.
- `restatement` — drop a sentence that says the same thing as an earlier kept sentence (same content words, word-set Jaccard ≥ 0.8, both sentences with 5+ content words). The first wording is always kept.
- Rules in order: `line`, `phrases`, `block`, `line_anywhere`, `restatement`. `block` runs before `line_anywhere` so a repeated section is removed whole, heading included, instead of leaving an orphan heading.
- Code fences (```) are never trimmed by any rule.
- Measured on the samples: 2,216 → 1,817 tokens, 399 saved (18.0%). The v0.1.0 0% case (`dev-prompt.md`) now saves 17.5% (554 → 457).
- Do not trim code, data, quoted text, or anything the task needs to run. When a line is borderline, keep it and say you kept it.
- Honest limits: synonym paraphrases defeat `restatement` ("issues" for "problems" shares too few words); a restatement split across hard-wrapped lines is not caught. Both are documented, not hidden.

## Circuit-breaker

- Set the budget before the work starts, in tokens, with the `--max` flag.

```text
.../estimate.py budget --file <path> --max 500
```

- Treat the result as a gate. `OK_WITHIN_BUDGET` exits 0 and the work may proceed. `STOP_OVER_BUDGET` exits 2 and prints a STOP message. On STOP, trim context or split the task before sending anything.
- Pick the budget from the task, not from a habit. A short chat turn can take 500 tokens. A code review with a pasted file can take 5,000. Ask the user for the cap when the task has no natural one.
- Add `--model <id>` to price the budget check from the sourced config, or `--price-per-m <rate>` for an assumed rate (labelled as assumed).

## Cost receipt

```text
.../estimate.py receipt --file <path> --max 1000 --model claude-haiku-5-5
```

- Records tokens in, tokens after trim, tokens saved, budget, status, and cost. With `--model` the cost is sourced from `config/pricing.yaml`; with `--price-per-m` it is an assumed rate the caller supplied. Without either, the receipt is tokens only — no cost is invented.
- For a whole session instead of one file, use the receipt log (see below).

## Provider pricing

```text
.../estimate.py price --list
.../estimate.py price --model claude-haiku-5-5 --input 100000 --output 20000 --cached-input 50000
.../estimate.py price --model gemini-3.8-flash --input 10000 --output 2000 --batch
```

- Rates live in `config/pricing.yaml` — 29 models (Anthropic, OpenAI, Google), each with its source and a `verified: 2026-11-28` date. Re-check the provider's official pricing page before any money decision: this is a snapshot, not a price guarantee.
- Prompt-length tiers apply automatically: above the tier threshold the whole request re-prices at the higher rate (Haiku above 100,000 prompt tokens; Gemini 2.5 Pro and Gemini 3.1 Pro Preview above 200,000). Sonnet 5.5 and Opus 5.5 have no long-prompt surcharge — the full 1M context is billed at standard pricing.
- Batch API halves fresh input/output rates. Cache reads charge the cache-read rate (about 10% of input).
- Price modifiers the config does NOT apply: Anthropic Fast mode (Fable 5.2 $16/$80, Mythos 5.2 $16/$80, Opus 5.5 $8/$40) and US-only inference (1.1x); OpenAI regional processing (10% uplift on models released on or after 5 Mar 2026). Add them by hand when they apply.
- An unknown model is an error, never a guessed price. If a rate cannot be re-verified, drop it from the config instead of guessing.
- Cache write costs are NOT charged (steady-state totals only — a first-turn cache write costs more than the read).

## Trim the tools (MCP)

```text
.../estimate.py tools trim --catalog tools.json --needed read_file,run_tests --out trimmed.json
```

- Send a model only the tools the task needs. The catalog is counted whole, then only the `--needed` tools are kept and counted.
- Measured: 10 tools → 2 tools, 830 → 167 tokens, saved 663 (79.9%). The biggest saving is dropping tools the task never calls.
- Descriptions stay on the kept tools by default: a model cannot use a tool it cannot read. `--show-stripped` only reports the count with descriptions dropped — use it only when the caller re-supplies the descriptions at call time.
- A needed tool missing from the catalog prints a warning and keeps the ones found.

## Guard the loops

```text
.../estimate.py guard check --log session.jsonl --max-depth 3 --max-tokens 50000 --max-repeat 3
```

- The log is JSONL: one line per turn with `turn`, `agent`, `depth`, `tokens`, `summary`.
- Stops on the first trip: depth over `--max-depth`, cumulative tokens over `--max-tokens`, or the same normalized summary repeating `--max-repeat` times in a row (a runaway loop). STOP exits 2 with the reason and the turn number; OK exits 0.
- Measured: the looping sample stops at turn 5 (3rd consecutive repeat); the clean sample passes; depth and budget caps each trip at the right turn.

## Resume cheaply, log every session

```text
.../estimate.py resume plan --state session-state.json --new-turns new-turns.json --model claude-haiku-5-5
.../estimate.py session add --log receipts.jsonl --session sess-001 --input 100000 --output 20000 --cached-input 50000 --model claude-haiku-5-5
.../estimate.py session report --log receipts.jsonl
```

- `resume plan` compares resending the full history against resending only the stable prefix (cache-eligible) + a compact history summary + the new turns. Measured: 221 → 137 tokens, saved 84 (38.0%); on Haiku, $0.000022 → $0.000010.
- The summary must exist in the state file (`history_summary`). The tool never invents a summary — a missing one is a clean error.
- `session add` appends one receipt line to a JSONL log. Cost is sourced when `--model` is given, assumed when `--price-per-m` is given, and absent (cost null) otherwise.
- `session report` totals a log. Sourced and assumed costs are reported separately and never added together. Per-session sums are rounded to 6 decimals.

## Honesty rules

- Say what the tokenizer is, say the numbers are estimates, and say the price is sourced or assumed. All three labels stay on every output.
- Show the measured number, never a rounded claim. Write "saved 100 tokens (16.2 percent)" and not "saved a lot".
- When a rule saves nothing, say so and name the reason. A zero is a measurement, not a failure.
- When the estimator cannot run on this machine, say so plainly and do not substitute a guess. A word-count ratio is not a token count.
- Never hard-code a model price in a prompt, a message, or a receipt. Prices live in `config/pricing.yaml` and carry their verified date.

## Available connectors

- Use `muse.connector_search` to find other connectors and `muse.skill_search` to find related skills.

- If nothing here fits, look on the web for a maintained API or MCP server and set it up with [Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md), or build a custom connector.

## Alternatives for better results

- Split a long task into smaller turns when trimming alone cannot fit the budget. A split task keeps the work and drops the repeated context.

- Cache the parts of a prompt that repeat across turns and send only what changed. Count both versions and show the saving.

- Ask the user for the budget cap before a long job starts. A cap agreed upfront is easier to hold than a cap set mid-run.

## What v1.0.0 still does not cover

- Synonym paraphrases defeat the restatement rule; a semantic check would need embeddings — deliberately out of scope for a local, free, no-API-key tool.
- Restatements split across hard-wrapped lines are not caught.
- Cache write costs are not charged (steady-state only).
- Batch + cache together is an approximation (cached rate left as listed).
- Rates are a 2026-11-28 snapshot. If a rate cannot be re-verified, drop it from `config/pricing.yaml` instead of guessing.
