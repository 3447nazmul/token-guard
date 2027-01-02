# Token & Context Cost-Guard — Measurements (v1.0.0)

All numbers are real runs of `scripts/estimate.py` with the tiktoken
`cl100k_base` BPE tokenizer, on the files in `samples/`. First measured
2026-11-10; re-measured 2026-11-14, 2026-11-17, 2026-11-21,
2026-11-28, 2026-12-05, 2026-12-12, 2026-12-26 and 2027-01-02 — every number
below reproduced exactly, and the pricing section (§4) was
re-verified and updated 2027-01-02 (0 models added, 2 rates moved,
0 models dropped).
Nothing here is simulated, estimated by hand, or averaged
from other sources.

## Honest labels (read first)

- **Counts are estimates, not billing.** `cl100k_base` is the OpenAI
  GPT-4 family tokenizer. Claude and other providers use different
  tokenizers — Claude models from 4.7 onward count about 30% MORE tokens
  for the same text. A token count from this skill is a planning number,
  never a bill.
- **Cost appears only with a rate, and the rate is always labelled.**
  `sourced` = from `config/pricing.yaml` (rates verified 2027-01-02
  against each provider's official pricing page, cross-checked against
  2–3 independent summaries). `assumed` = a rate the caller supplied
  on the command line, never a real price. No rate, no cost.
- **An unknown model is an error, never a guessed price.** If a model
  is not in the pricing config, `price` and `--model` fail with exit 2
  and list the known models.
- Costs in this file are USD.

## 1. Trim — all rules (the headline)

| File | Before | After | Saved | Saved % | Rules that fired |
|---|---|---|---|---|---|
| `samples/bloated-brief.md` | 618 | 518 | 100 | 16.2% | filler_lines 4 |
| `samples/dev-prompt.md` | 554 | 457 | 97 | 17.5% | duplicate_lines_anywhere 4, filler_phrases_stripped 2, restatements_dropped 1 |
| `samples/chat-transcript.md` | 300 | 270 | 30 | 10.0% | filler_lines 5 |
| `samples/repeat-blocks.md` | 480 | 335 | 145 | 30.2% | duplicate_blocks 3 |
| `samples/restatement-heavy.md` | 264 | 237 | 27 | 10.2% | restatements_dropped 2 |
| **Total** | **2,216** | **1,817** | **399** | **18.0%** | |

### What was actually removed (verified by diff)

