#!/usr/bin/env python3
import ast
import atexit
import json
import glob
import shutil
import subprocess
import sys
import requests
import time
import uuid
import os
import signal
import re
import threading
import socket
from dataclasses import dataclass
from pathlib import Path
import contextlib
import codecs
from contextlib import contextmanager
from collections.abc import Iterator
_REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(_REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPOSITORY_ROOT))

from dotenv import load_dotenv
from scripts.test_definitions import (
    Suite,
    BACKEND_DIR as _BACKEND_DIR,
    BACKEND_FILE_SHARDS as _BACKEND_FILE_SHARDS,
    TEST_FILE_GLOB as _TEST_FILE_GLOB,
    UI_DIR as _UI_DIR,
    UI_FILE_SHARDS as _UI_FILE_SHARDS,
    UI_TRADER_TABS_SHARDS as _UI_TRADER_TABS_SHARDS,
    is_test_selector as _is_test_selector,
    is_ui_selector as _is_ui_selector,
)
from scripts.test_optimization.shard_timing import TimingRecording, is_reporting_only
from src.common.runtime_environment import (
    TEST_RUN_HEADER,
    TEST_RUN_TOKEN_ENV,
    clear_hyperliquid_auth_environment,
)
import tempfile
from typing import TextIO

# Load environment variables
load_dotenv()

# Get configured port
DEFAULT_PORT = int(os.environ.get("PORT", 3000))
BASE_URL = f"http://localhost:{DEFAULT_PORT}"
_ACTIVE_TEST_SERVER_PORT: int | None = None
_ACTIVE_TEST_RUN_TOKEN: str | None = None
SERVER_READY_REQUEST_TIMEOUT_SECONDS = 3
PLAYWRIGHT_DRY_RUN_TIMEOUT_SECONDS = 10
PLAYWRIGHT_INSTALL_TIMEOUT_SECONDS = 60

_PLAYWRIGHT_CHROMIUM_EXECUTABLES: tuple[Path, ...] = (
    Path("chrome-linux") / "chrome",
    Path("chrome-linux64") / "chrome",
    Path("chrome-win") / "chrome.exe",
    Path("chrome-headless-shell-linux64") / "chrome-headless-shell",
    Path("chrome-mac") / "Chromium.app" / "Contents" / "MacOS" / "Chromium",
)


@dataclass(frozen=True)
class UiShardSelector:
    raw: str
    file_name: str
    test_name: str | None


@dataclass(frozen=True)
class TestRunPaths:
    root: Path
    backend_data_dir: Path
    ui_data_dir: Path
    ui_server_signal_config_dir: Path
    ui_server_trader_runtime_dir: Path
    pytest_state_root: Path


def _create_test_run_paths(output_dir: Path) -> TestRunPaths:
    output_dir.mkdir(parents=True, exist_ok=True)
    root = Path(
        tempfile.mkdtemp(prefix=f"run_tests_{os.getpid()}_", dir=str(output_dir))
    ).resolve()
    return TestRunPaths(
        root=root,
        backend_data_dir=root / "backend_databases",
        ui_data_dir=root / "ui_databases",
        ui_server_signal_config_dir=root / "signal_configs",
        ui_server_trader_runtime_dir=root / "trader_runtime",
        pytest_state_root=root / "pytest_state",
    )


def _build_base_url(port: int) -> str:
    return f"http://localhost:{int(port)}"


def _get_active_test_server_port() -> int:
    return int(_ACTIVE_TEST_SERVER_PORT or DEFAULT_PORT)



def _apply_harness_env(environ: dict[str, str]) -> None:
    """Set the explicit test-harness settings on a runner-managed environment."""
    environ.update(_HARNESS_ENV_DEFAULTS)


def _build_ui_test_env(base_env: dict[str, str]) -> dict[str, str]:
    ui_env = base_env.copy()
    ui_env["PORT"] = str(_get_active_test_server_port())
    if _ACTIVE_TEST_RUN_TOKEN:
        ui_env[TEST_RUN_TOKEN_ENV] = _ACTIVE_TEST_RUN_TOKEN
    return ui_env


def _build_test_process_env(base_env: dict[str, str]) -> dict[str, str]:
    """Build a test child environment that cannot load local dotenv secrets."""
    test_env = base_env.copy()
    test_env["PYTHONUNBUFFERED"] = "1"
    test_env["APP_DISABLE_DOTENV"] = "true"
    _apply_harness_env(test_env)
    clear_hyperliquid_auth_environment(test_env)
    return test_env



# Shared suite, file, and shard definitions are imported from scripts/test_definitions.py
_BACKEND_SHARD_COUNT = len(_BACKEND_FILE_SHARDS)


def _consume_json_list_arg(args: list[str], option_name: str) -> tuple[list[str], list[str]]:
    """Consume a JSON-array CLI option and return (values, remaining_args)."""
    values: list[str] = []
    remaining: list[str] = []
    index = 0

    while index < len(args):
        arg = args[index]
        raw_value: str | None = None
        if arg == option_name:
            if index + 1 >= len(args):
                raise ValueError(f"{option_name} requires a JSON array value")
            raw_value = args[index + 1]
            index += 2
        elif arg.startswith(option_name + "="):
            raw_value = arg.split("=", 1)[1]
            index += 1
        else:
            remaining.append(arg)
            index += 1
            continue

        try:
            parsed = json.loads(raw_value)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{option_name} must be valid JSON: {exc}") from exc

        if not isinstance(parsed, list) or not all(isinstance(item, str) for item in parsed):
            raise ValueError(f"{option_name} must be a JSON array of strings")

        values.extend(item.strip() for item in parsed if item.strip())

    return values, remaining


def _consume_shards_arg(args: list[str]) -> tuple[list[int], list[str]]:
    """Consume a comma-separated, 1-based shard list option."""
    option_name = "--shards"
    values: list[int] = []
    remaining: list[str] = []
    index = 0

    while index < len(args):
        arg = args[index]
        raw_value: str | None = None
        if arg == option_name:
            if index + 1 >= len(args):
                raise ValueError(f"{option_name} requires a comma-separated shard list")
            raw_value = args[index + 1]
            index += 2
        elif arg.startswith(option_name + "="):
            raw_value = arg.split("=", 1)[1]
            index += 1
        else:
            remaining.append(arg)
            index += 1
            continue

        parts = [part.strip() for part in raw_value.split(",")]
        if not parts or any(not part for part in parts):
            raise ValueError(f"{option_name} requires a comma-separated shard list")

        for part in parts:
            try:
                shard = int(part)
            except ValueError as exc:
                raise ValueError(f"{option_name} values must be positive integers") from exc
            if shard <= 0:
                raise ValueError(f"{option_name} values must be positive integers")
            if shard in values:
                raise ValueError(f"{option_name} contains duplicate shard {shard}")
            values.append(shard)

    return values, remaining


