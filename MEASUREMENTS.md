# Token-Guard sample: measured results

Sample built 2026-11-10. All numbers below are real outputs of
`scripts/estimate.py`, run on this machine with the venv Python at
`~/workspace/tools/token-guard/venv/bin/python`.

## Method

- Tokenizer: tiktoken `cl100k_base` (OpenAI GPT-4 family BPE), version 0.14.0.
- Counts are ESTIMATES. Claude and other providers use different tokenizers,
  so these numbers are not provider-exact billing. Never present them as a bill.
- Cost figures use an assumed rate of $5.00 per 1M tokens, supplied on the
  command line. That rate is an assumption for demo math, not a real price.
- Sample prompts are in `samples/`. They were written for this test and are
  not real user data.

## Results

| Sample | Before | After trim | Saved | Saved % | Rules fired |
|---|---|---|---|---|---|
| bloated-brief.md | 618 | 584 | 34 | 5.5% | 2 filler lines |
| dev-prompt.md | 554 | 554 | 0 | 0.0% | none |
| chat-transcript.md | 300 | 270 | 30 | 10.0% | 5 filler lines |
| Total | 1472 | 1408 | 64 | 4.3% | 7 filler lines |

Commands run (exact):

```
python scripts/estimate.py count --file samples/bloated-brief.md
python scripts/estimate.py trim --file samples/bloated-brief.md
python scripts/estimate.py count --file samples/dev-prompt.md
python scripts/estimate.py trim --file samples/dev-prompt.md
python scripts/estimate.py count --file samples/chat-transcript.md
python scripts/estimate.py trim --file samples/chat-transcript.md
```

## What the numbers mean

- The one sample trim rule (drop whole lines that are only filler, collapse
  repeated blank lines, drop exact duplicate consecutive lines, strip trailing
  whitespace) saves 5.5 to 10.0% on filler-heavy text.
- On dev-prompt.md it saved 0. The repeated tool descriptions in that file
  are NOT consecutive lines, so the consecutive-duplicate rule misses them,
  and the long closing line starts with filler but exceeds the 140-character
  guard. Both gaps are real and are listed under "Missing" below.
- A diff of the trimmed brief confirmed exactly 2 lines removed:
  "Great question! Here is a comprehensive overview of the project..."
  and "Let me know if you have any questions."

## Circuit-breaker check (verified)

```
python scripts/estimate.py budget --file samples/bloated-brief.md --max 500
-> status STOP_OVER_BUDGET, exit code 2, stderr STOP message printed

python scripts/estimate.py budget --file samples/chat-transcript.md --max 500
-> status OK_WITHIN_BUDGET, exit code 0
```

## Cost receipt check (verified)

```
python scripts/estimate.py receipt --file samples/bloated-brief.md --max 1000 --price-per-m 5.00
-> input 618, after trim 584, saved 34 (5.5%), status OK_WITHIN_BUDGET
-> estimated cost $0.0029 after trim vs $0.0031 without trim
   (assumed $5.00 per 1M tokens, not a real price)

python scripts/estimate.py receipt --file samples/bloated-brief.md --max 500 --price-per-m 5.00
-> status STOP_OVER_BUDGET, exit code 2
```

## Missing for the full skill

1. Block-level dedup: catch repeated paragraphs and tool lists anywhere in
   the text, not only consecutive duplicate lines.
2. Filler inside long lines: detect filler phrases that open a longer line
   instead of only whole short lines.
3. Restatement detection: catch the same instruction said three ways
   (the dev-prompt "bugs first, security second" repeats).
4. Provider-aware pricing: real per-model input and output rates, kept as a
   config file the user can update, never hard-coded as fact.
5. MCP and tool trimming: load only the tools a task needs, with a measured
   count before and after.
6. Depth and token caps for subagent loops, plus a runaway-loop detector.
7. Cache-aware session resume and a per-session cost receipt log.