- **bloated-brief** — 4 whole filler lines: the "Great question! Here is a
  comprehensive overview…" opener, a line that was four filler sentences
  in a row ("I hope this helps! Let me know… Feel free to ask… I hope
  this helps!"), the "In conclusion… To summarize… Thanks for reading!"
  closing, and "Let me know if you have any questions."
- **dev-prompt** — the 0% case is fixed. The 4 tool-list lines that
  repeat later in the file, the trailing "Of course! " opener plus the
  trailing "Let me know if you need anything else." sentence on the
  closing line, and the repeated "Bugs first, security second,
  performance third, style last." sentence.
- **chat-transcript** — 5 trailing filler lines ("Thanks!", "Let me know
  if you need anything else.", "I hope this helps!", "Feel free to reach
  out if you have any other questions.", "Thanks!").
- **repeat-blocks** — 3 whole blocks: the "Tools you may use" list twice
  (heading + 4 lines, both repeats) and the repeated "The current website
  is old…" paragraph.
- **restatement-heavy** — 2 restated sentences: "Bugs first, security
  second, performance third, style last." and "The tools listed above are
  the only tools you are allowed to use." (Each repeats an earlier
  sentence with the same content words in a different order.)

## 2. Trim — each rule measured alone

`trim --rules <name>` runs one rule, so every piece is proven on its own:

| Rule | File | Before | After | Saved | Rule count |
|---|---|---|---|---|---|
| `line` (v0.1.0 baseline) | bloated-brief | 618 | 584 | 34 | filler_lines 2 |
| `line` (v0.1.0 baseline) | dev-prompt | 554 | 554 | **0** | — (the 0% gap) |
| `line` (v0.1.0 baseline) | chat-transcript | 300 | 270 | 30 | filler_lines 5 |
| `phrases` (piece 2) | dev-prompt | 554 | 542 | 12 | filler_phrases_stripped 2 |
| `line_anywhere` (piece 1) | repeat-blocks | 480 | 347 | 133 | duplicate_lines_anywhere 11 |
| `block` (piece 1) | repeat-blocks | 480 | 335 | 145 | duplicate_blocks 3 |
| `restatement` (piece 3) | restatement-heavy | 264 | 237 | 27 | restatements_dropped 2 |

Notes:
- The `line` row reproduces the v0.1.0 numbers exactly — the old rule
  was not changed, only extended.
- `block` alone saves more than `line_anywhere` alone on repeat-blocks
  (145 vs 133) because it removes the whole repeated section including
  its heading. With all rules, `block` runs first and wins, so the
  all-rules total is 145, not 133 + 145 — rules never double-count.
- `restatement` catches near-identical wording (same content words,
  different order or form, word-set Jaccard ≥ 0.8, both sentences with
  5+ content words). A paraphrase that swaps in synonyms ("issues" for
  "problems") shares too few words and survives — that is the documented
  scope of the rule, not a bug. A restatement split across hard-wrapped
  lines is not caught either; keep lines unwrapped for the strongest
  check.

## 3. Circuit-breaker (`budget`, `receipt`)

- `budget --file samples/bloated-brief.md --max 500` →
  `STOP_OVER_BUDGET`, exit code 2, STOP on stderr. (618 > 500.)
- `budget --file samples/chat-transcript.md --max 500` →
  `OK_WITHIN_BUDGET`, exit code 0. (300 ≤ 500.)
- `receipt --file samples/bloated-brief.md --max 600 --model
  claude-haiku-5-5` → after-trim 518, `OK_WITHIN_BUDGET`, sourced cost
  **$0.000052** after trim vs **$0.000062** without trim.
- `receipt --file samples/bloated-brief.md --max 500 --model
  claude-haiku-5-5` → `STOP_OVER_BUDGET`, exit code 2, even after trim.
- v0.1.0 assumed-rate behaviour intact: `receipt --max 1000
  --price-per-m 5.0` on bloated-brief → $0.0026 after trim vs $0.0031
  before (rate labelled as assumed).

## 4. Provider pricing (`price`) — config verified 2027-01-02

`config/pricing.yaml` holds 31 models (Anthropic 9, OpenAI 12, Google 10),
each rate with its source and a `verified: 2027-01-02` date. Re-check the
provider's official pricing page before any money decision — this is a
snapshot, not a price guarantee.

What the 2027-01-02 re-verification changed: Gemini 3.8 Flash and
3.6 Flash promotional rates ended 31 Dec 2026, so both moved to
their list rates on 1 Jan 2027 — $1.50 in / $7.50 out, cache read
$0.15 (official Gemini API pricing page, summaries checked
1-2 Jan 2027). Spot check (100k input / 20k output): each Flash
model $0.30; batch 10k in / 2k out on 3.8 Flash $0.015 — reproduced
by real runs 2027-01-02. No model added or dropped; Anthropic and
OpenAI rates re-verified unchanged (summaries checked 1 Jan 2027).
Watch dates: Gemini 4 cache writes 1.25x from 12 Jan 2027; GPT-4o
family leaves the API 14 Jan 2027.

What the 2026-12-26 re-verification changed: 3 models added —
Claude Opus 5.6 ($4/$20, cache read $0.20) and Claude Sonnet 5.6
($2/$10, cache read $0.10), launched 21 Dec 2026 at the 5.5 prices
per Anthropic's official announcement and pricing page (summaries
checked 22–25 Dec 2026); Gemini Helium ($1.50/$7.50, cached
$0.075), released 18 Dec 2026 as Gemini 4 Hydrogen's successor at
the same rates per Google's announcement and pricing page
(summaries checked 20–24 Dec 2026). No rate moved and no model was
dropped: OpenAI's main table is unchanged (GPT-6.3 Astra, GPT-6.2
Sol, GPT-6.1 Terra, GPT-6 Luna; official page crawl 25 Dec 2026),
and every earlier Anthropic and Google rate re-verified unchanged.
Spot checks (100k input / 20k output): Opus 5.6 $0.80, Sonnet 5.6
$0.40, Helium $0.30 — all reproduced by real runs 2026-12-26.
Watch dates unchanged: Gemini 3.8/3.6 Flash promo ends 31 Dec 2026
(rates double 1 Jan 2027); Gemini 4 cache writes 1.25x from
12 Jan 2027; GPT-4o family leaves the API 14 Jan 2027.