def _consume_backend_shard_arg(args: list[str]) -> tuple[int | None, list[str]]:
    """Consume the optional one-based backend shard selector."""
    option_name = "--backend-shard"
    selected: int | None = None
    remaining: list[str] = []
    index = 0

    while index < len(args):
        arg = args[index]
        raw_value: str | None = None
        if arg == option_name:
            if index + 1 >= len(args):
                raise ValueError(f"{option_name} requires a shard number")
            raw_value = args[index + 1]
            index += 2
        elif arg.startswith(option_name + "="):
            raw_value = arg.split("=", 1)[1]
            index += 1
        else:
            remaining.append(arg)
            index += 1
            continue

        if selected is not None:
            raise ValueError(f"{option_name} may be specified only once")
        try:
            shard = int(raw_value)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"{option_name} must be between 1 and {_BACKEND_SHARD_COUNT}"
            ) from exc
        if not 1 <= shard <= _BACKEND_SHARD_COUNT:
            raise ValueError(
                f"{option_name} must be between 1 and {_BACKEND_SHARD_COUNT}"
            )
        selected = shard

    return selected, remaining


def _split_pytest_args(args: list[str]) -> tuple[list[str], list[str]]:
    selector_args = [arg for arg in args if _is_test_selector(arg)]
    option_args = [arg for arg in args if not _is_test_selector(arg)]
    return selector_args, option_args


def _group_priority_selectors(priority_selectors: list[str]) -> list[tuple[str, list[str]]]:
    """Group contiguous priority selectors by suite kind while preserving order."""
    groups: list[tuple[str, list[str]]] = []
    for selector in priority_selectors:
        kind = 'ui' if _is_ui_selector(selector) else 'backend'
        if groups and groups[-1][0] == kind:
            groups[-1][1].append(selector)
        else:
            groups.append((kind, [selector]))
    return groups


def _resolve_ui_worker_count(
    total_cores: int,
    shard_count: int,
    run_backend: bool,
) -> int:
    """Return the UI shard worker count.

    When backend tests are running in parallel, stay conservative to avoid CPU
    starvation and overloading the single Flask test server. For UI-only runs,
    keep a slightly higher cap, but still below the shard fan-out that has
    proven flaky on localhost. The worker count never exceeds the number of
    shards.
    """
    if shard_count <= 0:
        return 0

    override_raw = str(os.environ.get("UI_TEST_MAX_WORKERS", "")).strip()
    if override_raw:
        try:
            override = int(override_raw)
        except ValueError:
            override = 0
        if override > 0:
            return min(shard_count, override)

    effective_cores = max(1, int(total_cores or 1))
    if run_backend:
        workers = max(1, min(2, effective_cores))
    else:
        workers = max(2, min(4, effective_cores))
    return min(shard_count, workers)


def _ui_shard_number(shard_key: str) -> int:
    """Return the one-based number from a runner-owned UI result key."""
    prefix, separator, raw_number = shard_key.partition("_")
    if (
        prefix != "ui"
        or separator != "_"
        or not raw_number.isascii()
        or not raw_number.isdigit()
    ):
        raise ValueError(f"invalid UI shard result key: {shard_key}")
    return int(raw_number)


def _build_file_shard_commands(
    shards: list[list[str]],
    ui_dir: str,
    extra_args: list[str],
    include_unassigned: bool = True,
) -> list[list[str]]:
    """Build per-shard pytest commands from explicit file lists.

    Any test files in *ui_dir* not assigned to a named shard are collected
    into a catch-all shard appended at the end (only if such files exist).
    """
    all_assigned: set[str] = set()
    for shard_files in shards:
        for selector in shard_files:
            all_assigned.add(_parse_ui_shard_selector(selector).file_name)

    # Discover files on disk to find unassigned ones
    all_on_disk = {
        os.path.basename(p)
        for p in glob.glob(os.path.join(ui_dir, _TEST_FILE_GLOB))
    }
    unassigned = sorted(all_on_disk - all_assigned)

    cmds: list[list[str]] = []
    for shard_files in shards:
        paths = [os.path.join(ui_dir, selector) for selector in shard_files]
        cmds.append([sys.executable, "-m", "pytest"] + paths + extra_args)

    if include_unassigned and unassigned:
        paths = [os.path.join(ui_dir, f) for f in unassigned]
        cmds.append([sys.executable, "-m", "pytest"] + paths + extra_args)

    return cmds


def _validate_ui_file_shards_cover_all_tests(shards: list[list[str]], ui_dir: str) -> None:
    """Raise when checked-in UI shard definitions do not cover UI test files exactly once."""
    all_on_disk = {
        os.path.basename(p)
        for p in glob.glob(os.path.join(ui_dir, _TEST_FILE_GLOB))
    }
    parsed_selectors: list[UiShardSelector] = []
    for shard_files in shards:
        for selector in shard_files:
            parsed_selectors.append(_parse_ui_shard_selector(selector))

    assigned_by_file: dict[str, list[UiShardSelector]] = {}
    for selector in parsed_selectors:
        assigned_by_file.setdefault(selector.file_name, []).append(selector)

    assigned_set = set(assigned_by_file)

    missing = sorted(all_on_disk - assigned_set)
    unknown = sorted(assigned_set - all_on_disk)

    errors = []
    if missing:
        errors.append(f"missing UI shard assignments: {', '.join(missing)}")
    if unknown:
        errors.append(f"unknown UI shard assignments: {', '.join(unknown)}")

    duplicate_selectors = sorted({
        selector.raw
        for selector in parsed_selectors
        if [candidate.raw for candidate in parsed_selectors].count(selector.raw) > 1
    })
    if duplicate_selectors:
        errors.append(f"duplicate UI shard assignments: {', '.join(duplicate_selectors)}")

    for file_name in sorted(all_on_disk & assigned_set):
        file_selectors = assigned_by_file[file_name]
        full_file_selectors = [selector for selector in file_selectors if selector.test_name is None]
        test_selectors = [selector for selector in file_selectors if selector.test_name is not None]

        if len(full_file_selectors) > 1:
            errors.append(f"duplicate UI shard assignments: {file_name}")
        if full_file_selectors and test_selectors:
            errors.append(f"mixed UI file and test selectors: {file_name}")
        if not test_selectors:
            continue

        selected_tests = [selector.test_name for selector in test_selectors if selector.test_name is not None]
        selected_test_set = set(selected_tests)
        duplicate_tests = sorted({name for name in selected_tests if selected_tests.count(name) > 1})
        available_tests = _collect_ui_test_names(Path(ui_dir) / file_name)
        missing_tests = sorted(available_tests - selected_test_set)
        unknown_tests = sorted(selected_test_set - available_tests)

        if duplicate_tests:
            formatted = ', '.join(f"{file_name}::{test_name}" for test_name in duplicate_tests)
            errors.append(f"duplicate UI test shard assignments: {formatted}")
        if missing_tests:
            formatted = ', '.join(f"{file_name}::{test_name}" for test_name in missing_tests)
            errors.append(f"missing UI test shard assignments: {formatted}")
        if unknown_tests:
            formatted = ', '.join(f"{file_name}::{test_name}" for test_name in unknown_tests)
            errors.append(f"unknown UI test shard assignments: {formatted}")

    if errors:
        raise ValueError("; ".join(errors))


