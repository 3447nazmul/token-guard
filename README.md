# Token & Context Cost-Guard (`token-guard`)

**Estimate token cost before you send it. Trim the filler. Stop runaway spend before it starts.**

`token-guard` is a small, free, local-first skill for AI agent sessions: it counts the tokens in the exact text you are about to send, trims lines that carry no information, enforces a token budget with a circuit-breaker, and prints a cost receipt at the end of the session. No API key, nothing sent anywhere, nothing billed by the tool itself.

- **Estimate** — token count, characters, and words for any file, before it is sent.
- **Trim** — drop filler-only lines, collapse repeated blank lines, drop exact duplicate consecutive lines, strip trailing whitespace.
- **Budget (circuit-breaker)** — set a token cap; over budget the run stops with exit code 2 and a STOP message.
- **Receipt** — tokens in, tokens after trim, tokens saved, budget status, and estimated cost — with the rate labelled as assumed.

> **Sample, version 0.1.0.** The estimator and the circuit-breaker work and are measured below. The trim rule is one rule only, and the pieces still missing are listed at the end. This is not a finished skill — it is a working sample with honest numbers.

## Measured results (real runs, 2026-11-10)

Tokenizer: **tiktoken `cl100k_base`** (OpenAI GPT-4 family BPE), version 0.14.0. Counts are **estimates, not provider-exact billing** — Claude and other providers use different tokenizers. Never read these numbers as a bill.

| Sample | Before | After trim | Saved | Saved % | Rules fired |
|---|---:|---:|---:|---:|---|
| bloated-brief.md | 618 | 584 | 34 | 5.5% | 2 filler lines |
| dev-prompt.md | 554 | 554 | 0 | 0.0% | none |
| chat-transcript.md | 300 | 270 | 30 | 10.0% | 5 filler lines |
| **Total** | **1,472** | **1,408** | **64** | **4.3%** | 7 filler lines |

The one sample trim rule saves 5.5–10.0% on filler-heavy text. On `dev-prompt.md` it saved **0%** — the repeated tool descriptions there are not consecutive lines, so the consecutive-duplicate rule misses them, and the long closing line starts with filler but exceeds the 140-character guard. Both gaps are real and are listed under “What the sample does not cover.” A zero is a measurement, not a failure.

### Circuit-breaker check (verified)

```text
budget --file samples/bloated-brief.md --max 500
→ STOP_OVER_BUDGET, exit code 2, STOP message printed

budget --file samples/chat-transcript.md --max 500
→ OK_WITHIN_BUDGET, exit code 0
```

### Cost receipt check (verified)

```text
receipt --file samples/bloated-brief.md --max 1000 --price-per-m 5.00
→ input 618, after trim 584, saved 34 (5.5%), status OK_WITHIN_BUDGET
→ estimated cost $0.0029 after trim vs $0.0031 without trim
```

The `$5.00 per 1M tokens` rate is an **assumption supplied on the command line for demo math, not a real price**. Never hard-code a model price — prices change per provider and per model.

## Quick start

Requires Python 3 with `tiktoken` installed (a venv is enough):

```bash
pip install tiktoken
```

```text
# Count tokens in a file before sending it
python scripts/estimate.py count --file samples/bloated-brief.md

# Trim filler and compare before/after
python scripts/estimate.py trim --file samples/bloated-brief.md

# Set a budget gate — over budget, the run stops
python scripts/estimate.py budget --file samples/bloated-brief.md --max 500

# End-of-session receipt (rate is your assumption, not a real price)
python scripts/estimate.py receipt --file samples/bloated-brief.md --max 1000 --price-per-m 5.00
```

Rules for honest use:

- State the tokenizer in every answer, and say the numbers are estimates.
- Never present an estimate as a bill — say “about 618 tokens by estimate” and name the tokenizer in the same sentence.
- Do not trim code, data, quoted text, or anything the task needs to run. When a line is borderline, keep it and say you kept it.
- Supply `--price-per-m` only when the user gives a rate, and label it as assumed in every receipt.

## What's in this repo

- `SKILL.md` — the skill rules (v0.1.0, MIT): estimate, trim, circuit-breaker, receipt, and the honesty rules.
- `skill.yaml` — skill identity (name, title, description, category).
- `scripts/estimate.py` — the working estimator: `count`, `trim`, `budget`, `receipt`.
- `samples/` — the three sample prompts the numbers above were measured on (`bloated-brief.md`, `dev-prompt.md`, `chat-transcript.md`).
- `MEASUREMENTS.md` — the full measured record: method, exact commands run, and the results table.

## What the sample does not cover

The full skill still needs, each built one at a time with its own measured before/after counts:

1. Block-level dedup — repeated paragraphs and tool lists anywhere in the text, not only consecutive lines.
2. Filler inside long lines — filler phrases that open a longer line.
3. Restatement detection — the same instruction said three ways.
4. Provider-aware pricing — real per-model rates in a config file, never hard-coded as fact.
5. MCP and tool trimming, depth and token caps for subagent loops, a runaway-loop detector.
6. Cache-aware session resume and a per-session cost receipt log.

## License

MIT. See `SKILL.md` for the skill's license field.
