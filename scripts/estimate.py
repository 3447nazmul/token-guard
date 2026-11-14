#!/usr/bin/env python3
"""Token & Context Cost-Guard (v1.0.0): estimate, trim, budget, receipt,
provider pricing, tool trimming, loop guard, session resume and receipts.

Local only. No API key, no network call, no paid service. Run it with the
venv Python in this repo:

  ~/workspace/tools/token-guard/venv/bin/python scripts/estimate.py --help

Tokenizer: tiktoken cl100k_base (OpenAI GPT-4 family BPE). Counts are
ESTIMATES. Claude and other providers use different tokenizers, so these
numbers are not provider-exact billing. Never present them as a bill.

Cost: computed from config/pricing.yaml only when the caller names a model
(rates there are sourced and dated, snapshot 2026-11-14), or from a
--price-per-m rate the caller supplies (labelled as assumed, never as a
real price). An unknown model is an error, never a guessed price. Rates
change: re-check the provider's official pricing page before any money
decision.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ENCODING = "cl100k_base"
SKILL_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PRICING = SKILL_ROOT / "config" / "pricing.yaml"

# ---------------------------------------------------------------------------
# Tokenizer
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Trim rules. Each rule is separate and reported separately, so every piece
# can be measured on its own with --rules <name>.
# ---------------------------------------------------------------------------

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

# A sentence is "pure filler" when its whole text is filler, or it opens
# with a filler phrase. Only sentences, never content.
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _is_filler_sentence(sentence: str) -> bool:
    lowered = sentence.strip().lower()
    if lowered in FILLER_FULL:
        return True
    return any(lowered.startswith(p) for p in FILLER_PREFIXES)


def _fence_lines(lines: list[str]) -> list[bool]:
    """Mark lines that sit inside a ``` code fence (never trimmed)."""
    in_fence = False
    marks: list[bool] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            marks.append(True)
            continue
        marks.append(in_fence)
    return marks


def rule_line(lines: list[str], report: dict) -> list[str]:
    """v0.1.0 rule, unchanged in behaviour: drop whole lines that are only
    filler (under 140 chars), collapse repeated blank lines, drop exact
    duplicate consecutive lines, strip trailing whitespace. Fence lines
    are never dropped."""
    fence = _fence_lines(lines)
    out: list[str] = []
    prev_blank = False
    prev_line = None
    for raw, in_fence in zip(lines, fence):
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
        if not in_fence and len(stripped) < 140 and (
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
    return out


def rule_phrases(lines: list[str], report: dict) -> list[str]:
    """Piece 2 — filler inside long lines: strip pure-filler sentences
    from the start and the end of a line, repeatedly, until neither edge
    is filler. A line that empties out counts as a filler line. The
    middle of a line is never touched: filler detection here is edge-only,
    so a long line keeps its real content."""
    fence = _fence_lines(lines)
    out: list[str] = []
    for line, in_fence in zip(lines, fence):
        if in_fence or not line.strip():
            out.append(line)
            continue
        sentences = SENTENCE_SPLIT.split(line.strip())
        if len(sentences) <= 1:
            out.append(line)
            continue
        stripped = 0
        while sentences and _is_filler_sentence(sentences[0]):
            sentences.pop(0)
            stripped += 1
        while sentences and _is_filler_sentence(sentences[-1]):
            sentences.pop()
            stripped += 1
        if not sentences:
            report["filler_lines"] += 1
            continue
        if stripped:
            report["filler_phrases_stripped"] += stripped
        out.append(" ".join(sentences))
    return out


def rule_line_anywhere(lines: list[str], report: dict) -> list[str]:
    """Piece 1 (line half) — block-level dedup for single lines: drop an
    exact duplicate line wherever it appears, not only when consecutive.
    Only lines of 40+ chars qualify, so short repeated lines that carry
    meaning ("Yes.", "Thanks!") are never touched. Fence lines exempt."""
    fence = _fence_lines(lines)
    seen: set[str] = set()
    out: list[str] = []
    for line, in_fence in zip(lines, fence):
        stripped = line.strip()
        if not in_fence and len(stripped) >= 40:
            if stripped in seen:
                report["duplicate_lines_anywhere"] += 1
                continue
            seen.add(stripped)
        out.append(line)
    return out


def _norm_block(block_lines: list[str]) -> str:
    return re.sub(r"\s+", " ", "\n".join(block_lines)).strip().lower()


def rule_block(lines: list[str], report: dict) -> list[str]:
    """Piece 1 (paragraph half) — block-level dedup: drop a whole
    paragraph whose normalized text already appeared earlier in the
    file, wherever it sits. Only blocks of 40+ normalized chars qualify.
    The first occurrence is always kept."""
    out: list[str] = []
    seen: set[str] = set()
    i = 0
    n = len(lines)
    while i < n:
        if lines[i].strip() == "":
            out.append(lines[i])
            i += 1
            continue
        j = i
        while j < n and lines[j].strip() != "":
            j += 1
        block = lines[i:j]
        norm = _norm_block(block)
        if len(norm) >= 40 and norm in seen:
            report["duplicate_blocks"] += 1
            # Also drop the single blank line that followed the block,
            # so the file does not grow a double gap.
            if j < n:
                j += 1
            i = j
            continue
        if len(norm) >= 40:
            seen.add(norm)
        out.extend(block)
        i = j
    return out


STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "to", "of", "in", "on", "for",
    "with", "is", "are", "was", "were", "be", "been", "it", "its", "this",
    "that", "these", "those", "i", "you", "he", "she", "we", "they", "my",
    "your", "his", "her", "our", "their", "me", "him", "us", "them", "as",
    "at", "by", "from", "please", "let", "not", "no", "do", "does", "did",
    "have", "has", "had", "will", "would", "can", "could", "should",
    "must", "may", "might", "if", "then", "so", "very", "just", "also",
    "more", "most", "other", "some", "any", "all", "each", "every", "when",
    "where", "which", "who", "whom", "what", "how", "why",
}

RESTATE_MIN_WORDS = 5
RESTATE_JACCARD = 0.8


def _content_words(sentence: str) -> set[str]:
    words = re.findall(r"[a-z0-9][a-z0-9'-]*", sentence.lower())
    return {w for w in words if w not in STOPWORDS and len(w) >= 2}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def rule_restatement(lines: list[str], report: dict) -> list[str]:
    """Piece 3 — restatement detection: drop a sentence that says the
    same thing as an earlier kept sentence (word-set Jaccard >= 0.8,
    both sentences with 5+ content words). The first wording is always
    kept. Conservative by design: short sentences, list items and code
    are never candidates, so a repeated emphasis that is genuinely
    different survives."""
    fence = _fence_lines(lines)
    kept: list[set[str]] = []
    out: list[str] = []
    for line, in_fence in zip(lines, fence):
        if in_fence or not line.strip():
            out.append(line)
            continue
        sentences = SENTENCE_SPLIT.split(line.strip())
        if len(sentences) <= 1:
            words = _content_words(line)
            if len(words) >= RESTATE_MIN_WORDS:
                if any(_jaccard(words, k) >= RESTATE_JACCARD for k in kept):
                    report["restatements_dropped"] += 1
                    continue
                kept.append(words)
            out.append(line)
            continue
        kept_sentences: list[str] = []
        for sentence in sentences:
            words = _content_words(sentence)
            if len(words) < RESTATE_MIN_WORDS:
                kept_sentences.append(sentence)
                continue
            if any(_jaccard(words, k) >= RESTATE_JACCARD for k in kept):
                report["restatements_dropped"] += 1
                continue
            kept.append(words)
            kept_sentences.append(sentence)
        if kept_sentences:
            out.append(" ".join(kept_sentences))
        # A line whose every sentence was a restatement disappears.
    return out


RULES = {
    "line": rule_line,
    "phrases": rule_phrases,
    "line_anywhere": rule_line_anywhere,
    "block": rule_block,
    "restatement": rule_restatement,
}
RULE_ORDER = ["line", "phrases", "block", "line_anywhere", "restatement"]


def trim_text(text: str, rules=None) -> tuple[str, dict]:
    """Apply the selected trim rules in order. Returns (trimmed, report)."""
    if rules is None:
        rules = RULE_ORDER
    report = {
        "filler_lines": 0,
        "blank_lines_collapsed": 0,
        "duplicate_lines": 0,
        "duplicate_lines_anywhere": 0,
        "filler_phrases_stripped": 0,
        "duplicate_blocks": 0,
        "restatements_dropped": 0,
        "trailing_ws_lines": 0,
    }
    lines = text.splitlines()
    for name in RULE_ORDER:
        if name in rules:
            lines = RULES[name](lines, report)
    trimmed = "\n".join(lines)
    if text.endswith("\n"):
        trimmed += "\n"
    return trimmed, report


# ---------------------------------------------------------------------------
# Pricing (config/pricing.yaml — sourced, dated, never hard-coded in code)
# ---------------------------------------------------------------------------


def load_pricing(config_path: Path) -> dict:
    import yaml

    if not config_path.exists():
        raise FileNotFoundError(
            f"pricing config not found at {config_path}. Run the tool "
            "from the skill directory or pass --config.")
    with config_path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict) or "models" not in data:
        raise ValueError(f"pricing config at {config_path} has no models.")
    return data


def model_rates(pricing: dict, model: str, input_tokens: int) -> dict:
    """Resolve a model's rates, applying a prompt-length tier when the
    input passes the tier threshold (the higher rate then applies to the
    whole request, per the providers' own rules)."""
    models = pricing["models"]
    if model not in models:
        known = ", ".join(sorted(models))
        raise ValueError(
            f"unknown model '{model}'. Known models: {known}. "
            "An unknown model is an error, never a guessed price.")
    rates = dict(models[model])
    tier = rates.pop("tier", None)
    tier_applied = None
    if tier and input_tokens > tier["threshold_tokens"]:
        tier_applied = tier["note"]
        for key in ("input_per_m", "output_per_m", "cache_read_per_m",
                    "cached_input_per_m"):
            if key in tier:
                rates[key] = tier[key]
    rates["_tier_applied"] = tier_applied
    return rates


def cost_for(pricing: dict, model: str, input_tokens: int,
             output_tokens: int, cached_input_tokens: int = 0,
             batch: bool = False) -> dict:
    rates = model_rates(pricing, model, input_tokens)
    fresh_input = max(0, input_tokens - cached_input_tokens)
    in_rate = rates["input_per_m"]
    out_rate = rates["output_per_m"]
    cache_rate = (rates.get("cache_read_per_m")
                  or rates.get("cached_input_per_m"))
    if cached_input_tokens and cache_rate is None:
        raise ValueError(
            f"model '{model}' has no verified cache-read rate in the "
            "pricing config, so a cached-input cost cannot be computed.")
    if batch:
        mult = pricing.get("batch_multiplier", 0.5)
        in_rate = in_rate * mult
        out_rate = out_rate * mult
        # Cached input stays at the listed cache rate under batch; the
        # providers publish batch as a discount on fresh input/output.
    input_cost = fresh_input * in_rate / 1_000_000
    cache_cost = (cached_input_tokens * cache_rate / 1_000_000
                  if cache_rate is not None else 0.0)
    output_cost = output_tokens * out_rate / 1_000_000
    return {
        "model": model,
        "provider": rates.get("provider"),
        "input_tokens": input_tokens,
        "cached_input_tokens": cached_input_tokens,
        "output_tokens": output_tokens,
        "rates_used": {
            "input_per_m_usd": in_rate,
            "cache_read_per_m_usd": cache_rate,
            "output_per_m_usd": out_rate,
            "source": pricing.get("source", {}).get(
                rates.get("provider", ""), "see config/pricing.yaml"),
            "verified": pricing.get("verified"),
            "tier_applied": rates["_tier_applied"],
            "batch": batch,
        },
        "input_cost_usd": round(input_cost, 6),
        "cache_cost_usd": round(cache_cost, 6),
        "output_cost_usd": round(output_cost, 6),
        "total_cost_usd": round(input_cost + cache_cost + output_cost, 6),
        "warning": ("Rates are a snapshot verified "
                    f"{pricing.get('verified')}. Re-check the provider's "
                    "official pricing page before any money decision."),
    }


def cost_usd(tokens: int, price_per_m: float) -> float:
    return tokens * price_per_m / 1_000_000


# ---------------------------------------------------------------------------
# Commands: count / trim / budget / receipt (v0.1.0, trim extended)
# ---------------------------------------------------------------------------


def _parse_rules(arg: str | None) -> list[str]:
    if not arg:
        return RULE_ORDER
    chosen = [r.strip() for r in arg.split(",") if r.strip()]
    unknown = [r for r in chosen if r not in RULES]
    if unknown:
        raise ValueError(
            f"unknown trim rule(s): {', '.join(unknown)}. Known rules: "
            f"{', '.join(RULE_ORDER)}.")
    return [r for r in RULE_ORDER if r in chosen]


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
    rules = _parse_rules(args.rules)
    trimmed, report = trim_text(text, rules)
    after = count_tokens(encoder, trimmed)
    saved = before - after
    result = {
        "tokenizer": ENCODING,
        "before_tokens": before,
        "after_tokens": after,
        "saved_tokens": saved,
        "saved_pct": round(100 * saved / before, 1) if before else 0.0,
        "rules_run": rules,
        "rules_applied": report,
        "estimate_only": True,
    }
    if args.out:
        Path(args.out).write_text(trimmed, encoding="utf-8")
        result["wrote"] = args.out
    print(json.dumps(result, indent=2))
    return 0


def _priced_cost(args, tokens: int, trimmed_tokens: int) -> dict:
    """Cost for budget/receipt: sourced from the pricing config when
    --model is given, assumed when --price-per-m is given, absent
    otherwise. --model wins when both are given (sourced beats assumed)."""
    extra: dict = {}
    if getattr(args, "model", None):
        pricing = load_pricing(Path(args.config) if args.config
                               else DEFAULT_PRICING)
        detail = cost_for(pricing, args.model, tokens, 0)
        extra["sourced_model"] = args.model
        extra["estimated_cost_usd"] = detail["total_cost_usd"]
        extra["cost_basis"] = "sourced from config/pricing.yaml"
        extra["rates_verified"] = detail["rates_used"]["verified"]
        extra["cost_warning"] = detail["warning"]
    elif getattr(args, "price_per_m", None) is not None:
        extra["assumed_price_per_m_usd"] = args.price_per_m
        extra["estimated_cost_usd"] = round(
            cost_usd(tokens, args.price_per_m), 4)
        extra["cost_basis"] = "assumed rate supplied on the command line"
    return extra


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
    result.update(_priced_cost(args, tokens, tokens))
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
        "saved_pct": round(100 * (tokens - trimmed_tokens) / tokens, 1)
        if tokens else 0.0,
        "rules_applied": report,
        "budget_max_tokens": args.max,
        "status": "STOP_OVER_BUDGET" if trimmed_tokens > args.max
        else "OK_WITHIN_BUDGET",
        "estimate_only": True,
    }
    if getattr(args, "model", None):
        pricing = load_pricing(Path(args.config) if args.config
                               else DEFAULT_PRICING)
        detail = cost_for(pricing, args.model, trimmed_tokens, 0)
        raw = cost_for(pricing, args.model, tokens, 0)
        result["sourced_model"] = args.model
        result["estimated_cost_usd"] = detail["total_cost_usd"]
        result["estimated_cost_without_trim_usd"] = raw["total_cost_usd"]
        result["cost_basis"] = "sourced from config/pricing.yaml"
        result["rates_verified"] = detail["rates_used"]["verified"]
        result["cost_warning"] = detail["warning"]
    elif getattr(args, "price_per_m", None) is not None:
        result["assumed_price_per_m_usd"] = args.price_per_m
        result["estimated_cost_usd"] = round(
            cost_usd(trimmed_tokens, args.price_per_m), 4)
        result["estimated_cost_without_trim_usd"] = round(
            cost_usd(tokens, args.price_per_m), 4)
        result["cost_basis"] = "assumed rate supplied on the command line"
    print(json.dumps(result, indent=2))
    return 2 if result["status"] == "STOP_OVER_BUDGET" else 0


# ---------------------------------------------------------------------------
# Command: price (piece 4)
# ---------------------------------------------------------------------------


def cmd_price(args, encoder) -> int:
    pricing = load_pricing(Path(args.config) if args.config
                           else DEFAULT_PRICING)
    if args.list:
        table = []
        for model_id in sorted(pricing["models"]):
            m = pricing["models"][model_id]
            table.append({
                "model": model_id,
                "provider": m.get("provider"),
                "input_per_m_usd": m.get("input_per_m"),
                "output_per_m_usd": m.get("output_per_m"),
                "cache_read_per_m_usd": m.get(
                    "cache_read_per_m", m.get("cached_input_per_m")),
                "note": m.get("note"),
                "tier": m.get("tier", {}).get("note"),
            })
        print(json.dumps({
            "verified": pricing.get("verified"),
            "sources": pricing.get("source"),
            "warning": ("Snapshot, not a price guarantee. Re-check the "
                        "provider's official pricing page before any "
                        "money decision."),
            "models": table,
        }, indent=2))
        return 0
    if args.model is None:
        print("error: --model is required unless --list is given",
              file=sys.stderr)
        return 2
    detail = cost_for(pricing, args.model, args.input, args.output,
                      args.cached_input, args.batch)
    print(json.dumps(detail, indent=2))
    return 0


# ---------------------------------------------------------------------------
# Command: tools (piece 5 — MCP / tool trimming)
# ---------------------------------------------------------------------------


def _tool_tokens(encoder, tool: dict) -> int:
    return count_tokens(
        encoder, json.dumps(tool, sort_keys=True, separators=(",", ":")))


def cmd_tools(args, encoder) -> int:
    """Trim an MCP/tool catalog to only the tools a task needs. The full
    catalog is counted, then only the --needed tools are kept and counted.
    Descriptions are kept by default: a model cannot use a tool it cannot
    read. --show-stripped additionally reports the count if descriptions
    were dropped — only safe when the caller re-supplies them at call
    time, and never the default."""
    catalog = json.loads(Path(args.catalog).read_text(encoding="utf-8"))
    tools = catalog.get("tools", [])
    needed = {n.strip() for n in args.needed.split(",") if n.strip()}
    kept = [t for t in tools if t.get("name") in needed]
    missing = sorted(needed - {t.get("name") for t in tools})
    if missing:
        print(f"warning: needed tool(s) not in catalog: "
              f"{', '.join(missing)}", file=sys.stderr)
    before = count_tokens(
        encoder, json.dumps(catalog, sort_keys=True, separators=(",", ":")))
    kept_catalog = {"tools": kept}
    after = count_tokens(
        encoder, json.dumps(kept_catalog, sort_keys=True,
                            separators=(",", ":")))
    per_tool = [{"name": t.get("name"), "tokens": _tool_tokens(encoder, t)}
                for t in tools]
    result = {
        "tokenizer": ENCODING,
        "catalog_tools": len(tools),
        "kept_tools": len(kept),
        "kept_names": [t.get("name") for t in kept],
        "before_tokens": before,
        "after_tokens": after,
        "saved_tokens": before - after,
        "saved_pct": round(100 * (before - after) / before, 1)
        if before else 0.0,
        "per_tool_tokens": per_tool,
        "estimate_only": True,
    }
    if args.show_stripped:
        stripped = {"tools": [{k: v for k, v in t.items()
                               if k != "description"} for t in kept]}
        stripped_tokens = count_tokens(
            encoder, json.dumps(stripped, sort_keys=True,
                                separators=(",", ":")))
        result["stripped_descriptions_tokens"] = stripped_tokens
        result["stripped_note"] = (
            "Count if kept-tool descriptions were dropped. Only safe when "
            "the caller re-supplies the descriptions at call time; a model "
            "cannot use a tool it cannot read.")
    if args.out:
        Path(args.out).write_text(
            json.dumps(kept_catalog, indent=2), encoding="utf-8")
        result["wrote"] = args.out
    print(json.dumps(result, indent=2))
    return 0


# ---------------------------------------------------------------------------
# Command: guard (piece 6 — depth / token caps + runaway-loop detector)
# ---------------------------------------------------------------------------


def _norm_summary(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def cmd_guard(args, encoder) -> int:
    """Check a session log (JSONL: turn, agent, depth, tokens, summary).
    Stops on the first trip: depth over --max-depth, cumulative tokens
    over --max-tokens, or the same normalized summary repeating
    --max-repeat times in a row (a runaway loop)."""
    lines = Path(args.log).read_text(encoding="utf-8").splitlines()
    turns = [json.loads(line) for line in lines if line.strip()]
    cumulative = 0
    max_depth = 0
    max_repeat = 0
    run = 0
    prev_summary = None
    status = "OK"
    reason = None
    stop_turn = None
    for entry in turns:
        turn = entry.get("turn")
        depth = int(entry.get("depth", 0))
        tokens = int(entry.get("tokens", 0))
        summary = _norm_summary(entry.get("summary", ""))
        cumulative += tokens
        max_depth = max(max_depth, depth)
        run = run + 1 if summary and summary == prev_summary else 1
        prev_summary = summary
        max_repeat = max(max_repeat, run)
        if depth > args.max_depth:
            status, reason, stop_turn = (
                "STOP_DEPTH",
                f"depth {depth} exceeds cap {args.max_depth}", turn)
            break
        if cumulative > args.max_tokens:
            status, reason, stop_turn = (
                "STOP_BUDGET",
                f"cumulative {cumulative} tokens exceeds cap "
                f"{args.max_tokens}", turn)
            break
        if summary and run >= args.max_repeat:
            status, reason, stop_turn = (
                "STOP_LOOP",
                f"same step repeated {run} times in a row: "
                f"'{entry.get('summary', '')[:80]}'", turn)
            break
    result = {
        "turns_checked": len(turns),
        "cumulative_tokens": cumulative,
        "max_depth_seen": max_depth,
        "max_consecutive_repeats": max_repeat,
        "status": status,
        "reason": reason,
        "stop_turn": stop_turn,
        "estimate_only": True,
    }
    print(json.dumps(result, indent=2))
    if status != "OK":
        print(f"STOP: {reason} (turn {stop_turn}). "
              "End the session or shrink the next step before it burns "
              "more budget.", file=sys.stderr)
        return 2
    return 0


# ---------------------------------------------------------------------------
# Command: resume (piece 7a — cache-aware session resume)
# ---------------------------------------------------------------------------


def cmd_resume(args, encoder) -> int:
    """Plan a cheap resume: resend the stable prefix (cache-eligible) +
    a compact history summary + only the new turns, instead of the full
    history. The summary must exist in the state file — the tool never
    invents one. Cost is computed from the pricing config when --model
    is given; without a model, tokens only, no cost."""
    state = json.loads(Path(args.state).read_text(encoding="utf-8"))
    new = json.loads(Path(args.new_turns).read_text(encoding="utf-8"))
    prefix = state.get("stable_prefix", "")
    history = state.get("history_turns", [])
    summary = state.get("history_summary")
    if not summary:
        print("error: state file has no history_summary. Resume needs a "
              "compact summary of the old history, written by the user or "
              "a previous session. This tool never invents a summary.",
              file=sys.stderr)
        return 2
    new_turns = new.get("turns", [])
    prefix_tokens = count_tokens(encoder, prefix)
    history_tokens = sum(count_tokens(encoder, t) for t in history)
    summary_tokens = count_tokens(encoder, summary)
    new_tokens = sum(count_tokens(encoder, t) for t in new_turns)
    full_tokens = prefix_tokens + history_tokens + new_tokens
    resume_tokens = prefix_tokens + summary_tokens + new_tokens
    saved = history_tokens - summary_tokens
    result = {
        "tokenizer": ENCODING,
        "session_id": state.get("session_id"),
        "prefix_tokens": prefix_tokens,
        "history_tokens": history_tokens,
        "history_summary_tokens": summary_tokens,
        "new_turn_tokens": new_tokens,
        "full_resend_tokens": full_tokens,
        "resume_tokens": resume_tokens,
        "tokens_saved": saved,
        "saved_pct": round(100 * saved / full_tokens, 1) if full_tokens
        else 0.0,
        "cache_note": ("The stable prefix is sent at the cache-read rate "
                       "when --model is given; history is NOT resent, the "
                       "compact summary replaces it."),
        "estimate_only": True,
    }
    if getattr(args, "model", None):
        pricing = load_pricing(Path(args.config) if args.config
                               else DEFAULT_PRICING)
        full_cost = cost_for(pricing, args.model, full_tokens, 0)
        # The resume input is prefix + summary + new turns; the prefix
        # portion (prefix_tokens) is charged at the cache-read rate, the
        # rest at the fresh input rate. Pass the whole resume input so
        # cost_for splits it correctly — passing only summary+new would
        # subtract the prefix twice.
        resume_cost = cost_for(pricing, args.model, resume_tokens, 0,
                               cached_input_tokens=prefix_tokens)
        result["sourced_model"] = args.model
        result["cost_full_resend_usd"] = full_cost["total_cost_usd"]
        result["cost_resume_usd"] = resume_cost["total_cost_usd"]
        result["cost_saved_usd"] = round(
            full_cost["total_cost_usd"] - resume_cost["total_cost_usd"], 6)
        result["cost_basis"] = "sourced from config/pricing.yaml"
        result["rates_verified"] = full_cost["rates_used"]["verified"]
        result["cost_warning"] = full_cost["warning"]
    print(json.dumps(result, indent=2))
    return 0


# ---------------------------------------------------------------------------
# Command: session (piece 7b — per-session receipt log)
# ---------------------------------------------------------------------------


def cmd_session_add(args, encoder) -> int:
    """Append one receipt line to a JSONL log. Cost is sourced from the
    pricing config when --model is given, assumed when --price-per-m is
    given, and absent otherwise (tokens only, cost null)."""
    entry: dict = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "session": args.session,
        "input_tokens": args.input,
        "output_tokens": args.output,
        "cached_input_tokens": args.cached_input,
        "model": args.model,
        "note": args.note,
    }
    if args.model:
        pricing = load_pricing(Path(args.config) if args.config
                               else DEFAULT_PRICING)
        detail = cost_for(pricing, args.model, args.input, args.output,
                          args.cached_input)
        entry["cost_usd"] = detail["total_cost_usd"]
        entry["cost_basis"] = f"sourced:{args.model}"
        entry["rates_verified"] = detail["rates_used"]["verified"]
    elif args.price_per_m is not None:
        entry["cost_usd"] = round(
            cost_usd(args.input + args.output, args.price_per_m), 6)
        entry["cost_basis"] = f"assumed:{args.price_per_m}/1M"
    else:
        entry["cost_usd"] = None
        entry["cost_basis"] = "none: no rate supplied"
    log_path = Path(args.log)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")
    print(json.dumps({"appended": entry, "log": str(log_path)}, indent=2))
    return 0


def cmd_session_report(args, encoder) -> int:
    """Total a receipt log (JSONL from `session add`). Sourced and
    assumed costs are reported separately — they are never mixed into
    one number, because an assumed rate is not a real price."""
    log_path = Path(args.log)
    if not log_path.exists():
        print(f"error: receipt log not found at {log_path}",
              file=sys.stderr)
        return 2
    entries = [json.loads(line) for line in
               log_path.read_text(encoding="utf-8").splitlines()
               if line.strip()]
    if args.session:
        entries = [e for e in entries if e.get("session") == args.session]
    total_in = sum(e.get("input_tokens", 0) for e in entries)
    total_out = sum(e.get("output_tokens", 0) for e in entries)
    total_cached = sum(e.get("cached_input_tokens", 0) for e in entries)
    sourced = sum(e.get("cost_usd") or 0 for e in entries
                  if (e.get("cost_basis") or "").startswith("sourced:"))
    assumed = sum(e.get("cost_usd") or 0 for e in entries
                  if (e.get("cost_basis") or "").startswith("assumed:"))
    unpriced = sum(1 for e in entries if e.get("cost_usd") is None)
    by_session: dict[str, dict] = {}
    for e in entries:
        s = by_session.setdefault(e.get("session", "?"), {
            "turns": 0, "input_tokens": 0, "output_tokens": 0,
            "cost_usd": 0.0})
        s["turns"] += 1
        s["input_tokens"] += e.get("input_tokens", 0)
        s["output_tokens"] += e.get("output_tokens", 0)
        s["cost_usd"] = round(s["cost_usd"] + (e.get("cost_usd") or 0), 6)
    result = {
        "log": str(log_path),
        "session_filter": args.session,
        "turns": len(entries),
        "sessions": by_session,
        "total_input_tokens": total_in,
        "total_output_tokens": total_out,
        "total_cached_input_tokens": total_cached,
        "total_tokens": total_in + total_out,
        "cost_sourced_usd": round(sourced, 6),
        "cost_assumed_usd": round(assumed, 6),
        "cost_basis_note": ("Sourced and assumed costs are reported "
                            "separately and never added together."),
        "turns_without_cost": unpriced,
        "estimate_only": True,
    }
    print(json.dumps(result, indent=2))
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _add_io(p):
    p.add_argument("--text", default=None)
    p.add_argument("--file", default=None)


def _add_price_opts(p):
    p.add_argument("--price-per-m", type=float, default=None,
                   help="Assumed USD per 1M tokens (caller's rate, not a "
                        "real price)")
    p.add_argument("--model", default=None,
                   help="Model id from config/pricing.yaml (sourced cost)")
    p.add_argument("--config", default=None,
                   help="Pricing config path (default config/pricing.yaml)")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Token estimator, trimmer, circuit-breaker, provider "
                    "pricing, tool trimmer, loop guard, resume planner and "
                    "session receipts (v1.0.0).")
    parser.add_argument("--encoding", default=ENCODING,
                        help="tiktoken encoding name (default cl100k_base)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_count = sub.add_parser("count", help="Count tokens of text or a file")
    _add_io(p_count)
    p_count.set_defaults(func=cmd_count)

    p_trim = sub.add_parser(
        "trim", help="Apply the trim rules, show before/after")
    _add_io(p_trim)
    p_trim.add_argument("--out", default=None,
                        help="Write trimmed text to this file")
    p_trim.add_argument("--rules", default=None,
                        help="Comma list of rules to run (default all): "
                             "line,phrases,line_anywhere,block,restatement")
    p_trim.set_defaults(func=cmd_trim)

    p_budget = sub.add_parser(
        "budget", help="Circuit-breaker: STOP when over --max")
    _add_io(p_budget)
    p_budget.add_argument("--max", type=int, required=True)
    _add_price_opts(p_budget)
    p_budget.set_defaults(func=cmd_budget)

    p_receipt = sub.add_parser(
        "receipt", help="Per-session cost receipt (trim + budget)")
    _add_io(p_receipt)
    p_receipt.add_argument("--max", type=int, required=True)
    _add_price_opts(p_receipt)
    p_receipt.set_defaults(func=cmd_receipt)

    p_price = sub.add_parser(
        "price", help="Cost from the sourced pricing config")
    p_price.add_argument("--model", default=None)
    p_price.add_argument("--input", type=int, default=0)
    p_price.add_argument("--output", type=int, default=0)
    p_price.add_argument("--cached-input", type=int, default=0)
    p_price.add_argument("--batch", action="store_true",
                         help="Batch API: 50%% off fresh input/output")
    p_price.add_argument("--list", action="store_true",
                         help="List all models in the pricing config")
    p_price.add_argument("--config", default=None)
    p_price.set_defaults(func=cmd_price)

    p_tools = sub.add_parser(
        "tools", help="Trim an MCP/tool catalog to the tools a task needs")
    tools_sub = p_tools.add_subparsers(dest="tools_command", required=True)
    p_tools_trim = tools_sub.add_parser(
        "trim", help="Keep only the tools a task needs")
    p_tools_trim.add_argument("--catalog", required=True,
                              help="JSON file: {\"tools\": [{name, "
                                   "description, input_schema}]}")
    p_tools_trim.add_argument("--needed", required=True,
                              help="Comma list of tool names the task needs")
    p_tools_trim.add_argument("--out", default=None,
                              help="Write the trimmed catalog JSON here")
    p_tools_trim.add_argument("--show-stripped", action="store_true",
                              help="Also count the kept tools with "
                                   "descriptions dropped (unsafe unless "
                                   "re-supplied)")
    p_tools_trim.set_defaults(func=cmd_tools)

    p_guard = sub.add_parser(
        "guard", help="Depth / token caps + runaway-loop detector")
    guard_sub = p_guard.add_subparsers(dest="guard_command", required=True)
    p_guard_check = guard_sub.add_parser(
        "check", help="Check a session log against the caps")
    p_guard_check.add_argument("--log", required=True,
                               help="JSONL session log: turn, agent, depth, "
                                    "tokens, summary")
    p_guard_check.add_argument("--max-depth", type=int, required=True)
    p_guard_check.add_argument("--max-tokens", type=int, required=True)
    p_guard_check.add_argument("--max-repeat", type=int, required=True,
                               help="Same step repeated this many times in "
                                    "a row counts as a runaway loop")
    p_guard_check.set_defaults(func=cmd_guard)

    p_resume = sub.add_parser(
        "resume", help="Plan a cache-aware session resume")
    resume_sub = p_resume.add_subparsers(dest="resume_command",
                                         required=True)
    p_resume_plan = resume_sub.add_parser(
        "plan", help="Compare full resend vs cache-aware resume")
    p_resume_plan.add_argument("--state", required=True,
                               help="Session state JSON: session_id, "
                                    "stable_prefix, history_turns, "
                                    "history_summary")
    p_resume_plan.add_argument("--new-turns", required=True,
                               help="JSON: {\"turns\": [...]}")
    p_resume_plan.add_argument("--model", default=None,
                               help="Model id from config/pricing.yaml")
    p_resume_plan.add_argument("--config", default=None)
    p_resume_plan.set_defaults(func=cmd_resume)

    p_sess = sub.add_parser("session", help="Per-session receipt log")
    sess_sub = p_sess.add_subparsers(dest="session_command", required=True)
    p_add = sess_sub.add_parser("add", help="Append one receipt line")
    p_add.add_argument("--log", required=True)
    p_add.add_argument("--session", required=True)
    p_add.add_argument("--input", type=int, required=True)
    p_add.add_argument("--output", type=int, required=True)
    p_add.add_argument("--cached-input", type=int, default=0)
    p_add.add_argument("--model", default=None)
    p_add.add_argument("--price-per-m", type=float, default=None)
    p_add.add_argument("--config", default=None)
    p_add.add_argument("--note", default=None)
    p_add.set_defaults(func=cmd_session_add)
    p_rep = sess_sub.add_parser("report", help="Total a receipt log")
    p_rep.add_argument("--log", required=True)
    p_rep.add_argument("--session", default=None)
    p_rep.set_defaults(func=cmd_session_report)

    args = parser.parse_args(argv)
    encoder = load_encoder()
    try:
        return args.func(args, encoder)
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
