"""Run a single-program DCF exam with a pinned GPT-6.2 Codex configuration."""

import ast
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from harbor.agents.base import BaseAgent
from harbor.agents.options import AgentOptions

from qa.glm_agent import SYSTEM_PROMPT


MODEL = "gpt-6.2-sol"
EFFORT = "high"
TIMEOUT_SEC = 900
DATA_COMMAND = 'cd /app/data && for file in *.csv; do printf "\\n--- %s ---\\n" "$file"; cat "$file"; done'


async def complete(prompt, directory, model=MODEL, *, prefix=(), isolation_flags=(), env=None):
    message_path = Path(directory) / "answer.txt"
    process = await asyncio.create_subprocess_exec(
        *prefix, "codex", "exec", "--ignore-user-config", "--ignore-rules", "--ephemeral", "--json",
        "--skip-git-repo-check", "-C", directory, "-s", "read-only",
        "--disable", "shell_tool", "--disable", "unified_exec",
        "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
        *isolation_flags,
        "-m", model, "-c", f'model_reasoning_effort="{EFFORT}"',
        "--output-last-message", str(message_path), "-",
        cwd=directory, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(prompt.encode()), TIMEOUT_SEC)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()

    events = [json.loads(line) for line in stdout.splitlines() if line.startswith(b"{")]
    usage = next((event["usage"] for event in reversed(events) if event["type"] == "turn.completed"), {})
    thread = next((event.get("thread_id") for event in events if event["type"] == "thread.started"), None)
    items = [event["item"] for event in events if "item" in event]
    tool_events = sorted({item["type"] for item in items} - {"reasoning", "agent_message", "error"})
    cli_diagnostics = [item["message"] for item in items if item["type"] == "error"]
    errors = [event.get("error", {}).get("message") or event.get("message") for event in events
              if event["type"] in {"error", "turn.failed"}]
    content = message_path.read_text(encoding="utf-8") if message_path.is_file() else ""
    return content, {"exit_code": process.returncode, "usage": usage, "thread_id": thread,
                     "tool_events": tool_events, "errors": errors, "cli_diagnostics": cli_diagnostics,
                     "cli_stderr_on_failure": stderr.decode(errors="replace")[-3000:] if process.returncode else ""}


class SolAgent(BaseAgent):
    options_model = AgentOptions
    benchmark_model = MODEL
    data_command = DATA_COMMAND

    @staticmethod
    def name() -> str:
        return "sol-one-shot"

    def version(self) -> str:
        return "1.0"

    async def setup(self, environment) -> None:
        if self.model_name and self.model_name.split("/")[-1] != self.benchmark_model:
            raise ValueError(f"This agent is configured for {self.benchmark_model} with reasoning effort {EFFORT}")

    def isolation_metadata(self):
        return {}

    async def request_answer(self, prompt, directory):
        return await complete(prompt, directory, self.benchmark_model)

    async def run(self, instruction, environment, context) -> None:
        data = await environment.exec(command=self.data_command, timeout_sec=10)
        if data.return_code or not data.stdout:
            raise RuntimeError("Could not read the verified case CSV input files")
        task_prompt = instruction + "\n\n## Case inputs\n" + data.stdout
        prompt = SYSTEM_PROMPT + "\n\n" + task_prompt
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        request_log = self.logs_dir / "sol-request.json"
        record = {"provider": "Codex CLI", "requested_model": self.benchmark_model, "reasoning_effort": EFFORT,
                  "task_prompt_sha256": sha256(task_prompt.encode()).hexdigest(),
                  "mode": "one turn, empty directory, no tool use, CLI output budget"}
        record.update(self.isolation_metadata())
        request_log.write_text(json.dumps(record, indent=2) + "\n")
        with TemporaryDirectory(prefix="sol-dcfeval-") as tmp:
            content, event_summary = await self.request_answer(prompt, tmp)
            record.update(event_summary)
            request_log.write_text(json.dumps(record, indent=2) + "\n")
            (self.logs_dir / "sol-answer.txt").write_text(content, encoding="utf-8")
            if record["exit_code"] or not record["usage"]:
                raise RuntimeError("Codex did not complete the exam turn. See sol-request.json.")
            context.n_input_tokens = record["usage"].get("input_tokens")
            context.n_output_tokens = record["usage"].get("output_tokens")
            if record["tool_events"]:
                raise ValueError("The model used tools in the single-program exam")
            if any("rerout" in message.lower() for message in record["cli_diagnostics"]):
                raise RuntimeError("Codex reported a model reroute. See sol-request.json.")
            if not content.strip():
                raise ValueError("The model supplied no program")
            fenced = re.fullmatch(r"\s*```(?:python|py)?\s*\n(.*?)\n```\s*", content, re.DOTALL)
            script = fenced[1] if fenced else content
            ast.parse(script)
            program = Path(tmp) / "generate.py"
            program.write_text(script, encoding="utf-8")
            await environment.upload_file(program, "/tmp/sol-generate.py")
        execution = await environment.exec(
            command="cd /app && python /tmp/sol-generate.py && test -s /app/output.xlsx",
            timeout_sec=45,
        )
        (self.logs_dir / "sol-execution.txt").write_text(
            (execution.stdout or "") + "\n" + (execution.stderr or ""), encoding="utf-8"
        )
        if execution.return_code:
            raise RuntimeError("The program did not produce a workbook. See sol-execution.txt.")


class AstraAgent(SolAgent):
    benchmark_model = "gpt-6.2-astra"

    @staticmethod
    def name() -> str:
        return "astra-one-shot"
