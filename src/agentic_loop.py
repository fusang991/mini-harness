"""Chat loop with local file tools."""

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from openai import OpenAI, RateLimitError

from .prompts import SYSTEM_PROMPT
from .tools import execute_tool, tool_schemas


class ModelLoop:
    def __init__(self, client: OpenAI, model: str, workdir: Path = Path("."), log: bool = False):
        self.client = client
        self.model = model
        self.workdir = workdir.resolve()
        self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        self.tools = tool_schemas()
        self.log = log

    def record(self, event, **fields):
        if self.log:
            with self.trace.open("a", encoding="utf-8") as stream:
                row = dict(timestamp=datetime.now(timezone.utc).isoformat(), event=event, **fields)
                print(json.dumps(row, ensure_ascii=False), file=stream)

    def reply(self, prompt: str) -> str:
        if self.log:
            folder = Path("madsLoop_logs")
            folder.mkdir(exist_ok=True)
            self.trace = folder / f"{uuid4().hex}.jsonl"
        self.iteration = 0
        self.record("run_start", model_id=self.model, workdir=str(self.workdir), prompt=prompt)
        try:
            result = self.run(prompt)
        except BaseException:
            self.record("run_end", reason="error", num_iterations=self.iteration)
            raise
        self.record("run_end", reason="no_tool_calls", num_iterations=self.iteration, reply=result)
        return result

    def run(self, prompt: str) -> str:
        self.messages.append({"role": "user", "content": prompt})
        while True:
            self.iteration += 1
            response = self.request()
            usage = response.usage
            self.record("api_request", iteration=self.iteration, cost_usd=getattr(usage, "cost", None), **{
                key: getattr(usage, key, None) for key in ("prompt_tokens","completion_tokens","total_tokens")
            })
            if not response.choices:
                raise ValueError("The model returned no choices.")
            message = response.choices[0].message
            if not message.tool_calls:
                if not message.content or not message.content.strip():
                    raise ValueError("The model returned an empty reply.")
                self.messages.append({"role": "assistant", "content": message.content})
                return message.content

            self.messages.append(message.model_dump(exclude_none=True))
            for call in message.tool_calls:
                args = call.function.arguments
                try:
                    args = json.loads(args)
                except ValueError:
                    pass
                fields = dict(iteration=self.iteration, tool_name=call.function.name, tool_call_id=call.id)
                self.record("tool_call", arguments=args, **fields)
                result = execute_tool(call.function.name, call.function.arguments, self.workdir)
                self.record("tool_result", result=result, is_error=result.startswith("Error:") or
                            (result.startswith("Exit code:") and not result.startswith("Exit code: 0\n")), **fields)
                self.messages.append({"role": "tool", "tool_call_id": call.id, "content": result})

    def request(self):
        while True:
            try:
                return self.client.chat.completions.create(
                    model=self.model,
                    messages=self.messages,
                    tools=self.tools,
                    tool_choice="auto",
                )
            except RateLimitError as exc:
                details = str(exc).lower()
                if any(term in details for term in ("per-day", "per day", "daily", "insufficient")):
                    raise
                delay = exc.response.headers.get("retry-after", "")
                seconds = max(1, int(delay)) if delay.isdigit() else 65
                self.record("api_retry", iteration=self.iteration, error="HTTP 429", backoff_s=seconds)
                time.sleep(seconds)
