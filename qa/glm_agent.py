"""One-request Harbor smoke test using the official BigModel GLM chat endpoint."""

import ast
import asyncio
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from harbor.agents.base import BaseAgent
from harbor.agents.options import AgentOptions


CHAT_URL = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
DEFAULT_MAX_OUTPUT_TOKENS = 4608
DEFAULT_REQUEST_TIMEOUT_SEC = 180
SYSTEM_PROMPT = (
    "You are completing an offline financial-modeling benchmark. Return a single executable Python "
    "script in one Python code block. The script will run once in Linux with openpyxl and xlsxwriter. "
    "It must read the original files in /app/data and create /app/output.xlsx starting from a blank "
    "workbook. Write live spreadsheet formulas for the model and follow all listed output coordinates. "
    "Keep the script concise by using loops for forecast periods and segments. Omit styling, prose and "
    "duplicated code. Output only the runnable program. "
    "Use only file IO for the given task and workbook. The following message includes the full "
    "task and a read-only snapshot of the input files for planning."
)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def positive_setting(name, default):
    raw = os.environ.get(name, str(default))
    if not raw.isdecimal() or int(raw) <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return int(raw)


def output_token_limit():
    return positive_setting("GLM_MAX_OUTPUT_TOKENS", DEFAULT_MAX_OUTPUT_TOKENS)


def request_timeout():
    return positive_setting("GLM_REQUEST_TIMEOUT_SEC", DEFAULT_REQUEST_TIMEOUT_SEC)


def thinking_settings(model):
    # The 5.3 and 5.3-Flash endpoints require thinking to be enabled.
    if model in {"glm-5.3", "glm-5.3-flash"}:
        effort = os.environ.get("GLM_REASONING_EFFORT", "low")
        if effort not in {"low", "high", "max"}:
            raise ValueError("GLM_REASONING_EFFORT must be low, high, or max")
        return {"thinking": {"type": "enabled"}, "reasoning_effort": effort}
    return {"thinking": {"type": "disabled"}, "do_sample": False}


def complete(model, token, prompt, max_output_tokens, timeout_sec=DEFAULT_REQUEST_TIMEOUT_SEC):
    body = {
        "model": model, "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                                     {"role": "user", "content": prompt}],
        "stream": False, **thinking_settings(model),
        "max_tokens": max_output_tokens,
    }
    request = Request(CHAT_URL, data=json.dumps(body).encode("utf-8"),
                      headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=timeout_sec) as response:
            return json.load(response)
    except HTTPError as error:
        try:
            payload = json.loads(error.read(4096))
            detail = payload.get("error", payload)
            code = str(detail.get("code", "unknown"))
            message = str(detail.get("message", "")).replace(token, "[redacted]")[:250]
        except (AttributeError, ValueError):
            code, message = "unknown", "No structured provider error"
        raise RuntimeError(f"BigModel HTTP {error.code}, code {code}: {message}") from None
    except URLError as error:
        raise RuntimeError(f"BigModel connection error: {error.reason}") from None


class GlmAgent(BaseAgent):
    options_model = AgentOptions

    @staticmethod
    def name() -> str:
        return "glm-one-shot"

    def version(self) -> str:
        return "1.0"

    async def setup(self, environment) -> None:
        if not os.environ.get("GLM_API_KEY"):
            raise ValueError("GLM_API_KEY is required")
        output_token_limit()
        request_timeout()

    async def run(self, instruction, environment, context) -> None:
        model = (self.model_name or "glm-5.3").split("/")[-1]
        if not re.fullmatch(r"glm-[a-z0-9.-]+", model):
            raise ValueError("Select a GLM model")
        data = await environment.exec(
            command='cd /app/data && for file in *.csv; do printf "\n--- %s ---\n" "$file"; cat "$file"; done',
            timeout_sec=10,
        )
        if data.return_code or not data.stdout:
            raise RuntimeError("Could not read the verified case CSV input files")
        limit = output_token_limit()
        timeout = request_timeout()
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        request_log = self.logs_dir / "glm-request.json"
        settings = thinking_settings(model)
        record = {"provider": "BigModel", "endpoint": CHAT_URL, "requested_model": model,
                  "request_count": 1, "max_output_tokens": limit, "request_timeout_sec": timeout,
                  "thinking": settings["thinking"]["type"], "reasoning_effort": settings.get("reasoning_effort")}
        request_log.write_text(json.dumps(record, indent=2) + "\n")
        response = await asyncio.to_thread(complete, model, os.environ["GLM_API_KEY"],
                                           instruction + "\n\n## Case inputs\n" + data.stdout, limit, timeout)
        choice = response["choices"][0]
        usage = response.get("usage") or {}
        context.n_input_tokens = usage.get("prompt_tokens")
        context.n_output_tokens = usage.get("completion_tokens")
        record.update(model=response.get("model"), request_id=response.get("id"), usage=usage,
                      finish_reason=choice.get("finish_reason"))
        request_log.write_text(json.dumps(record, indent=2) + "\n")
        if choice.get("finish_reason") == "length":
            raise ValueError("GLM reached the single-request output limit")
        content = choice["message"].get("content") or ""
        fenced = re.fullmatch(r"\s*```(?:python|py)?\s*\n(.*?)\n```\s*", content, re.DOTALL)
        script = fenced[1] if fenced else content
        ast.parse(script)
        with TemporaryDirectory(prefix="glm-dcfeval-") as tmp:
            program = Path(tmp) / "generate.py"
            program.write_text(script, encoding="utf-8")
            await environment.upload_file(program, "/tmp/glm-generate.py")
        execution = await environment.exec(
            command="cd /app && python /tmp/glm-generate.py && test -s /app/output.xlsx",
            timeout_sec=45,
        )
        (self.logs_dir / "glm-execution.txt").write_text(
            (execution.stdout or "") + "\n" + (execution.stderr or ""), encoding="utf-8")
        if execution.return_code:
            raise RuntimeError("GLM's script did not produce a workbook. See glm-execution.txt.")