What the 2026-12-12 re-verification changed: 1 model added (GPT-6.3
Astra, $8/$40, cached $0.40 — launched 11 Dec 2026, verified on
OpenAI's official pricing page and launch announcement; same standard
rates as GPT-6.2 Astra). No rate moved and no model was dropped: all
seven Anthropic rates and all nine Google rates re-verified unchanged
on the official pages; GPT-6 Astra, GPT-6.1 Sol and GPT-6.2 Astra
have left OpenAI's main pricing table but no retirement was announced
and their rates re-verified unchanged (model page / Dec 2–9 summaries),
so they are kept. GPT-5.6 Sol's $5/$30 (cached $0.50) re-verified via
OpenAI's model page (4 Dec) and OpenRouter (12 Dec); its Codex picker
removal is Codex-only, not an API retirement. Rumoured models were NOT
added: Claude Opus 5.6 and Gemini 5 / "Krypton" have no official
announcement, model ID or pricing page. Google's page now warns that
from 12 Jan 2027 Gemini 4 cache writes cost 1.25x with a 0.05x read
discount — the cache-read rates here already reflect 0.05x, and cache
writes are not charged by this tool (see §9).

What the 2026-12-05 re-verification changed: 3 rates moved and 2 models
were dropped. Gemini 4 Argon and Gemini 4 Carbon rose from $2/$10 to
$4/$20 (cached $0.20) on 1 Dec 2026 — the introductory rates expired
30 Nov 2026, verified on Google's official pricing page; Argon is now
deprecated and routes to Carbon from 15 Dec 2026. GPT-5.6 Sol is back
at its list $5/$30 (cached $0.50) after its $4/$20 promotion ended
30 Nov 2026, verified via three independent summaries checked 1–4 Dec
2026. Gemini 2.5 Pro and Gemini 2.5 Flash were DROPPED: neither has a
pricing section on Google's official page any more, and from 1 Dec 2026
their requests route to Gemini 3.8 Flash / 3.5 Flash-Lite at those
models' rates — keeping the old rates would misprice. Every other rate
re-verified unchanged against the three official pricing pages. No new
model from any provider since 18 Nov 2026 (Gemini 4 Neon was the last).

What the 2026-11-28 re-verification changed: 1 model added (Gemini 4
Neon, $3/$15, cached $0.15 — launched 18 Nov 2026, verified on Google's
official pricing page and the Google launch post). Every other rate
re-verified unchanged against the three official pricing pages.
GPT-5.6 Sol's promotional pricing still runs through 30 Nov 2026 (page
note re-read 2026-11-28); its list $5/$30 rate must be checked on the
next weekly run. Terra and Luna are no longer on OpenAI's main pricing
table but their rates were re-verified unchanged via secondary sources
and the page's background-request note naming both models.

What the 2026-11-21 re-verification changed: 2 models added (GPT-6.2
Astra, $8/$40, cached $0.40 — 20% below GPT-6 Astra, cached input 60%
cheaper; GPT-6.2 Sol, $2/$10, cached $0.10 — same rates as GPT-6.1
Sol). Both launched 17 Nov 2026 and were verified on OpenAI's official
pricing page and the community launch post. Every other rate
re-verified unchanged against the three official pricing pages.
GPT-5.6 Sol is off OpenAI's main table but the page still notes its
promotional pricing runs through 30 Nov 2026, so its rate stays as the
2026-11-17 snapshot.

What the 2026-11-17 re-verification changed: 2 models added (Claude
Mythos 5.1, $10/$50, cache $0.25 — trusted access only; GPT-5.6 Sol,
promotional $4/$20, cached $0.40, through 30 Nov 2026, list $5/$30
after). Every other rate re-verified unchanged against the three
official pricing pages. OpenAI's main table now lists the GPT-6 family
only; the four GPT-4o-family rates are the 2026-11-14 verified snapshot
(the models stay live until 14 Jan 2027). New notes in SKILL.md: the
config does NOT apply Anthropic Fast mode, US-only inference (1.1x),
or OpenAI regional processing (10% uplift).

