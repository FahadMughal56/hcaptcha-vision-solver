"""
Entry point: solve the hCaptcha demo challenge with Camoufox + Ollama qwen3-vl.

Usage:
    python main.py            # run the solver once (visible browser)

Prerequisites:
    * Ollama running locally with the qwen3-vl:8b model pulled.
    * `python -m camoufox fetch` has been run once to download the browser.
See README.md for details.
"""
import sys

import hcaptcha_solver


def main() -> int:
    # Optional: target an authorized URL (e.g. your local test page).
    #   python main.py http://localhost:8000
    url = sys.argv[1] if len(sys.argv) > 1 else None
    success = hcaptcha_solver.run(url)
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
