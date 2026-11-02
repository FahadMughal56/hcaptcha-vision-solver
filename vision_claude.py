"""
Claude (Anthropic API) vision backend for the hCaptcha solver.

This is a drop-in alternative to the local Ollama model. It exposes a single
``chat(image_bytes, prompt)`` function that vision.py calls; the prompts and the
answer parsing (ANSWER:/POINT:/DRAG:) are shared, so the rest of the pipeline is
identical regardless of backend.

Authentication (no code change needed — the SDK resolves it for you):
  * Preferred: set ANTHROPIC_API_KEY to a pay-as-you-go key from
    https://console.anthropic.com  (testing costs cents).
  * Alternatively, an `ant auth login` subscription profile is picked up
    automatically. Note that driving an automated pipeline off a Claude Pro/Max
    subscription is a terms-of-service gray area with tight, shared rate limits,
    so a key is the supported choice.

Model / effort are set in config.py (CLAUDE_MODEL, CLAUDE_EFFORT).
"""
import config

# Imported lazily by vision.py only when VISION_BACKEND == "claude", so Ollama
# users don't need the SDK installed. If it's missing, fail with a clear hint.
try:
    import anthropic
except ImportError as e:  # pragma: no cover - environment guard
    raise ImportError(
        "The 'anthropic' package is required for VISION_BACKEND='claude'. "
        "Install it with:  pip install -U anthropic"
    ) from e


# Per-1M-token prices (USD) for cost estimation / the budget guard.
_PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}

# Running totals for this process (visibility + the spend ceiling).
_spend_usd = 0.0
_calls = 0


def _call_cost(usage, model: str) -> float:
    """Estimate the USD cost of one response from its token usage."""
    in_price, out_price = _PRICES.get(model, (4.00, 20.00))
    n_in = getattr(usage, "input_tokens", 0) or 0
    n_out = getattr(usage, "output_tokens", 0) or 0
    # Cached reads are ~10% of input price; count them if the SDK reports them.
    n_cache = getattr(usage, "cache_read_input_tokens", 0) or 0
    return (n_in * in_price + n_cache * in_price * 0.1 + n_out * out_price) / 1_000_000


def spend_summary() -> str:
    """Human-readable total spend so far this run."""
    return f"{_calls} Claude call(s), est. ${_spend_usd:.4f} spent"


_client = None


def _get_client():
    """Build (once) and return the Anthropic client.

    A bare Anthropic() resolves credentials in order: ANTHROPIC_API_KEY, then
    ANTHROPIC_AUTH_TOKEN, then an `ant auth login` profile.
    """
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


def _extract_text(response) -> str:
    """Concatenate the text blocks of a Messages API response."""
    parts = []
    for block in response.content:
        if getattr(block, "type", None) == "text":
            parts.append(block.text)
    return "".join(parts)


def chat(image_bytes: bytes, prompt: str, model: str | None = None) -> str:
    """
    Send one PNG image + prompt to Claude and return its text reply.

    `model` overrides config.CLAUDE_MODEL for this call (used to route harder
    challenge types to a stronger model).

    Returns "" on a refusal or an empty response, and "<error: ...>" on an API
    failure — both of which the caller treats as "no answer" and refreshes to a
    cleaner challenge, exactly like an Ollama timeout.
    """
    import base64

    global _spend_usd, _calls

    # Spend ceiling: refuse before spending once the cap is reached.
    budget = getattr(config, "CLAUDE_BUDGET_USD", 0) or 0
    if budget and _spend_usd >= budget:
        return (f"<error: budget ceiling ${budget:.2f} reached "
                f"({spend_summary()}) — raise config.CLAUDE_BUDGET_USD to continue>")

    model = model or config.CLAUDE_MODEL
    client = _get_client()
    b64 = base64.standard_b64encode(image_bytes).decode("ascii")

    content = [
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/png",
                "data": b64,
            },
        },
        {"type": "text", "text": prompt},
    ]

    # Adaptive thinking + effort help accuracy on hCaptcha's wavy distortion.
    # These params require a recent SDK/model; if an older SDK rejects a kwarg
    # we retry without the optional ones so the call still works.
    kwargs = dict(
        model=model,
        max_tokens=config.CLAUDE_MAX_TOKENS,
        messages=[{"role": "user", "content": content}],
    )
    optional = dict(
        thinking={"type": "adaptive"},
        output_config={"effort": config.CLAUDE_EFFORT},
    )

    try:
        try:
            response = client.messages.create(**kwargs, **optional)
        except TypeError:
            # Older SDK that doesn't know `thinking` / `output_config`.
            response = client.messages.create(**kwargs)
    except anthropic.AuthenticationError:
        return ("<error: authentication failed — set ANTHROPIC_API_KEY or run "
                "`ant auth login`>")
    except anthropic.RateLimitError:
        return "<error: rate limited>"
    except anthropic.APIStatusError as e:
        return f"<error: api status {e.status_code}>"
    except anthropic.APIConnectionError:
        return "<error: connection failed>"

    # Record spend for the budget guard + visibility.
    _calls += 1
    try:
        cost = _call_cost(response.usage, model)
        _spend_usd += cost
        print(f"[claude] {model} "
              f"in={response.usage.input_tokens} out={response.usage.output_tokens} "
              f"~${cost:.4f}  (run total: {spend_summary()})", flush=True)
    except Exception:
        pass

    if response.stop_reason == "refusal":
        return ""  # safety classifier declined — treat as no answer
    return _extract_text(response)


if __name__ == "__main__":
    # Smoke test:  python vision_claude.py <image_path> "<prompt>"
    import sys

    path = sys.argv[1]
    p = sys.argv[2] if len(sys.argv) > 2 else "Describe this image in one line."
    with open(path, "rb") as f:
        data = f.read()
    print(f"model: {config.CLAUDE_MODEL}  effort: {config.CLAUDE_EFFORT}")
    print(chat(data, p))