What the 2026-11-14 re-verification changed: 10 models added (Claude
Fable 5.2, Claude Mythos 5.2, GPT-6 Astra, GPT-6.1 Sol, GPT-6.1 Terra,
Gemini 4 Argon, Gemini 4 Carbon, Gemini 4 Hydrogen, Gemini 3.6 Flash,
Gemini 3.5 Flash-Lite); the Sonnet 5.5 / Opus 5.5 200K tiers were
removed — Anthropic's official page bills the full 1M context at
standard pricing, so the tier could not be re-verified; Gemini 2.5
Flash-Lite gained a verified cache-read rate ($0.01); Gemini 2.5 Pro
and 2.5 Flash are marked deprecated (from 1 Dec 2026 their requests
route to Gemini 3.8 Flash and 3.5 Flash-Lite).

| Check | Result |
|---|---|
| Haiku 5.5, 100,000 in / 20,000 out | **$0.02** (base tier, ≤100K prompt) |
| Haiku 5.5, 150,000 in / 20,000 out | **$0.125** — tier applied, whole request re-priced at $0.50 in / $2.50 out |
| Sonnet 5.5, 250,000 in / 20,000 out | **$0.70** — flat, no tier: the 200K tier was removed 2026-11-14 (official page: full 1M context at standard pricing) |
| Opus 5.5, 250,000 in / 20,000 out | **$1.40** — flat, no tier, same reason as Sonnet |
| Fable 5.2, 100,000 in / 20,000 out | **$1.60** (new top model, $8 in / $40 out) |
| Mythos 5.1, 100,000 in / 20,000 out | **$2.00** (new 2026-11-17, $10 in / $50 out — trusted access only) |
| GPT-5.6 Sol, 100,000 in (50,000 cached) / 20,000 out | **$0.875** (re-priced 2026-12-05: 50k fresh × $5.00 + 50k cached × $0.50 + 20k out × $30.00 — list rate from 1 Dec 2026, promotion ended 30 Nov 2026) |
| GPT-6.3 Astra, 100,000 in / 20,000 out | **$1.60** (new 2026-12-12: $8 in / $40 out, launched 11 Dec 2026; same standard rates as GPT-6.2 Astra) |
| GPT-6.2 Astra, 100,000 in / 20,000 out | **$1.60** (new 2026-11-21: $8 in / $40 out, launched 17 Nov 2026) |
| GPT-6.2 Sol, 100,000 in (50,000 cached) / 20,000 out | **$0.305** (new 2026-11-21: 50k fresh × $2.00 + 50k cached × $0.10 + 20k out × $10.00) |
| GPT-6.1 Sol, 100,000 in (50,000 cached) / 20,000 out | **$0.305** (50k fresh × $2.00 + 50k cached × $0.10 + 20k out × $10.00) |
| GPT-6 Luna, 100,000 in (50,000 cached) / 5,000 out | **$0.008** (50k fresh × $0.10 + 50k cached × $0.01 + 5k out × $0.50) |
| GPT-4o, 100,000 in (80,000 cached) / 5,000 out | **$0.20** (20k fresh × $2.50 + 80k cached × $1.25 + 5k out × $10.00) |
| Gemini 4 Argon, 100,000 in / 20,000 out | **$0.80** ($4.00 in / $20.00 out from 1 Dec 2026; deprecated — routes to Carbon from 15 Dec 2026) |
| Gemini 4 Carbon, 100,000 in / 20,000 out | **$0.80** ($4.00 in / $20.00 out from 1 Dec 2026) |
| Gemini 4 Hydrogen, 100,000 in / 20,000 out | **$0.30** ($1.50 in / $7.50 out; launched 12 Nov 2026) |
| Gemini 2.5 Flash-Lite, 100,000 in (50,000 cached) / 20,000 out | **$0.0135** (50k fresh × $0.10 + 50k cached × $0.01 + 20k out × $0.40) — cache-read rate verified 2026-11-14; this used to be an error |
| Gemini 3.5 Flash-Lite, 100,000 in (50,000 cached) / 20,000 out | **$0.0665** (50k fresh × $0.30 + 50k cached × $0.03 + 20k out × $2.50) |
| Gemini 3.8 Flash, batch, 10,000 in / 2,000 out | **$0.015** (batch = 50% off fresh in/out; list rates from 1 Jan 2027) |
| Gemini 4 Neon, 100,000 in / 20,000 out | **$0.60** (new 2026-11-28: $3 in / $15 out, launched 18 Nov 2026; 100k × $3.00 + 20k × $15.00) |
| Unknown model (`gpt-99`, and dropped `gemini-2.5-pro`) | error, exit 2, lists the 31 known models — never a guessed price |

