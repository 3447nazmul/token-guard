#!/usr/bin/env python3
"""Token & Context Cost-Guard (sample): estimate, trim, budget, receipt.

Counts tokens with a local BPE tokenizer only. No API key, no network call,
no paid service. Run it with the venv Python in this repo:

  ~/workspace/tools/token-guard/venv/bin/python scripts/estimate.py --help

Tokenizer: tiktoken cl100k_base (OpenAI GPT-4 family BPE). Counts are
ESTIMATES. Claude and other providers use different tokenizers, so these
numbers are not provider-exact billing. Never present them as a bill.

Cost: only computed when the caller supplies --price-per-m (dollars per
million tokens). That rate is the caller's assumption, not a real price.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ENCODING = "cl100k_base"


def load_encoder():
    import tiktoken

    return tiktoken.get_encoding(ENCODING)


def count_tokens(encoder, text: str) -> int:
    return len(encoder.encode(text))


def read_input(args) -> str:
    if args.file:
        return Path(args.file).read_text(encoding="utf-8")
    if args.text is not None:
        return args.text
    return sys.stdin.read()


# One deterministic trimming rule (sample): drop whole lines that carry no
# information of their own, collapse repeated blank lines, drop exact
# duplicate consecutive lines, strip trailing whitespace. A line is dropped
# only when the whole line is filler, never when it holds content.
FILLER_PREFIXES = (
    "i hope this helps",
    "hope this helps",
    "let me know if",
    "feel free to ask",
    "feel free to reach out",
    "happy to help",
    "i'd be happy to help",
    "i would be happy to help",
    "great question",
    "certainly!",
    "of course!",
    "sure! here",
    "here is a quick",
    "in conclusion,",
    "to summarize,",
    "as an ai language model",
    "as an ai,",
    "thanks for reading",
    "please let me know",
    "do not hesitate to",
    "if you have any questions",
)

FILLER_FULL = (
    "let me know.",
    "hope that helps!",
    "hope this helps!",
    "thanks!",
    "thank you!",
)


def trim_text(text: str) -> tuple[str, dict]:
    """Apply the sample trimming rule. Returns (trimmed text, report)."""
    report = {"filler_lines": 0, "blank_lines_collapsed": 0,
              "duplicate_lines": 0, "trailing_ws_lines": 0}
    out: list[str] = []
    prev_blank = False
    prev_line = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if line != raw:
            report["trailing_ws_lines"] += 1
        stripped = line.strip()
        lowered = stripped.lower()
        if not stripped:
            if prev_blank:
                report["blank_lines_collapsed"] += 1
                continue
            prev_blank = True
            prev_line = None
            out.append("")
            continue
        prev_blank = False
        if len(stripped) < 140 and (
            lowered in FILLER_FULL
            or any(lowered.startswith(p) for p in FILLER_PREFIXES)
        ):
            report["filler_lines"] += 1
            continue
        if prev_line is not None and line == prev_line:
            report["duplicate_lines"] += 1
            continue
        prev_line = line
        out.append(line)
    trimmed = "\n".join(out)
    if text.endswith("\n"):
        trimmed += "\n"
    return trimmed, report


def cost_usd(tokens: int, price_per_m: float) -> float:
    return tokens * price_per_m / 1_000_000


def cmd_count(args, encoder) -> int:
    text = read_input(args)
    tokens = count_tokens(encoder, text)
    result = {
        "tokenizer": ENCODING,
        "tokens": tokens,
        "chars": len(text),
        "words": len(text.split()),
        "estimate_only": True,
    }
    print(json.dumps(result, indent=2))
    return 0


def cmd_trim(args, encoder) -> int:
    text = read_input(args)
    before = count_tokens(encoder, text)
    trimmed, report = trim_text(text)
    after = count_tokens(encoder, trimmed)
    saved = before - after
    result = {
        "tokenizer": ENCODING,
        "before_tokens": before,
        "after_tokens": after,
        "saved_tokens": saved,
        "saved_pct": round(100 * saved / before, 1) if before else 0.0,
        "rules_applied": report,
        "estimate_only": True,
    }
    if args.out:
        Path(args.out).write_text(trimmed, encoding="utf-8")
        result["wrote"] = args.out
    print(json.dumps(result, indent=2))
    return 0


def cmd_budget(args, encoder) -> int:
    """Circuit-breaker: exit 2 and print STOP when over budget."""
    text = read_input(args)
    tokens = count_tokens(encoder, text)
    over = tokens > args.max
    result = {
        "tokenizer": ENCODING,
        "tokens": tokens,
        "budget_max_tokens": args.max,
        "status": "STOP_OVER_BUDGET" if over else "OK_WITHIN_BUDGET",
        "estimate_only": True,
    }
    if args.price_per_m is not None:
        result["assumed_price_per_m_usd"] = args.price_per_m
        result["estimated_cost_usd"] = round(cost_usd(tokens, args.price_per_m), 4)
    print(json.dumps(result, indent=2))
    if over:
        print(f"STOP: {tokens} tokens exceeds budget of {args.max}. "
              "Trim context or split the task before sending.",
              file=sys.stderr)
        return 2
    return 0


def cmd_receipt(args, encoder) -> int:
    text = read_input(args)
    tokens = count_tokens(encoder, text)
    trimmed, report = trim_text(text)
    trimmed_tokens = count_tokens(encoder, trimmed)
    result = {
        "tokenizer": ENCODING,
        "input_tokens": tokens,
        "after_trim_tokens": trimmed_tokens,
        "saved_tokens": tokens - trimmed_tokens,
        "saved_pct": round(100 * (tokens - trimmed_tokens) / tokens, 1) if tokens else 0.0,
        "budget_max_tokens": args.max,
        "status": "STOP_OVER_BUDGET" if trimmed_tokens > args.max else "OK_WITHIN_BUDGET",
        "estimate_only": True,
    }
    if args.price_per_m is not None:
        result["assumed_price_per_m_usd"] = args.price_per_m
        result["estimated_cost_usd"] = round(cost_usd(trimmed_tokens, args.price_per_m), 4)
        result["estimated_cost_without_trim_usd"] = round(cost_usd(tokens, args.price_per_m), 4)
    print(json.dumps(result, indent=2))
    return 2 if result["status"] == "STOP_OVER_BUDGET" else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Token estimator, trimmer and circuit-breaker (sample).")
    parser.add_argument("--encoding", default=ENCODING,
                        help="tiktoken encoding name (default cl100k_base)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_count = sub.add_parser("count", help="Count tokens of text or a file")
    p_count.add_argument("--text", default=None)
    p_count.add_argument("--file", default=None)
    p_count.set_defaults(func=cmd_count)

    p_trim = sub.add_parser("trim", help="Apply the sample trim rule, show before/after")
    p_trim.add_argument("--text", default=None)
    p_trim.add_argument("--file", default=None)
    p_trim.add_argument("--out", default=None, help="Write trimmed text to this file")
    p_trim.set_defaults(func=cmd_trim)

    p_budget = sub.add_parser("budget", help="Circuit-breaker: STOP when over --max")
    p_budget.add_argument("--text", default=None)
    p_budget.add_argument("--file", default=None)
    p_budget.add_argument("--max", type=int, required=True)
    p_budget.add_argument("--price-per-m", type=float, default=None,
                          help="Assumed USD per 1M tokens (caller's rate, not a real price)")
    p_budget.set_defaults(func=cmd_budget)

    p_receipt = sub.add_parser("receipt", help="Per-session cost receipt (trim + budget)")
    p_receipt.add_argument("--text", default=None)
    p_receipt.add_argument("--file", default=None)
    p_receipt.add_argument("--max", type=int, required=True)
    p_receipt.add_argument("--price-per-m", type=float, default=None,
                          help="Assumed USD per 1M tokens (caller's rate, not a real price)")
    p_receipt.set_defaults(func=cmd_receipt)

    args = parser.parse_args(argv)
    encoder = load_encoder()
    return args.func(args, encoder)


if __name__ == "__main__":
    raise SystemExit(main())