def _validate_backend_file_shards_cover_all_tests(
    shards: list[list[str]],
    backend_dir: str,
) -> None:
    """Raise unless every backend test file is assigned to exactly one shard."""
    all_on_disk = {
        os.path.basename(path)
        for path in glob.glob(os.path.join(backend_dir, _TEST_FILE_GLOB))
    }
    assigned_files = [selector for shard_files in shards for selector in shard_files]
    assigned_set = set(assigned_files)
    assignment_counts: dict[str, int] = {}
    for file_name in assigned_files:
        assignment_counts[file_name] = assignment_counts.get(file_name, 0) + 1
    duplicates = sorted(
        file_name
        for file_name, count in assignment_counts.items()
        if count > 1
    )
    invalid = sorted(
        name
        for name in assigned_set
        if (
            name != os.path.basename(name)
            or not name.startswith("test_")
            or not name.endswith(".py")
        )
    )

    errors: list[str] = []
    missing = sorted(all_on_disk - assigned_set)
    unknown = sorted(assigned_set - all_on_disk)
    if missing:
        errors.append(f"missing backend shard assignments: {', '.join(missing)}")
    if unknown:
        errors.append(f"unknown backend shard assignments: {', '.join(unknown)}")
    if duplicates:
        errors.append(f"duplicate backend shard assignments: {', '.join(duplicates)}")
    if invalid:
        errors.append(f"invalid backend shard selectors: {', '.join(invalid)}")
    if not shards:
        errors.append("backend shard configuration must contain at least one shard")
    if any(not shard_files for shard_files in shards):
        errors.append("backend shard configuration contains an empty shard")

    if errors:
        raise ValueError("; ".join(errors))


def _validate_backend_priority_selectors_assigned_to_shard_one(
    priority_selectors: list[str],
    shards: list[list[str]],
) -> None:
    """Require pre-run backend priority selectors to belong to shard one."""
    if not shards:
        raise ValueError("backend priority selectors require a shard configuration")

    shard_one_files = set(shards[0])
    misplaced = sorted({
        os.path.basename(selector.partition("::")[0])
        for selector in priority_selectors
        if os.path.basename(selector.partition("::")[0]) not in shard_one_files
    })
    if misplaced:
        raise ValueError(
            "backend priority selectors must be assigned to shard 1: "
            + ", ".join(misplaced)
        )


def _build_backend_test_command(
    selector_args: list[str],
    pytest_option_args: list[str],
    selected_shard: int | None,
    priority_selectors: list[str],
) -> list[str]:
    """Build a backend pytest command from the full suite or explicit shard files."""
    command = [sys.executable, "-m", "pytest"]
    if selected_shard is not None:
        shard_files = _BACKEND_FILE_SHARDS[selected_shard - 1]
        command.extend(
            os.path.join(_BACKEND_DIR, file_name)
            for file_name in shard_files
        )
    elif selector_args:
        command.extend(selector_args)
    else:
        command.append(_BACKEND_DIR)

    # Priority selectors run once before the main suite on shard 1. Deselect them
    # from the later full-suite collection so they are not executed a second time.
    if selected_shard in (None, 1):
        command.extend(f"--deselect={selector}" for selector in priority_selectors)

    if selected_shard is not None and not any(
        argument == "--durations" or argument.startswith("--durations=")
        for argument in pytest_option_args
    ):
        command.append("--durations=25")

    command.extend(pytest_option_args)
    return command


def _parse_ui_shard_selector(raw_selector: str) -> UiShardSelector:
    selector = raw_selector.strip()
    file_name, separator, test_name = selector.partition("::")
    if not selector or file_name != os.path.basename(file_name) or not file_name.endswith(".py"):
        raise ValueError(f"invalid UI shard selector: {raw_selector}")
    if separator and (not test_name or "::" in test_name):
        raise ValueError(f"invalid UI shard selector: {raw_selector}")
    return UiShardSelector(raw=selector, file_name=file_name, test_name=test_name or None)


def _collect_ui_test_names(file_path: Path) -> set[str]:
    module = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
    return {
        node.name
        for node in module.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
    }


def _select_ui_file_shards(shards: list[list[str]], shard_numbers: list[int]) -> list[list[str]]:
    """Return the requested 1-based UI file shards in the requested order."""
    selected: list[list[str]] = []
    max_shard = len(shards)
    for shard_number in shard_numbers:
        if shard_number > max_shard:
            raise ValueError(f"--shards value {shard_number} is outside the valid range 1-{max_shard}")
        selected.append(shards[shard_number - 1])
    return selected


def check_server(url: str | None = None, token: str | None = None) -> bool:
    """Return whether a server answers; with ``token``, only this run's server.

    A server counts as this run's test server only when it returns the run
    token in ``TEST_RUN_HEADER``. A production server never sends it.
    """
    if url is None:
        url = BASE_URL
    try:
        response = requests.get(url, timeout=SERVER_READY_REQUEST_TIMEOUT_SECONDS)
    except (requests.ConnectionError, requests.Timeout):
        return False
    if token is not None:
        return response.headers.get(TEST_RUN_HEADER) == token
    return response.status_code < 500

def wait_for_server(
    url: str | None = None, timeout_seconds: float = 30, token: str | None = None,
) -> bool:
    if url is None:
        url = BASE_URL
    print(f"Waiting for server at {url}...")
    start_time = time.time()
    while time.time() - start_time < timeout_seconds:
        if check_server(url, token=token):
            print("Server is ready!")
            return True
        time.sleep(0.2)
    return False