## 5. Tool trimming (`tools trim`) — piece 5

Catalog: `samples/tool-catalog.json`, 10 tools with verbose
descriptions and input schemas.

| Check | Result |
|---|---|
| Keep 2 tools (`read_file`, `run_tests`) | 830 → **167 tokens, saved 663 (79.9%)** |
| Same 2 tools, descriptions also stripped (`--show-stripped`) | 77 tokens — reported only, never the default; only safe when the caller re-supplies the descriptions at call time |
| Needed tool missing from the catalog (`does_not_exist`) | warning on stderr, keeps the found tool: 830 → 91, saved 739 |

Per-tool token counts (canonical JSON, `cl100k_base`): read_file 88,
write_file 109, run_tests 77, search_code 94, check_syntax 74,
git_status 62, git_diff 70, send_email 108, web_search 76, fetch_url 78.
The biggest single saving is dropping tools the task never calls.

## 6. Loop guard (`guard check`) — piece 6

| Log | Caps | Result |
|---|---|---|
| `samples/agent-log-loop.jsonl` (same step 6× in a row) | depth 3, tokens 100,000, repeat 3 | **STOP_LOOP at turn 5**, exit 2 — stops at the 3rd consecutive repeat, before the remaining turns run |
| `samples/agent-log-clean.jsonl` (6 varied turns) | depth 3, tokens 100,000, repeat 3 | **OK**, exit 0, cumulative 6,000 |
| clean log | depth cap 2 | **STOP_DEPTH at turn 3**, exit 2 |
| clean log | token cap 5,000 | **STOP_BUDGET at turn 5**, cumulative 5,400, exit 2 |

## 7. Session resume (`resume plan`) — piece 7a

State: `samples/session-state.json` (stable prefix 41 tokens, 8 history
turns 139 tokens, compact summary 55 tokens), new turns:
`samples/new-turns.json` (41 tokens).

| Check | Result |
|---|---|
| Full resend vs resume (tokens only) | **221 → 137, saved 84 (38.0%)** |
| Same, priced on Claude Haiku 5.5 (`--model claude-haiku-5-5`) | **$0.000022 → $0.000010, saved $0.000012** — prefix at the $0.01 cache-read rate, history NOT resent |
| State file with no `history_summary` | clean error, exit 2 — the tool never invents a summary |

## 8. Session receipts (`session add` / `session report`) — piece 7b

Demo log: `samples/receipts-demo.jsonl` (4 turns, generated by the tool
itself). Report:

| | |
|---|---|
| Turns | 4 |
| Total tokens | 206,500 (171,000 in + 35,500 out, 50,000 cached) |
| Cost, sourced | **$0.0255** (Haiku $0.0155 + GPT-6 Luna $0.0100) |
| Cost, assumed | **$0.05** (one turn at a caller-supplied $2.00/1M) |
| Turns without cost | 1 (no rate supplied — tokens only, cost null) |

Sourced and assumed costs are reported separately, never added together.
Per-session cost sums are rounded to 6 decimals.

## 9. What the full skill still does not cover

- **Synonym paraphrases** defeat the restatement rule (see §2). A
  semantic check would need embeddings — deliberately out of scope for
  a local, free, no-API-key tool.
- **Restatements split across hard-wrapped lines** are not caught (the
  rule compares sentences within a line).
- **Cache write costs** are not charged: the config lists the 1.25× /
  2× multipliers, but `price`/`resume` only charge cache *reads*. A
  first-turn cache write costs more than the read — the totals here are
  steady-state, not first-run.
- **Batch + cache together** is an approximation: batch halves fresh
  input/output rates; the cached rate is left as listed.
- **Claude 4.7+ tokenizer drift** (~30% more tokens for the same text)
  is warned about in the config, not modelled in the counts.
- **Prices change.** Every rate in `config/pricing.yaml` is dated
  2026-12-12. If a rate cannot be re-verified, drop it from the file
  instead of guessing.
