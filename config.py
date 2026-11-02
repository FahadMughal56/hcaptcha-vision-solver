"""Central configuration for the hCaptcha solver."""
import os
from pathlib import Path


def _load_dotenv() -> None:
    """Load KEY=VALUE pairs from a local .env file into os.environ.

    Dependency-free (no python-dotenv needed). Lets you keep ANTHROPIC_API_KEY
    in a gitignored `.env` file instead of exporting it every shell. Existing
    environment variables always win, so an exported key is never overridden.
    """
    env_path = Path(__file__).resolve().parent / ".env"
    if not env_path.exists():
        return
    for raw in env_path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()

# --- Target ---
DEMO_URL = "https://accounts.hcaptcha.com/demo"
# hCaptcha host-language. The widget's language is driven by this `hl` JS API
# parameter (and the Accept-Language header), NOT by navigator.language — so
# pinning the browser locale alone isn't enough. The demo reads ?hl= from the
# URL and passes it through. Set to None to leave the widget on auto-detect.
HL = "en"

# --- Vision backend selection ---
# "ollama" = local qwen3-vl via Ollama (default, free, slower/less accurate).
# "claude" = Anthropic API (stronger vision; pennies to test). See README.
VISION_BACKEND = "claude"

# --- Claude (Anthropic API) vision ---
# Auth is resolved by the SDK with no code change: it uses ANTHROPIC_API_KEY if
# set, otherwise an `ant auth login` profile. A pay-as-you-go API key is the
# recommended, supported path (testing costs cents).
# Accuracy/cost ladder:  claude-haiku-5-5 < claude-sonnet-5-5 < claude-opus-5-5
# Default is Sonnet for ACCURACY (the project's priority). On the demo's current
# mix, Sonnet + high effort + a headful browser gave ~83% strict end-to-end pass
# at ~$0.027/trial. For a ~5x cheaper BUDGET run, set this to "claude-haiku-5-5"
# (~42% at ~$0.006/trial). See BENCHMARKS.md for the full ladder.
CLAUDE_MODEL = "claude-sonnet-5-5"
# Model-tiering: grids and point-clicks are easy, so Haiku handles them cheaply.
# The balance-scale DRAG puzzle needs physical reasoning + precise localization,
# where Haiku is unreliable — route it to a stronger model. (Haiku's drag source
# point jumps between runs; Sonnet/Opus are consistent.) Set to the same as
# CLAUDE_MODEL to disable tiering.
CLAUDE_MODEL_DRAG = "claude-sonnet-5-5"
# Thinking depth. More effort = more accurate on distorted puzzles, but more
# tokens/latency. low | medium | high | xhigh | max. Default "high" for accuracy;
# drop to "medium" to trade a little accuracy for lower cost/latency.
CLAUDE_EFFORT = "high"
# Upper bound on tokens per answer (thinking + reply). Keep generous enough that
# the final ANSWER/POINT/DRAG line is never cut off, but low enough to cap the
# worst-case cost of a single runaway call.
CLAUDE_MAX_TOKENS = 3000
# Hard safety ceiling (USD) on total Claude spend within a single process run.
# Once the estimated cumulative cost reaches this, further calls are refused
# (treated as "no answer") so a loop can never drain the prepaid balance.
CLAUDE_BUDGET_USD = 1.00

# --- Ollama vision model ---
OLLAMA_HOST = "http://localhost:11434"
VISION_MODEL = "qwen3-vl:8b"
# The model "thinks" a lot before answering, so give it a generous ceiling.
VISION_TIMEOUT = 260  # seconds per model call (socket read timeout)
# The model thinks a lot and the challenge image eats context tokens, so the
# default 4096 window cuts the answer off. Give it room — but bound the
# generation so a pathological "runaway reasoning" instance is cut off and we
# can refresh to a cleaner challenge instead of hanging forever.
VISION_NUM_CTX = 8192        # context window (fits image + thinking)
VISION_NUM_PREDICT = 4000    # max tokens to generate (~200s); clean grids
                             # converge well within this, hard ones get cut.

# --- Browser ---
# Keep False (headful). A visible stealth browser is harder for hCaptcha to flag
# than a headless one, so it tends to be served easier challenges — headful both
# lets you watch and measurably helps the solve rate. True runs hidden (faster for
# unattended batches, but slightly lower accuracy).
HEADLESS = False
# Camoufox humanize cursor movement (seconds max per move). Looks human + helps avoid detection.
HUMANIZE = True
# Camoufox randomizes locale/geoip per launch; that makes hCaptcha serve prompts
# in a random language, which breaks our English keyword routing. Pin it so the
# challenge text is always English. (Set to None to let Camoufox randomize.)
LOCALE = "en-US"
# Camoufox also spoofs a random fingerprint OS. When it doesn't match the real
# machine, the advertised fonts aren't available and page text renders as broken
# "tofu"/mojibake glyphs (which looks like a foreign language but isn't). Pin it
# to the host OS. None = auto-detect the real OS at launch.
CAMOUFOX_OS = None
# Seconds to leave the window open after a run so you can see the result (only
# when not headless). Set 0 for back-to-back automated testing.
LEAVE_OPEN_SECONDS = 8

# --- Behaviour ---
# Test-only: refresh past easy grid/point challenges to reach drag puzzles, so a
# validation run can stress-test the hardest type. Leave False for normal use.
PREFER_DRAG = False
MAX_CHALLENGE_PAGES = 10  # safety cap on multi-page / retry loops
MAX_ATTEMPTS = 2          # how many full solve attempts before giving up
MAX_REFRESH = 8           # refreshes allowed to reach a supported grid challenge

# --- Paths ---
PROJECT_DIR = Path(__file__).resolve().parent
DEBUG_DIR = PROJECT_DIR / "debug"
DEBUG_DIR.mkdir(exist_ok=True)
SAVE_DEBUG = True         # save screenshots + model answers for inspection
