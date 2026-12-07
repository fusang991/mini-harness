"""Coding agent with read, edit, write, and bash tools using a configured Chat Completions API."""

import argparse
import os
import sys
from pathlib import Path

from httpx import HTTPTransport
from openai import APIError, DefaultHttpxClient, OpenAI


if __package__:
    from .src.agentic_loop import ModelLoop
else:
    from src.agentic_loop import ModelLoop


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-p", "--prompt", help="Send one message and exit.")
    parser.add_argument("workdir", type=Path, nargs="?", default=Path("."), help="Working directory for tools (default: current directory).")
    parser.add_argument("--log", action="store_true", help="Record a JSONL trace under madsLoop_logs/.")
    args = parser.parse_args()
    if not args.workdir.is_dir():
        parser.error("workdir must be an existing directory")
    if not all(os.getenv(key) for key in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "MADSLOOP_MODEL")):
        parser.exit(1, "Set OPENAI_API_KEY, OPENAI_BASE_URL, and MADSLOOP_MODEL before running.\n")

    socket_path = os.getenv("MADSLOOP_API_SOCKET")
    http_client = DefaultHttpxClient(transport=HTTPTransport(uds=socket_path)) if socket_path else None
    base_url = "http://localhost/v1" if socket_path else os.environ["OPENAI_BASE_URL"]
    with OpenAI(api_key=os.environ["OPENAI_API_KEY"], base_url=base_url, http_client=http_client) as client:
        loop = ModelLoop(client, os.environ["MADSLOOP_MODEL"], args.workdir, log=args.log)
        try:
            if args.prompt is not None:
                print(loop.reply(args.prompt))
                return
            while True:
                prompt = input("You> " if sys.stdin.isatty() else "")
                if prompt.strip():
                    print(loop.reply(prompt), flush=True)
        except (EOFError, KeyboardInterrupt):
            return
        except APIError as exc:
            body = exc.body if isinstance(exc.body, dict) else {}
            error = body.get("error", body)
            detail = error.get("message") if isinstance(error, dict) else None
            parser.exit(1, f"Model request failed: {detail or type(exc).__name__}\n")
        except ValueError as exc:
            parser.exit(1, f"Model request failed: {exc}\n")


if __name__ == "__main__":
    main()