def is_port_bound(port=None):
    """Return True when any process is bound to the given TCP port."""
    if port is None:
        port = DEFAULT_PORT
    try:
        result = subprocess.run(
            ["fuser", f"{port}/tcp"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return result.returncode == 0
    except Exception:
        with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
            sock.settimeout(0.5)
            return sock.connect_ex(("127.0.0.1", int(port))) == 0

def _resolve_isolated_test_server_port() -> int:
    override_raw = str(os.environ.get("STOCK_DASHBOARD_TEST_PORT", "")).strip()
    try:
        candidate = int(override_raw) if override_raw else DEFAULT_PORT + 1
    except ValueError:
        candidate = DEFAULT_PORT + 1

    if candidate <= 0:
        candidate = DEFAULT_PORT + 1

    while candidate == DEFAULT_PORT or is_port_bound(candidate):
        candidate += 1

    return candidate


def _clean_test_signal_config_artifacts(signal_config_dir: str) -> None:
    """Remove only the isolated signal-config artifacts created by test runs."""
    target = Path(signal_config_dir)
    if target.exists():
        shutil.rmtree(target)


def _clean_test_trader_runtime_artifacts(runtime_dir: str) -> None:
    """Remove only the isolated Trader runtime state created by UI tests."""
    target = Path(runtime_dir)
    if target.exists():
        shutil.rmtree(target)


@contextmanager
def server_manager(test_data_dir: str | None = None) -> Iterator[None]:
    """Manages the server lifecycle for the duration of a test run."""
    global _ACTIVE_TEST_SERVER_PORT, _ACTIVE_TEST_RUN_TOKEN

    server_process = None
    # The app's configured PORT belongs to the user's server, free or not: the
    # test server always gets a port of its own, and the runner never stops a
    # process it did not start. A random run token lets every UI test prove it
    # talks to this server (regression 2026-11-24).
    test_port = _resolve_isolated_test_server_port()
    test_base_url = _build_base_url(test_port)
    run_token = uuid.uuid4().hex
    previous_port_env = os.environ.get("PORT")
    previous_active_test_server_port = _ACTIVE_TEST_SERVER_PORT
    previous_active_test_run_token = _ACTIVE_TEST_RUN_TOKEN
    print(f"Starting isolated test server on {test_base_url} (app port {DEFAULT_PORT} is left alone)...")

    # Prepare the isolated directory before opening its startup log.
    test_data_dir = os.path.abspath(test_data_dir or "out/tests/ui_databases")
    os.makedirs(test_data_dir, exist_ok=True)
    server_log_path = Path(test_data_dir).parent / "server_startup.log"
    log_file = server_log_path.open("w")
    
    # Ensure server runs in test mode with auth disabled
    server_env = os.environ.copy()
    clear_hyperliquid_auth_environment(server_env)
    server_env["APP_DISABLE_DOTENV"] = "true"
    _apply_harness_env(server_env)
    
    # Isolate data directory for tests to ensure clean state
    test_root_dir = os.path.dirname(test_data_dir)
    signal_config_dir = os.path.join(test_root_dir, "signal_configs")
    trader_runtime_dir = os.path.join(test_root_dir, "trader_runtime")
    _clean_test_signal_config_artifacts(signal_config_dir)
    _clean_test_trader_runtime_artifacts(trader_runtime_dir)
    for database_override in (
        "PORTFOLIO_PREFS_DB_PATH", "PORTFOLIO_DB_PATH",
        "ANALYZER_DB_PATH", "WATCHLIST_DB_PATH",
    ):
        server_env.pop(database_override, None)
    print(f"Isolated data directory for tests: {test_data_dir}")
    
    server_process = subprocess.Popen(
        [sys.executable, "run.py"],
        stdout=log_file,
        stderr=subprocess.STDOUT,
        preexec_fn=os.setsid, # Create a new process group
        env=server_env
    )
    
    if not wait_for_server(test_base_url, token=run_token):
        print("Error: Server failed to start.")
        log_file.close()
        if server_log_path.exists():
            with server_log_path.open("r") as f:
                print("\n--- SERVER LOGS ---")
                print(f.read())
                print("-------------------\n")
        if server_process:
            try:
                os.killpg(os.getpgid(server_process.pid), signal.SIGTERM)
            except ProcessLookupError:
                pass
        _clean_test_signal_config_artifacts(signal_config_dir)
        _clean_test_trader_runtime_artifacts(trader_runtime_dir)
        sys.exit(1)
    log_file.close()
    _ACTIVE_TEST_SERVER_PORT = test_port
    _ACTIVE_TEST_RUN_TOKEN = run_token
    os.environ["PORT"] = str(test_port)
            
    try:
        yield
    finally:
        _ACTIVE_TEST_SERVER_PORT = previous_active_test_server_port
        _ACTIVE_TEST_RUN_TOKEN = previous_active_test_run_token
        if previous_port_env is None:
            os.environ.pop("PORT", None)
        else:
            os.environ["PORT"] = previous_port_env

        if server_process:
            print("Stopping test server...")
            try:
                os.killpg(os.getpgid(server_process.pid), signal.SIGTERM)
                server_process.wait()
            except ProcessLookupError:
                pass
        
        _clean_test_signal_config_artifacts(signal_config_dir)
        _clean_test_trader_runtime_artifacts(trader_runtime_dir)

def _playwright_browser_is_cached() -> bool:
    """Return whether Playwright's resolved Chromium executable is present."""
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "playwright",
                "install",
                "--dry-run",
                "chromium",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=PLAYWRIGHT_DRY_RUN_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        return False

    locations = re.findall(
        r"^\s*Install location:\s*(?P<path>.+?)\s*$",
        result.stdout,
        flags=re.MULTILINE,
    )
    return any(
        location.name.startswith("chromium")
        and any(
            (location / relative_path).is_file()
            for relative_path in _PLAYWRIGHT_CHROMIUM_EXECUTABLES
        )
        for location in (Path(raw_path.strip()) for raw_path in locations)
    )


def install_playwright_browsers() -> None:
    """Ensure Chromium is available without hanging on repeat local runs."""
    if os.environ.get("SKIP_PLAYWRIGHT_INSTALL") == "true":
        print("Skipping Playwright installation via SKIP_PLAYWRIGHT_INSTALL")
        return
    if _playwright_browser_is_cached() and os.environ.get("CI") != "true":
        print("Playwright Chromium is already cached; skipping installation")
        return
    print("Ensuring Playwright browsers are installed...")
    try:
        subprocess.run(
            [sys.executable, "-m", "playwright", "install", "chromium"],
            check=True,
            timeout=PLAYWRIGHT_INSTALL_TIMEOUT_SECONDS,
        )

        # If in CI, also install system dependencies
        if os.environ.get("CI") == "true":
            print("CI detected, installing system dependencies...")
            subprocess.run(
                [sys.executable, "-m", "playwright", "install-deps", "chromium"],
                check=True,
                timeout=PLAYWRIGHT_INSTALL_TIMEOUT_SECONDS,
            )

    except Exception as e:
        print(f"Warning: Failed to install playwright browsers: {e}")

def _command_output_chunks(process: subprocess.Popen[str]) -> Iterator[str]:
    """Read available pipe bytes so pytest's partial progress lines stay live."""
    if process.stdout is None:
        raise ValueError("streaming a command requires piped stdout")
    decoder = codecs.getincrementaldecoder(process.stdout.encoding)(
        errors=process.stdout.errors,
    )
    while data := os.read(process.stdout.fileno(), 8192):
        chunk = decoder.decode(data)
        if chunk:
            yield chunk
    remaining = decoder.decode(b'', final=True)
    if remaining:
        yield remaining


def _ui_shard_progress_label(shard_number: int, shard_count: int) -> str:
    """Describe sequential UI shard progress, e.g. ``UI shard 2 of 9 (7 to go)``."""
    return (
        f"UI shard {shard_number} of {shard_count} "
        f"({shard_count - shard_number} to go)"
    )


class _ShardConsole:
    """One terminal shared by concurrent shard streams; keeps every line whole.

    Partial lines still show at once. When another stream has to write before a
    line is finished, the line is ended and later reprinted in full.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._open: str | None = None
        self._partial: dict[str, str] = {}

    def write(self, name: str, fragment: str) -> None:
        with self._lock:
            held = self._partial.pop(name, "")
            text = fragment
            if self._open != name:
                interrupted = "\n" if self._open is not None else ""
                text = f"{interrupted}[{name}] {held}{fragment}"
            print(text, end='', flush=True)
            if fragment.endswith('\n'):
                self._open = None
            else:
                self._partial[name] = held + fragment
                self._open = name


_SHARD_CONSOLE = _ShardConsole()


def _stream_shard_output(name: str, process: subprocess.Popen[str]) -> str:
    """Drain a runner-owned shard while identifying each line on the terminal."""
    output_chunks: list[str] = []
    for chunk in _command_output_chunks(process):
        output_chunks.append(chunk)
        for fragment in chunk.splitlines(keepends=True):
            _SHARD_CONSOLE.write(name, fragment)
    process.wait()
    return ''.join(output_chunks)


def run_command_streaming(
    cmd: list[str], env: dict[str, str], *, cwd: Path | None = None,
    output_log: TextIO | None = None, capture_output: bool = True,
) -> tuple[int, list[str], str]:
    """
    Runs a command, streams its output to stdout, and captures summary lines.
    Returns (return_code, summary_lines, full_output)
    """
    print(f"Executing: {' '.join(cmd)}", flush=True)
    summary_lines: list[str] = []
    capture_mode = False
    output_chunks: list[str] = []
    pending = ''

    def capture_summary(line: str) -> None:
        nonlocal capture_mode
        if "short test summary info" in line:
            capture_mode = True
        if capture_mode and line.strip().startswith(("FAILED", "ERROR")):
            summary_lines.append(line.strip())

    with subprocess.Popen(
        cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1, cwd=cwd,
    ) as process:
        try:
            for chunk in _command_output_chunks(process):
                if output_log is not None:
                    output_log.write(chunk)
                    output_log.flush()
                print(chunk, end='', flush=True)
                if capture_output:
                    output_chunks.append(chunk)
                lines = (pending + chunk).split('\n')
                pending = lines.pop()
                for line in lines:
                    capture_summary(line)
            capture_summary(pending)
            return_code = process.wait()
        except BaseException:
            # Match subprocess.run's cleanup before apply restores originals.
            process.kill()
            process.wait()
            raise
    return return_code, summary_lines, ''.join(output_chunks)


def extract_failure_summaries(output):
    """Extract FAILED/ERROR lines from captured pytest output."""
    summaries = []
    capture = False
    for line in output.splitlines():
        if "short test summary info" in line:
            capture = True
        if capture and (line.strip().startswith("FAILED") or line.strip().startswith("ERROR")):
            summaries.append(line.strip())
    return summaries


def is_empty_pytest_selection(return_code, output):
    """Return True when pytest exited 5 only because a -k shard matched no tests."""
    if return_code != 5:
        return False
    text = str(output or '').lower()
    return (
        '0 selected' in text
        or 'no tests ran' in text
        or 'no tests collected' in text
    )


def normalize_ui_split_return_code(return_code, output):
    """Treat empty UI split shards as neutral so targeted runs don't fail the suite."""
    if is_empty_pytest_selection(return_code, output):
        return 0
    return return_code


def normalize_backend_shard_return_code(return_code: int, output: str) -> int:
    """Treat an empty selector shard as neutral when a narrow filter is used."""
    if is_empty_pytest_selection(return_code, output):
        return 0
    return return_code


def print_results_summary(results, all_summary_failures, timings=None, ui_split_details=None):
    """Print a unified test results summary with optional timing."""
    width = 60
    print("\n" + "=" * width)
    print("TEST RESULTS SUMMARY")
    print("=" * width)

    suites = []
    if "priority" in results or (timings and "priority" in timings):
        suites.append(("priority", "Priority Tests"))
    suites.extend([
        ("boundary_lint", "Boundary Lint"),
        ("backend", "Backend Tests"),
        ("ui", "UI Tests"),
    ])
    for key, label in suites:
        rc = results.get(key)
        if rc is None:
            status = "SKIPPED"
        elif rc == 0:
            status = "PASSED"
        else:
            status = "FAILED"

        timing_str = ""
        if timings and key in timings:
            timing_str = f"  ({timings[key]:.1f}s)"

        print(f"  {label:20s} {status}{timing_str}")

        if key == "ui" and ui_split_details:
            for split_label, split_elapsed, split_rc in ui_split_details:
                s_status = "PASSED" if split_rc == 0 else "FAILED"
                print(f"    {split_label:18s} {s_status}  ({split_elapsed:.1f}s)")

    if timings and "total" in timings:
        print(f"\n  {'Total':20s} {timings['total']:.1f}s")

    if all_summary_failures:
        print("\n" + "=" * width)
        print("FAILURES DETAILED SUMMARY")
        print("=" * width)
        for line in all_summary_failures:
            print(line)

    print("=" * width)




def _catalogue_reason_codes(root: Path) -> set[str]:
    """Read the catalogue's codes without importing application modules."""
    tree = ast.parse((root / _REASON_CATALOGUE_PATH).read_text(encoding="utf-8"))
    return {
        node.args[0].value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and getattr(node.func, "id", "") == "_entry"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
    } - _REASON_CODE_GENERIC_WORDS


def run_reason_text_boundary_lint(root: Path) -> tuple[int, list[str]]:
    """Keep trading reason codes and their text inside the Manager catalogue.

    JavaScript must not branch on reason codes (the API sends their text), and
    Python outside the catalogue must not map a code to a sentence.
    """
    print("\n" + "=" * 40)
    print("RUNNING REASON TEXT BOUNDARY LINT")
    print("=" * 40)
    codes = _catalogue_reason_codes(root)
    alternatives = "|".join(sorted(map(re.escape, codes), key=len, reverse=True))
    checks = (
        ("src/static/js", "*.js", re.compile(rf"""['"`]({alternatives})['"`]""")),
        ("src", "*.py", re.compile(
            rf"""["']({alternatives})["']\s*:\s*\(?\s*f?["'][A-Z][^"']*\s""",
        )),
    )
    violations: list[str] = []
    for directory, glob_pattern, pattern in checks:
        for path in sorted((root / directory).rglob(glob_pattern)):
            relative = path.relative_to(root).as_posix()
            if relative == _REASON_CATALOGUE_PATH.as_posix():
                continue
            source = path.read_text(encoding="utf-8", errors="ignore")
            for match in pattern.finditer(source):
                code = match.group(1)
                if (relative, code) in _REASON_CODE_HOMONYMS:
                    continue
                line_no = source.count("\n", 0, match.start()) + 1
                violations.append(
                    f"{relative}:{line_no}: reason code '{code}' belongs to the "
                    "Manager reason catalogue",
                )
    if violations:
        print("Reason text boundary lint found violations.")
        for line in violations:
            print(line)
        return 1, violations
    print("Reason text boundary lint passed.")
    return 0, []


def run_strict_series_boundary_lint() -> tuple[int, list[str]]:
    """Reject common regressions that erase exact TimeframeOffset identity.

    Raw timeframe values are intentionally allowed at named HTTP, file,
    presentation, strategy-metadata, and provider adapters. The paths below
    are the application-domain consumers where a bare timeframe or a base
    series substitute would be a contract violation.
    """
    print("\n" + "=" * 40)
    print("RUNNING STRICT SERIES BOUNDARY LINT")
    print("=" * 40)

    domain_paths = (
    )
    text_checks = (
        ("obsolete TimeframeUtils wrapper", re.compile(r"\bTimeframeUtils\b")),
        ("persisted minute source series", re.compile(r"bars_1m_0")),
        ("base-series substitution", re.compile(r"\bbase_series\b")),
        ("collection-series substitution", re.compile(r"\bcollection_series\s*=\s*TimeframeOffset\([^\n]*,\s*0\)")),
    )
    violations: list[str] = []

    for path in domain_paths:
        if not path.is_file():
            violations.append(f"{path}:0:missing domain path")
            continue
        try:
            source = path.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            violations.append(f"{path}:0:read_error={exc}")
            continue

        for name, pattern in text_checks:
            for line_no, line in enumerate(source.splitlines(), start=1):
                if pattern.search(line):
                    violations.append(f"{path}:{line_no}:{name}: {line}")

        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError as exc:
            violations.append(f"{path}:{exc.lineno or 0}:syntax_error={exc}")
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            arguments = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
            for argument in arguments:
                if argument.arg != "timeframe" or argument.annotation is None:
                    continue
                annotation = ast.unparse(argument.annotation)
                if "str" in annotation:
                    violations.append(
                        f"{path}:{argument.lineno}:bare timeframe parameter in {node.name}: {annotation}"
                    )

    if violations:
        print("Strict series boundary lint found violations.")
        for line in violations:
            print(line)
        return 1, violations

    print("Strict series boundary lint passed.")
    return 0, []

def _record_timings(timing: TimingRecording, results: dict[str, int]) -> None:
    """Keep shard timing evidence from the suites that passed."""
    for message in timing.finish(
        [suite for suite in Suite if results.get(suite.value) == 0]
    ):
        print(message)


def _complete_suites(
    *, backend: bool, ui: bool, selectors: list[str], pytest_options: list[str],
    coverage: bool,
) -> list[Suite]:
    """Return the suites whose every test this invocation runs uninstrumented.

    ``backend`` and ``ui`` say a suite runs without a shard restriction. Paths
    are relative to the working directory, so only a run from the repository
    root is evidence about this repository.
    """
    if (
        selectors or coverage or not is_reporting_only(pytest_options)
        or Path.cwd().resolve() != _REPOSITORY_ROOT
    ):
        return []
    return [
        suite for suite, runs in ((Suite.BACKEND, backend), (Suite.UI, ui)) if runs
    ]


def run_tests() -> None:
    extra_args = sys.argv[1:]

    try:
        priority_selectors, extra_args = _consume_json_list_arg(extra_args, '--priority-tests')
        selected_ui_shards, extra_args = _consume_shards_arg(extra_args)
        selected_backend_shard, extra_args = _consume_backend_shard_arg(extra_args)
    except ValueError as exc:
        print(f"Error: {exc}")
        sys.exit(2)

    coverage_enabled = '--coverage' in extra_args
    if coverage_enabled:
        try:
            import pytest_cov  # noqa: F401
        except Exception:
            print("Error: --coverage requested but pytest-cov is not installed.")
            print("Install it with: pip install -r requirements.txt")
            sys.exit(2)

    backend_only = '--backend-only' in extra_args
    ui_only = '--ui-only' in extra_args
    if backend_only and ui_only:
        print("Error: --backend-only and --ui-only are mutually exclusive")
        sys.exit(2)

    fail_fast = '--fail-fast' in extra_args
    # Sequential suites/shards ensure no work continues after a failure.
    parallel = '--no-parallel' not in extra_args and not fail_fast
    stream_output = '--stream-output' in extra_args

    # Filter out run_tests.py-specific arguments that pytest doesn't understand
    script_args = {
        '--ui',
        '--ui-only',
        '--pattern',
        '--backend-only',
        '--coverage',
        '--no-parallel',
        '--stream-output',
        '--fail-fast',
        '--priority-tests',
        '--shards',
        '--backend-shard',
    }
    pytest_args = [arg for arg in extra_args if arg not in script_args and not arg.startswith('--pattern=')]
    selector_args, pytest_option_args = _split_pytest_args(pytest_args)
    if fail_fast:
        pytest_option_args.append('--maxfail=1')
    
    # Ensure stdout is unbuffered for CI real-time logging
    env = _build_test_process_env(os.environ)

    test_paths = _create_test_run_paths(Path("out/tests"))
    atexit.register(shutil.rmtree, test_paths.root, ignore_errors=True)
    backend_data_dir = str(test_paths.backend_data_dir)
    ui_data_dir = str(test_paths.ui_data_dir)
    os.makedirs(backend_data_dir, exist_ok=True)
    os.makedirs(ui_data_dir, exist_ok=True)
    env["HISTORICAL_DATA_DIR"] = backend_data_dir
    env["ANALYZER_DB_DIR"] = backend_data_dir
    env["PORTFOLIO_PREFS_DB_DIR"] = backend_data_dir
    env.pop("PORTFOLIO_PREFS_DB_PATH", None)
    env.pop("ANALYZER_DB_PATH", None)
    env["STOCK_DASHBOARD_TEST_STATE_ROOT"] = str(test_paths.pytest_state_root)
    env["AB_TESTING_OUTPUT_DIR"] = str(test_paths.root / "ab_testing")
    env["WORKFLOW_RUNTIME_DIR"] = str(test_paths.root / "workflow_runtime")
    env["TRADER_RUNTIME_DIR"] = str(test_paths.root / "trader_runtime")
    env["TRADER_ARTIFACTS_DIR"] = str(test_paths.root / "trader_artifacts")
    env["PER_SYMBOL_QUALITY_REPORT_DIR"] = str(test_paths.root / "per_symbol_quality_reports")
    env["OPTIMIZER_OUTPUT_DIR"] = str(test_paths.root / "optimizers")
    env["INDICATOR_CACHE_DIR"] = str(test_paths.root / "indicators")
    env["GENERATED_TRADE_PARAMS_DIR"] = str(test_paths.root / "trade_params")
    
    all_summary_failures = []
    results = {}
    timings = {}
    ui_split_details = []
    t0_total = time.time()

    if not ui_only:
        t0 = time.time()
        lint_rc, lint_summaries = run_phase0c_boundary_lint()
        timings['boundary_lint'] = time.time() - t0
        results['boundary_lint'] = lint_rc
        if lint_summaries:
            all_summary_failures.append("--- Phase 0c Boundary Lint ---")
            all_summary_failures.extend(lint_summaries)

        if lint_rc != 0:
            timings['total'] = time.time() - t0_total
            print_results_summary(results, all_summary_failures, timings)
            sys.exit(1)
    
    # ── Shared command builders ──
    backend_selector_args = [arg for arg in selector_args if not _is_ui_selector(arg)]
    ui_selector_args = [arg for arg in selector_args if _is_ui_selector(arg)]
    backend_priority_selectors = [
        selector for selector in priority_selectors
        if not _is_ui_selector(selector)
    ]
    run_backend = not ui_only and (not selector_args or bool(backend_selector_args))
    run_ui = not backend_only and (not selector_args or bool(ui_selector_args))

    if selected_ui_shards and not run_ui:
        print("Error: --shards is only valid when UI tests are running")
        sys.exit(2)
    if selected_ui_shards and ui_selector_args:
        print("Error: --shards cannot be combined with explicit UI test selectors")
        sys.exit(2)
    if selected_backend_shard is not None and not run_backend:
        print("Error: --backend-shard is only valid when backend tests are running")
        sys.exit(2)
    if selected_backend_shard is not None and ui_selector_args:
        print(
            "Error: --backend-shard cannot be combined with explicit UI test selectors"
        )
        sys.exit(2)
    if selected_backend_shard is not None and backend_selector_args:
        print(
            "Error: --backend-shard cannot be combined with explicit backend test selectors"
        )
        sys.exit(2)

    if run_backend and (
        selected_backend_shard is not None or not backend_selector_args
    ):
        try:
            _validate_backend_file_shards_cover_all_tests(
                _BACKEND_FILE_SHARDS,
                _BACKEND_DIR,
            )
            if selected_backend_shard is not None:
                _validate_backend_priority_selectors_assigned_to_shard_one(
                    backend_priority_selectors,
                    _BACKEND_FILE_SHARDS,
                )
        except ValueError as exc:
            print(f"Error: {exc}")
            sys.exit(2)

    timing = TimingRecording.start(
        _REPOSITORY_ROOT, test_paths.root / "shard_timing",
        _complete_suites(
            backend=run_backend and selected_backend_shard is None,
            ui=run_ui and not selected_ui_shards,
            selectors=selector_args,
            pytest_options=pytest_option_args,
            coverage=coverage_enabled,
        ),
    )
    backend_cmd = _build_backend_test_command(
        backend_selector_args,
        pytest_option_args,
        selected_backend_shard,
        backend_priority_selectors,
    ) + timing.arguments(Suite.BACKEND, "main")
    backend_env = env
    if coverage_enabled:
        os.makedirs("out/tests/coverage", exist_ok=True)
        backend_cmd += [
            "--cov=src",
            "--cov-report=term-missing:skip-covered",
            "--cov-report=xml:out/tests/coverage/coverage.xml",
        ]

    if ui_selector_args:
        # User passed explicit UI test paths — run as a single shard
        ui_cmds = [[sys.executable, "-m", "pytest"] + ui_selector_args + pytest_option_args]
    else:
        ui_cmds = []
        if run_ui:
            # Use duration-balanced file shards
            try:
                _validate_ui_file_shards_cover_all_tests(_UI_FILE_SHARDS, _UI_DIR)
                ui_file_shards = (
                    _select_ui_file_shards(_UI_FILE_SHARDS, selected_ui_shards)
                    if selected_ui_shards
                    else _UI_FILE_SHARDS
                )
            except ValueError as exc:
                print(f"Error: {exc}")
                sys.exit(2)
            ui_cmds = _build_file_shard_commands(
                ui_file_shards,
                _UI_DIR,
                pytest_option_args,
                include_unassigned=not selected_ui_shards,
            )
            ui_cmds = [
                command + timing.arguments(Suite.UI, str(number))
                for number, command in enumerate(ui_cmds, 1)
            ]
        
    ui_env = env.copy()
    ui_env["HISTORICAL_DATA_DIR"] = ui_data_dir
    ui_env["ANALYZER_DB_DIR"] = ui_data_dir
    ui_env["PORTFOLIO_PREFS_DB_DIR"] = ui_data_dir
    ui_env.pop("PORTFOLIO_PREFS_DB_PATH", None)
    ui_env.pop("ANALYZER_DB_PATH", None)
    ui_env["STOCK_DASHBOARD_TEST_SERVER_SIGNAL_CONFIG_DIR"] = str(
        test_paths.ui_server_signal_config_dir
    )
    ui_env["STOCK_DASHBOARD_TEST_SERVER_TRADER_RUNTIME_DIR"] = str(
        test_paths.ui_server_trader_runtime_dir
    )
    ui_env["SIGNAL_CONFIG_STORE_DIR"] = os.path.join(
        os.path.dirname(ui_data_dir),
        "signal_configs",
    )

    priority_groups = [
        (kind, selectors)
        for kind, selectors in _group_priority_selectors(priority_selectors)
        if (kind == 'ui' and run_ui) or (kind == 'backend' and run_backend)
        if not (
            kind == 'backend'
            and selected_backend_shard is not None
            and selected_backend_shard != 1
        )
    ]

    if priority_groups:
        print("\n" + "=" * 60)
        print("RUNNING PRIORITY TESTS")
        print("=" * 60)

        t0_priority = time.time()
        priority_failures: list[str] = []
        priority_rc = 0
        has_priority_ui = any(kind == 'ui' for kind, _ in priority_groups)

        if has_priority_ui:
            install_playwright_browsers()

        priority_ctx = server_manager(ui_data_dir) if has_priority_ui else contextlib.nullcontext()
        with priority_ctx:
            for index, (kind, selectors) in enumerate(priority_groups, start=1):
                label = f"PRIORITY {'UI' if kind == 'ui' else 'BACKEND'} GROUP {index}"
                print("\n" + "-" * 60)
                print(label)
                print("-" * 60)
                cmd = [sys.executable, "-m", "pytest"] + selectors + pytest_option_args
                # Priority backend tests are deselected from the main run, so
                # their timings come from here. Priority UI tests run again.
                if kind == 'backend':
                    cmd += timing.arguments(Suite.BACKEND, f"priority-{index}")
                run_env = _build_ui_test_env(ui_env) if kind == 'ui' else env
                rc, summaries, output = run_command_streaming(cmd, run_env)
                if kind == 'ui':
                    rc = normalize_ui_split_return_code(rc, output)
                if summaries:
                    priority_failures.extend(summaries)
                if rc != 0:
                    priority_rc = rc
                    break

        timings['priority'] = time.time() - t0_priority
        results['priority'] = priority_rc
        if priority_failures:
            all_summary_failures.append("--- Priority Tests ---")
            all_summary_failures.extend(priority_failures)

        if priority_rc != 0:
            timings['total'] = time.time() - t0_total
            print_results_summary(results, all_summary_failures, timings)
            sys.exit(1)

    # ══════════════════════════════════════════════════════════
    # Parallel execution (--parallel)
    # ══════════════════════════════════════════════════════════
    if parallel:
        if run_backend and run_ui:
            print("\n" + "=" * 60)
            print("RUNNING BACKEND + UI TESTS IN PARALLEL")
            print("=" * 60)
        elif run_backend:
            print("\n" + "=" * 60)
            print("RUNNING BACKEND TESTS")
            print("=" * 60)
        elif run_ui:
            print("\n" + "=" * 60)
            print("RUNNING UI TESTS")
            print("=" * 60)

        if run_ui:
            install_playwright_browsers()

        collected = {}

        def _drain(name, proc, t0):
            if stream_output:
                out = _stream_shard_output(name, proc)
            else:
                out, _ = proc.communicate()
            collected[name] = (proc.returncode, out, time.time() - t0)

        # Limit concurrent UI shards.  With only ~4 shards we can safely
        # run at least 2 in parallel even on a small CI runner (2 cores).
        _total_cores = os.cpu_count() or 1
        _max_ui_workers = _resolve_ui_worker_count(_total_cores, len(ui_cmds), run_backend)
        _ui_sem = threading.Semaphore(_max_ui_workers)

        def _run_ui_shard(name, cmd, env):
            """Acquire a slot, launch the subprocess, drain, then release."""
            _ui_sem.acquire()
            try:
                t0 = time.time()
                proc = subprocess.Popen(
                    cmd, env=env,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                )
                _drain(name, proc, t0)
            finally:
                _ui_sem.release()

        # Start server first so UI tests can begin immediately alongside backend
        ctx = server_manager(ui_data_dir) if run_ui else contextlib.nullcontext()
        with ctx:
            threads = []
            t0_ui_suite = time.time() if run_ui else None
            current_ui_env = _build_ui_test_env(ui_env) if run_ui else None

            if run_backend:
                backend_label = (
                    f"backend shard {selected_backend_shard}/{_BACKEND_SHARD_COUNT}"
                    if selected_backend_shard is not None
                    else "backend"
                )
                print(f"\nStarting {backend_label}: {' '.join(backend_cmd)}")
                t0_be = time.time()
                backend_proc = subprocess.Popen(
                    backend_cmd, env=backend_env,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                )
                be_thread = threading.Thread(target=_drain, args=("backend", backend_proc, t0_be))
                be_thread.start()
                threads.append(be_thread)

            if run_ui:
                worker_reason = f"{_max_ui_workers} workers over {_total_cores} cores"
                if os.environ.get("UI_TEST_MAX_WORKERS"):
                    worker_reason += " (UI_TEST_MAX_WORKERS override)"
                elif run_backend:
                    worker_reason += " (backend+UI parallel mode)"
                else:
                    worker_reason += " (UI-only mode)"
                print(f"UI shards: {len(ui_cmds)}, max concurrent: {worker_reason}")
                for idx, cmd in enumerate(ui_cmds):
                    split_label = f" (split {idx+1})" if len(ui_cmds) > 1 else ""
                    print(f"Queuing UI{split_label}: {' '.join(cmd)}")
                    thread_name = f"ui_{idx+1}" if len(ui_cmds) > 1 else "ui"
                    thread = threading.Thread(target=_run_ui_shard, args=(thread_name, cmd, current_ui_env))
                    thread.start()
                    threads.append(thread)

            for t in threads:
                t.join()

        if "backend" in collected:
            rc, output, elapsed = collected["backend"]
            if selected_backend_shard is not None:
                rc = normalize_backend_shard_return_code(rc, output)
            results["backend"] = rc
            timings["backend"] = elapsed
            if not stream_output:
                print("\n" + "=" * 60)
                print("BACKEND TEST OUTPUT")
                print("=" * 60)
                print(output)
            failures = extract_failure_summaries(output)
            if failures:
                all_summary_failures.append("--- Backend Tests ---")
                all_summary_failures.extend(failures)

        ui_keys = [k for k in collected.keys() if k.startswith("ui")]
        if ui_keys:
            if len(ui_keys) > 1:
                ui_keys.sort(key=_ui_shard_number)
                rc_final = 0
                elapsed_final = 0
                output_parts = []
                for idx, k in enumerate(ui_keys):
                    split_rc, split_out, split_el = collected[k]
                    split_rc = normalize_ui_split_return_code(split_rc, split_out)
                    if split_rc != 0: rc_final = split_rc
                    elapsed_final = max(elapsed_final, split_el)
                    output_parts.append(f"--- SPLIT {idx+1} ---\n{split_out}")
                    ui_split_details.append((f"shard {idx+1}", split_el, split_rc))
                rc = rc_final
                output = "\n".join(output_parts)
                elapsed = (time.time() - t0_ui_suite) if t0_ui_suite is not None else elapsed_final
            else:
                rc, output, elapsed = collected[ui_keys[0]]
                rc = normalize_ui_split_return_code(rc, output)
                
            results["ui"] = rc
            timings["ui"] = elapsed
            if not stream_output:
                print("\n" + "=" * 60)
                print("UI TEST OUTPUT")
                print("=" * 60)
                print(output)
            failures = extract_failure_summaries(output)
            if failures:
                all_summary_failures.append("--- UI Tests ---")
                all_summary_failures.extend(failures)

        timings["total"] = time.time() - t0_total
        _record_timings(timing, results)
        print_results_summary(results, all_summary_failures, timings, ui_split_details)

        if any(v != 0 for v in results.values() if v is not None):
            sys.exit(1)
        return

    # ══════════════════════════════════════════════════════════
    # Sequential execution (default)
    # ══════════════════════════════════════════════════════════

    # 1. Backend Tests
    print("\n" + "=" * 40)
    print("RUNNING BACKEND TESTS")
    print("=" * 40)

    if ui_only:
        print("Skipping backend tests (--ui-only)")
    elif selector_args and not backend_selector_args:
        print("Skipping backend tests (only UI tests requested)")
    else:
        t0 = time.time()
        rc, summaries, backend_output = run_command_streaming(backend_cmd, backend_env)
        if selected_backend_shard is not None:
            rc = normalize_backend_shard_return_code(rc, backend_output)
        timings["backend"] = time.time() - t0
        results["backend"] = rc
        if summaries:
            all_summary_failures.append("--- Backend Tests ---")
            all_summary_failures.extend(summaries)
        if fail_fast and rc != 0:
            timings['total'] = time.time() - t0_total
            print_results_summary(results, all_summary_failures, timings)
            sys.exit(1)

    # 2. UI Tests
    print("\n" + "=" * 40)
    print("RUNNING UI TESTS")
    print("=" * 40)

    if backend_only:
        print("Skipping UI tests (--backend-only)")
    else:
        install_playwright_browsers()
        with server_manager(ui_data_dir):
            current_ui_env = _build_ui_test_env(ui_env)
            t0 = time.time()
            rc_final = 0
            summaries = []
            for idx, cmd in enumerate(ui_cmds):
                if len(ui_cmds) > 1:
                    print(
                        f"\n>>> {_ui_shard_progress_label(idx + 1, len(ui_cmds))}",
                        flush=True,
                    )
                t0_split = time.time()
                rc, sumry, output = run_command_streaming(cmd, current_ui_env)
                split_el = time.time() - t0_split
                rc = normalize_ui_split_return_code(rc, output)
                if rc != 0: rc_final = rc
                summaries.extend(sumry)
                if len(ui_cmds) > 1:
                    ui_split_details.append((f"shard {idx+1}", split_el, rc))
                if fail_fast and rc != 0:
                    break
            timings["ui"] = time.time() - t0
            results["ui"] = rc_final
            if summaries:
                all_summary_failures.append("--- UI Tests ---")
                all_summary_failures.extend(summaries)

    timings["total"] = time.time() - t0_total
    _record_timings(timing, results)
    print_results_summary(results, all_summary_failures, timings, ui_split_details)

    if any(v != 0 for v in results.values() if v is not None):
        sys.exit(1)

if __name__ == "__main__":
    run_tests()
