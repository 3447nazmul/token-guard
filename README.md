# token-guard — Token & Context Cost-Guard for AI Agents

A free, local-first token counter and cost guard for AI agent sessions — count, trim, budget, and price before you send.

**Estimate token cost before you send it. Trim the filler. Price it from real rates. Stop runaway spend before it starts.**

`token-guard` is a small, free, local-first skill for AI agent sessions: it counts the tokens in the exact text you are about to send, trims filler and repeats, enforces a token budget with a circuit-breaker, prices a request from real per-model rates, trims tool catalogs to the tools a task needs, stops looping subagents, resumes sessions cheaply, and logs every session's spend. No API key, nothing sent anywhere, nothing billed by the tool itself.

- **Estimate** — token count, characters, and words for any file, before it is sent.
- **Trim** — five rules: filler lines, filler phrases inside long lines, repeated blocks, duplicate lines anywhere, and restated sentences.
- **Budget (circuit-breaker)** — set a token cap; over budget the run stops with exit code 2 and a STOP message.
- **Price** — cost from real provider rates in `config/pricing.yaml` (14 models, verified 2026-11-10), with prompt-length tiers, batch discount, and cache-read rates.
- **Tools** — keep only the tools a task needs from an MCP/tool catalog, with a measured before/after count.
- **Guard** — depth and token caps plus a runaway-loop detector for subagent session logs.
- **Resume & receipts** — cache-aware session resume plan, and a per-session receipt log.

> **Version 1.0.0.** All seven pieces from the sample's missing list are built and measured below. The numbers are real runs, not estimates of the estimates.

## Measured results (real runs, 2026-11-10)

Tokenizer: **tiktoken `cl100k_base`** (OpenAI GPT-4 family BPE), version 0.14.0. Counts are **estimates, not provider-exact billing** — Claude and other providers use different tokenizers. Never read these numbers as a bill.

### Trim — all five rules

| Sample | Before | After trim | Saved | Saved % |
|---|---:|---:|---:|---:|
| bloated-brief.md | 618 | 518 | 100 | 16.2% |
| dev-prompt.md | 554 | 457 | 97 | 17.5% |
| chat-transcript.md | 300 | 270 | 30 | 10.0% |
| repeat-blocks.md | 480 | 335 | 145 | 30.2% |
| restatement-heavy.md | 264 | 237 | 27 | 10.2% |
| **Total** | **2,216** | **1,817** | **399** | **18.0%** |

The v0.1.0 sample's 0% case (`dev-prompt.md`) now saves **17.5%** — repeated tool lines, the filler opener on the closing line, and a restated sentence are all caught. Each rule is also measured alone in `MEASUREMENTS.md` (`--rules <name>`).

### Circuit-breaker, pricing, tools, guard, resume

```text
budget --file samples/bloated-brief.md --max 500
→ STOP_OVER_BUDGET, exit code 2, STOP message printed

price --model claude-haiku-5-5 --input 100000 --output 20000
→ $0.02 (base tier); 150,000 input tokens → $0.125 (tier re-prices the whole request)

tools trim --catalog samples/tool-catalog.json --needed read_file,run_tests
→ 830 → 167 tokens, saved 663 (79.9%)

guard check --log samples/agent-log-loop.jsonl --max-depth 3 --max-tokens 100000 --max-repeat 3
→ STOP_LOOP at turn 5, exit code 2

resume plan --state samples/session-state.json --new-turns samples/new-turns.json --model claude-haiku-5-5
→ 221 → 137 tokens (38.0% saved); $0.000022 → $0.000010
```

Rates are a **snapshot verified 2026-11-10** against each provider's official pricing page (see `config/pricing.yaml`). Re-check the official page before any money decision. An unknown model is an error, never a guessed price.

## Quick start — count, trim, budget, and price

Requires Python 3 with `tiktoken` and `PyYAML` installed (a venv is enough):

```bash
pip install tiktoken pyyaml
```

```text
# Count tokens in a file before sending it
python scripts/estimate.py count --file samples/bloated-brief.md

# Trim filler and compare before/after
python scripts/estimate.py trim --file samples/bloated-brief.md

# Set a budget gate — over budget, the run stops
python scripts/estimate.py budget --file samples/bloated-brief.md --max 500

# End-of-session receipt, priced from the sourced config
python scripts/estimate.py receipt --file samples/bloated-brief.md --max 1000 --model claude-haiku-5-5

# Price a request from real rates
python scripts/estimate.py price --model gpt-6-luna --input 100000 --output 5000 --cached-input 50000

# Keep only the tools a task needs
python scripts/estimate.py tools trim --catalog samples/tool-catalog.json --needed read_file,run_tests

# Guard a subagent session log
python scripts/estimate.py guard check --log samples/agent-log-loop.jsonl --max-depth 3 --max-tokens 50000 --max-repeat 3

# Plan a cheap resume and log the session's spend
python scripts/estimate.py resume plan --state samples/session-state.json --new-turns samples/new-turns.json
python scripts/estimate.py session add --log receipts.jsonl --session sess-001 --input 100000 --output 20000 --model claude-haiku-5-5
python scripts/estimate.py session report --log receipts.jsonl
```

Honest-use rules:

- State the tokenizer in every answer, and say the numbers are estimates.
- Never present an estimate as a bill — say “about 618 tokens by estimate” and name the tokenizer in the same sentence.
- Say whether a cost is sourced (from the pricing config) or assumed (a rate you supplied). Without a rate, there is no cost.
- Do not trim code, data, quoted text, or anything the task needs to run. When a line is borderline, keep it and say you kept it.

## What's in this repo

- `SKILL.md` — the skill rules (v1.0.0, MIT): estimate, trim, circuit-breaker, receipt, pricing, tool trimming, loop guard, resume, session receipts, and the honesty rules.
- `skill.yaml` — skill identity (name, title, description, category, version 1.0.0).
- `config/pricing.yaml` — provider rates, sourced and dated 2026-11-10 (14 models).
- `scripts/estimate.py` — the working tool: `count`, `trim`, `budget`, `receipt`, `price`, `tools trim`, `guard check`, `resume plan`, `session add/report`.
- `samples/` — the files the numbers above were measured on: `bloated-brief.md`, `dev-prompt.md`, `chat-transcript.md`, `repeat-blocks.md`, `restatement-heavy.md`, `tool-catalog.json`, `agent-log-loop.jsonl`, `agent-log-clean.jsonl`, `session-state.json`, `new-turns.json`, `receipts-demo.jsonl`.
- `MEASUREMENTS.md` — the full measured record: method, per-rule counts, and every command's verified result.

## What v1.0.0 still does not cover

- Synonym paraphrases defeat the restatement rule; a semantic check would need embeddings — deliberately out of scope for a local, free, no-API-key tool.
- Restatements split across hard-wrapped lines are not caught.
- Cache write costs are not charged (steady-state totals only).
- Rates are a 2026-11-10 snapshot. If a rate cannot be re-verified, drop it from `config/pricing.yaml` instead of guessing.

## License

MIT. See `SKILL.md` for the skill's license field.
