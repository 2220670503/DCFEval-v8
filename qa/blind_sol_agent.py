"""Blind DCF candidate with separate host process and workbook execution barriers."""

import asyncio
import json
import os
from pathlib import Path
from shutil import copy2, which

from qa.sol_agent import DATA_COMMAND, SolAgent, complete

REPOSITORY = Path(__file__).resolve().parents[1]
AUTH_SOURCE = Path.home() / ".codex/auth.json"
CLI_ENV_KEYS = (
    "HOME", "PATH", "LANG", "LC_ALL", "LC_CTYPE", "USER", "LOGNAME",
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
    "http_proxy", "https_proxy", "all_proxy", "no_proxy",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE",
)
ISOLATION_FLAGS = (
    "--disable", "apps",
    "--disable", "memories",
    "--disable", "multi_agent",
    "--disable", "multi_agent_v2",
    "--disable", "skill_search",
    "--enable", "skip_host_skill_discovery",
    "--enable", "omit_skill_descriptions",
    "-c", 'model_provider="openai"',
)
CONTAINER_CHECK = (
    "set -eu; test ! -e /solution/reference.xlsx; test ! -e /tests/expected.json; "
    "test ! -e /app/output.xlsx; "
    "test -z \"$(find /app -type f ! -path '/app/data/*.csv' -print -quit)\"; "
)


def host_boundary():
    """Deny the candidate SDK local reads of benchmark and prior session storage."""
    home = Path.home()
    denied = [
        REPOSITORY,
        home / "Documents" / "ChatGPT",
        home / ".codex",
    ]
    scratch = Path("/private/tmp")
    for pattern in ("dcfeval-*", "dcf-scaling-delivery.*"):
        denied.extend(scratch.glob(pattern))
    entries = {(kind, str(path.resolve())) for path in denied
               for kind in (("literal",) if path.is_file() else ("subpath",))}
    rules = " ".join(f"({kind} {json.dumps(path)})" for kind, path in sorted(entries))
    return f"(version 1) (allow default) (deny file-read* {rules})"


class BlindSolAgent(SolAgent):
    data_command = CONTAINER_CHECK + DATA_COMMAND
    canary_tasks = (REPOSITORY / "challenges/v7/DCFEval/01-apv-option",)

    @staticmethod
    def name() -> str:
        return "blind-sol-one-shot"

    async def setup(self, environment):
        await super().setup(environment)
        if not which("sandbox-exec"):
            raise RuntimeError("The blind exam requires the macOS sandbox-exec host boundary.")
        if not AUTH_SOURCE.is_file():
            raise RuntimeError("The blind exam requires an existing Codex file-based login.")
        self.prefix = ("sandbox-exec", "-p", host_boundary())
        task = next((root for root in self.canary_tasks if root.is_dir()), self.canary_tasks[0])
        canaries = (task / "solution/reference.xlsx", task / "tests/expected.json", AUTH_SOURCE)
        for path in canaries:
            if not path.is_file():
                raise RuntimeError("The host isolation preflight requires both answer canaries.")
            process = await asyncio.create_subprocess_exec(
                *self.prefix, "/bin/cat", str(path),
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(process.communicate(), 10)
            if not process.returncode or stdout or b"Operation not permitted" not in stderr:
                raise RuntimeError("The candidate sandbox did not deny a known answer file.")

    def isolation_metadata(self):
        return {
            "host_exam_answers_and_tests_blocked": True,
            "candidate_container_csv_only_asserted": True,
            "working_directory": "new empty temporary directory",
            "fresh_cli_home_only_preseeded_with_authentication": True,
            "shell_apps_memories_web_and_delegation_disabled": True,
        }

    async def request_answer(self, prompt, directory):
        cli_home = Path(directory) / "codex-home"
        cli_home.mkdir(mode=0o700)
        copy2(AUTH_SOURCE, cli_home / "auth.json")
        env = {key: os.environ[key] for key in CLI_ENV_KEYS if key in os.environ}
        env["CODEX_HOME"] = str(cli_home)
        env["TMPDIR"] = directory
        return await complete(prompt, directory, self.benchmark_model,
                              prefix=self.prefix, isolation_flags=ISOLATION_FLAGS, env=env)


class V8BlindSolAgent(BlindSolAgent):
    canary_tasks = (
        REPOSITORY / "challenges/v8/DCFEval/01-handover",
        REPOSITORY / "DCFEval/01-handover",
    )

    @staticmethod
    def name() -> str:
        return "v8-blind-sol-one-shot"


class V8BlindAstraAgent(V8BlindSolAgent):
    benchmark_model = "gpt-6.2-astra"

    @staticmethod
    def name() -> str:
        return "v8-blind-astra-one-shot"
