"""launchd agent management for the paper-trading stack (scan-loop remediation Task 6).

Three agents, all built with ``plistlib.dumps`` (no string templates, so quoting a repo
path with a space in it — this one lives under ``~/Desktop/IBKR Investments`` — is never a
hand-rolled XML-escaping problem):

- ``com.ibkr.supervisor`` — ``caffeinate -i -s <venv-python> -m scripts.start``. Keeps the
  whole supervised process tree (approval service, monitor, API, research worker, EOD
  scheduler — see ``scripts/start.py``) alive with ``KeepAlive``, and prevents idle/system
  sleep from freezing it mid-session (2026-09-11's research-worker sleep incident — see
  ``ARCHITECTURE.md``'s troubleshooting table) whenever the Mac is on AC power. launchd only
  has to keep *this one process* alive; ``scripts.start`` supervises everything under it.
- ``com.ibkr.watchdog`` — ``<venv-python> -m scripts.watchdog``, run every
  ``watchdog.interval_seconds`` (default 300) via ``StartInterval``, entirely outside the
  supervisor's process tree (see ``src/ops/watchdog.py``'s module docstring for why: the
  2026-09-15..22 outage went unnoticed because the only alerting lived in the stack that had
  stopped).
- ``com.ibkr.gateway`` — opt-in (``./ibkr install --with-gateway``), launches IB Gateway via
  IBC (``scripts/ibc/start_gateway.sh``). ``KeepAlive`` is deliberately ``false`` — IBC owns
  Gateway's own restart cycle (including the mandatory Sunday cold restart), so launchd
  restarting the wrapper script over IBC's back would just fight it.

The Python interpreter used in every plist is the repo's own ``.venv/bin/python`` — an
*unresolved* symlink chain (``.venv/bin/python -> python3.12 -> .../Python.framework/...``).
Do **not** call ``Path.resolve()`` on it: resolving through to the framework binary changes
``sys.prefix`` away from the venv (verified empirically during this task — the resolved
binary reports ``sys.prefix`` as the Framework path, not ``.venv``), which would drop every
third-party dependency (``ib_async``, SQLAlchemy, FastAPI, ...) off ``sys.path``. launchd
execs through symlinks itself at the OS level, same as any `exec()` — passing the plain
absolute ``.venv/bin/python`` path is both correct and sufficient.

CLI: ``install [--with-gateway]``, ``uninstall``, ``start``, ``stop``, ``status`` — see
``./ibkr`` (repo root) for the human-facing wrapper (adds the pre-install terminal-stack
guard, ``logs``, ``watchdog``, and ``autonomy`` dispatch). Every subcommand here operates on
whichever of the three labels are currently *installed* (a plist present under
``~/Library/LaunchAgents``), discovered from disk rather than requiring the caller to name
one explicitly — except that ``start``/``stop`` (and so ``./ibkr restart``) never touch
``com.ibkr.watchdog``: it is loaded only by ``install`` and unloaded only by ``uninstall``, so
a stopped stack still gets alerted on (final review I3).
"""

from __future__ import annotations

import argparse
import logging
import os
import plistlib
import re
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.common.config import GatewayRecoveryCfg
    from src.ops.gateway_control import GatewayRestarter

log = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[1]
LAUNCH_AGENTS_DIR = Path.home() / "Library" / "LaunchAgents"

LABEL_SUPERVISOR = "com.ibkr.supervisor"
LABEL_WATCHDOG = "com.ibkr.watchdog"
LABEL_GATEWAY = "com.ibkr.gateway"
ALL_LABELS = (LABEL_SUPERVISOR, LABEL_WATCHDOG, LABEL_GATEWAY)

# How long `stop` waits for launchd to finish removing a booted-out job. `launchctl bootout`
# returns before the job is fully gone (the supervisor spends up to its own STOP_GRACE_SECONDS,
# 10s, stopping its daemons), and a `bootstrap` issued meanwhile — `./ibkr restart`'s `start`
# half — fails with "Bootstrap failed: 5: Input/output error" (observed 2026-09-30).
BOOTOUT_WAIT_SECONDS = 30.0


def render_plists(
    repo: Path, python: Path, *, with_gateway: bool, watchdog_interval: int
) -> dict[str, bytes]:
    """Build every launchd agent plist as bytes, keyed by label.

    Pure — no filesystem writes, no launchctl calls. ``repo``/``python`` are taken exactly
    as given (never resolved), so the caller controls whether a symlink chain gets followed
    — see the module docstring for why the CLI passes the *unresolved* venv python path.
    """
    repo = Path(repo)
    python = Path(python)
    logs = repo / "logs"

    supervisor: dict[str, object] = {
        "Label": LABEL_SUPERVISOR,
        "ProgramArguments": [
            "/usr/bin/caffeinate",
            "-i",
            "-s",
            str(python),
            "-m",
            "scripts.start",
        ],
        "WorkingDirectory": str(repo),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 30,
        "StandardOutPath": str(logs / "launchd-supervisor.log"),
        "StandardErrorPath": str(logs / "launchd-supervisor.log"),
        # So `ollama` resolves inside scripts.start's startup probe (probe_ollama()) —
        # launchd's own default PATH doesn't include Homebrew's bin dirs.
        "EnvironmentVariables": {
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        },
    }

    watchdog: dict[str, object] = {
        "Label": LABEL_WATCHDOG,
        "ProgramArguments": [str(python), "-m", "scripts.watchdog"],
        "WorkingDirectory": str(repo),
        "RunAtLoad": True,
        "StartInterval": watchdog_interval,
        "StandardOutPath": str(logs / "watchdog.log"),
        "StandardErrorPath": str(logs / "watchdog.log"),
    }

    out = {
        LABEL_SUPERVISOR: plistlib.dumps(supervisor),
        LABEL_WATCHDOG: plistlib.dumps(watchdog),
    }

    if with_gateway:
        gateway: dict[str, object] = {
            "Label": LABEL_GATEWAY,
            # Run the script as a child of the venv python rather than exec'ing it: macOS
            # TCC refuses launchd's /bin/bash access to anything under ~/Desktop (exit 126,
            # "Operation not permitted" — 2026-10-02), while the venv python already holds
            # that grant (the supervisor relies on it). A child process inherits the
            # python's TCC attribution; an exec would not. The script path goes in argv,
            # not the -c source, so the space in the repo path needs no quoting.
            "ProgramArguments": [
                str(python),
                "-c",
                "import subprocess, sys; sys.exit(subprocess.call(['/bin/bash', sys.argv[1]]))",
                str(repo / "scripts" / "ibc" / "start_gateway.sh"),
            ],
            "WorkingDirectory": str(repo),
            "RunAtLoad": True,
            # IBC owns Gateway's own restart cycle — launchd restarting the wrapper over
            # IBC's back would fight it.
            "KeepAlive": False,
            "StandardOutPath": str(logs / "launchd-gateway.log"),
            "StandardErrorPath": str(logs / "launchd-gateway.log"),
        }
        out[LABEL_GATEWAY] = plistlib.dumps(gateway)

    return out


# --- launchctl plumbing -----------------------------------------------------------------


def _plist_path(label: str) -> Path:
    return LAUNCH_AGENTS_DIR / f"{label}.plist"


def _gui_domain() -> str:
    return f"gui/{os.getuid()}"


def _gui_target(label: str) -> str:
    return f"{_gui_domain()}/{label}"


def _is_loaded(label: str) -> bool:
    r = subprocess.run(["launchctl", "print", _gui_target(label)], capture_output=True, text=True)
    return r.returncode == 0


def _bootout(label: str) -> None:
    # Idempotent from the caller's point of view: bootout-ing a label that isn't loaded
    # just fails quietly (non-zero exit), which every caller here already ignores.
    subprocess.run(["launchctl", "bootout", _gui_target(label)], capture_output=True, text=True)


def _bootstrap(label: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["launchctl", "bootstrap", _gui_domain(), str(_plist_path(label))],
        capture_output=True,
        text=True,
    )


def _installed_labels() -> list[str]:
    return [label for label in ALL_LABELS if _plist_path(label).exists()]


def _stack_labels() -> list[str]:
    """Installed labels ``start``/``stop``/``restart`` act on: everything except the watchdog.

    Final review I3 (2026-09-30): ``stop`` used to bootout every installed label, the watchdog
    included, so a stopped stack — exactly what the out-of-process watchdog exists to alert on —
    never alerted. The watchdog is loaded/unloaded only by ``install``/``uninstall``.
    """
    return [label for label in _installed_labels() if label != LABEL_WATCHDOG]


# --- subcommands -------------------------------------------------------------------------


def cmd_install(args: argparse.Namespace) -> int:
    from src.common.config import get_config

    python = REPO_ROOT / ".venv" / "bin" / "python"
    interval = get_config().watchdog.interval_seconds
    plists = render_plists(
        REPO_ROOT, python, with_gateway=args.with_gateway, watchdog_interval=interval
    )

    LAUNCH_AGENTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPO_ROOT / "logs").mkdir(parents=True, exist_ok=True)

    ok = True
    for label, data in plists.items():
        path = _plist_path(label)
        path.write_bytes(data)
        if _is_loaded(label):
            _bootout(label)
        r = _bootstrap(label)
        if r.returncode != 0:
            ok = False
            print(f"install {label}: FAILED — {r.stderr.strip()}", file=sys.stderr)
        else:
            print(f"install {label}: ok ({path})")
    return 0 if ok else 1


def cmd_uninstall(args: argparse.Namespace) -> int:
    labels = _installed_labels()
    if not labels:
        print("No launchd agents installed.")
        return 0
    for label in labels:
        _bootout(label)
        _plist_path(label).unlink(missing_ok=True)
        print(f"uninstall {label}: ok")
    return 0


def _fallback_recovery_cfg() -> GatewayRecoveryCfg:
    """``settings.yaml -> gateway_recovery`` alone (any problem: the shipped defaults)."""
    from src.common.config import GatewayRecoveryCfg, _load_yaml

    try:
        return GatewayRecoveryCfg(**(_load_yaml("settings.yaml").get("gateway_recovery") or {}))
    except Exception:
        return GatewayRecoveryCfg()


def _fallback_port() -> int:
    """The API port from ``settings.yaml -> ibkr`` alone, live or paper by ``LIVE_TRADING``.

    ``LIVE_TRADING`` comes from the environment / ``.env`` through ``Secrets``. Any problem
    reading either: the paper port (the safe default).
    """
    from src.common.config import IBKRCfg, Secrets, _load_yaml

    try:
        ibkr = IBKRCfg(**(_load_yaml("settings.yaml").get("ibkr") or {}))
    except Exception:
        ibkr = IBKRCfg()
    try:
        live = bool(Secrets().live_trading)
    except Exception:
        live = False
    return ibkr.live_port if live else ibkr.paper_port


def _gateway_restarter() -> GatewayRestarter:
    """The gateway restarter, built even when the full config does not load (O-7).

    ``stop`` must work on a broken ``config/*.yaml`` (a bad ``spreads.yaml`` once made it
    raise, so ``./ibkr restart`` never reached ``start``): on any ``get_config()`` failure it
    logs one warning line and builds the restarter from the two settings blocks it needs.
    """
    from src.common.config import get_config
    from src.ops.gateway_control import GatewayRestarter

    try:
        cfg = get_config()
    except Exception as exc:
        log.warning(
            "full config does not load (%s); using settings.yaml gateway_recovery/ibkr alone",
            _one_line(exc),
        )
        return GatewayRestarter(_fallback_recovery_cfg(), port=_fallback_port())
    return GatewayRestarter(cfg.gateway_recovery, port=cfg.ibkr_port)


def _restart_loaded_gateway() -> tuple[bool, str]:
    """Stop-wait-start the loaded ``com.ibkr.gateway`` job (``src/ops/gateway_control.py``).

    Never ``kickstart -k`` for this label: it relaunches while the old Gateway JVM is still
    exiting, ``start_gateway.sh``'s duplicate-instance guard exits 0, and Gateway is left
    down (reproduced 2026-10-02). Unthrottled — this is the operator asking.
    """
    return _gateway_restarter().stop_and_start()


def _stop_loaded_gateway() -> tuple[bool, str]:
    """Stop the gateway job's whole process group and wait for it before ``bootout``.

    ``bootout`` alone returns once the job's own pid has exited, with the Gateway JVM (a
    grandchild in the job's group) still shutting down — so ``./ibkr restart``'s bootstrap
    ran ``start_gateway.sh`` into its duplicate-instance guard, which exits 0 and leaves
    Gateway down until a second restart (2026-10-09).
    """
    return _gateway_restarter().stop()


def _wait_for_gateway_port() -> tuple[bool, str]:
    """After a bootstrap, confirm Gateway actually came up rather than reporting ``ok`` for
    a job that hit the duplicate guard and exited."""
    return _gateway_restarter().wait_for_port()


def cmd_start(args: argparse.Namespace) -> int:
    labels = _stack_labels()
    if not labels:
        print("No launchd agents installed. Run `./ibkr install` first.", file=sys.stderr)
        return 1
    ok = True
    for label in labels:
        if label == LABEL_GATEWAY and _is_loaded(label):
            gw_ok, detail = _restart_loaded_gateway()
            print(
                f"start {label}: {'ok' if gw_ok else 'FAILED'} — {detail}",
                file=sys.stdout if gw_ok else sys.stderr,
            )
            ok = ok and gw_ok
            continue
        r = subprocess.run(
            ["launchctl", "kickstart", "-k", _gui_target(label)],
            capture_output=True,
            text=True,
        )
        if r.returncode == 0:
            print(f"start {label}: ok")
            continue
        # kickstart requires the job to already be loaded — a prior `stop` bootout's it
        # out of launchd entirely, so fall back to re-bootstrapping the on-disk plist
        # `install` wrote; RunAtLoad then starts it immediately.
        r2 = _bootstrap(label)
        if r2.returncode == 0 and label == LABEL_GATEWAY:
            gw_ok, detail = _wait_for_gateway_port()
            print(
                f"start {label}: {'ok (reloaded)' if gw_ok else 'FAILED'} — {detail}",
                file=sys.stdout if gw_ok else sys.stderr,
            )
            ok = ok and gw_ok
        elif r2.returncode == 0:
            print(f"start {label}: ok (reloaded)")
        else:
            ok = False
            print(f"start {label}: FAILED — {r2.stderr.strip()}", file=sys.stderr)
    return 0 if ok else 1


def cmd_stop(args: argparse.Namespace) -> int:
    labels = _stack_labels()
    if not labels:
        print("No launchd agents installed.")
        return 0
    ok = True
    for label in labels:
        group_err = None
        if label == LABEL_GATEWAY and _is_loaded(label):
            gw_ok, detail = _stop_loaded_gateway()
            group_err = None if gw_ok else detail
        _bootout(label)
        deadline = time.monotonic() + BOOTOUT_WAIT_SECONDS
        while _is_loaded(label) and time.monotonic() < deadline:
            time.sleep(0.5)
        if _is_loaded(label):
            ok = False
            print(f"stop {label}: still loaded after {BOOTOUT_WAIT_SECONDS:.0f}s", file=sys.stderr)
        elif group_err is not None:
            ok = False
            print(f"stop {label}: unloaded, but {group_err}", file=sys.stderr)
        else:
            print(f"stop {label}: ok")
    return 0 if ok else 1


_STATE_RE = re.compile(r"^\s*state\s*=\s*(\S+)", re.MULTILINE)
_PID_RE = re.compile(r"^\s*pid\s*=\s*(\d+)", re.MULTILINE)


def _parse_launchctl_print(output: str) -> tuple[str, str | None]:
    """Pull ``state`` and ``pid`` out of ``launchctl print``'s free-form block output.

    Returns ``("unknown", None)`` if the output doesn't look like a print block at all
    (e.g. launchctl itself errored) rather than raising — ``status`` is a best-effort
    diagnostic, never something that should crash on an unexpected launchctl version's
    output format.
    """
    m_state = _STATE_RE.search(output)
    m_pid = _PID_RE.search(output)
    state = m_state.group(1) if m_state else "unknown"
    pid = m_pid.group(1) if m_pid else None
    return state, pid


# --- preflight: the install conflict guard ------------------------------------------------
#
# `./ibkr install` must refuse to run over a terminal-launched `scripts.start` — two
# supervisors would fight over clientIds (config/settings.yaml -> ibkr.client_ids). The
# naive check ("is anything matching scripts.start running, unless the supervisor label is
# already loaded") is wrong on a *re*-install: once `com.ibkr.supervisor` is loaded, that
# check stops running altogether, so it can never catch a second, terminal-launched
# `scripts.start` started alongside an already-installed launchd agent. The fix always looks
# for "scripts.start" processes, then excludes the ones that belong to the launchd-managed
# supervisor's own process tree — its own pid (from `launchctl print`) plus every descendant
# of that pid. Any pgrep match left over is a genuine stray.
#
# Split into pure parsing/decision functions (unit-tested against fake pgrep/ps/launchctl
# text — no real subprocess call in a test) plus a thin `cmd_preflight` that gathers the real
# output and calls them, mirroring `_parse_launchctl_print`/`cmd_status`'s existing split.

_PGREP_PID_RE = re.compile(r"^\s*(\d+)\s*$")


def _parse_pgrep_pids(output: str) -> list[int]:
    """Parse ``pgrep -f ...`` output (one pid per line) into a list of ints, in the order
    given. Blank lines and anything that isn't a bare integer are ignored rather than
    raising — matches ``_parse_launchctl_print``'s "never crash on unexpected output" stance.
    """
    pids: list[int] = []
    for line in output.splitlines():
        m = _PGREP_PID_RE.match(line)
        if m:
            pids.append(int(m.group(1)))
    return pids


def _parse_ps_ppid_map(output: str) -> dict[int, int]:
    """Parse ``ps -eo pid,ppid`` output (a header row, then ``pid ppid`` per line) into
    ``{pid: ppid}``. The header line is skipped by construction — it never parses as two
    integers, so it's dropped by the same ``try/except`` every other line goes through.
    """
    ppid_map: dict[int, int] = {}
    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        try:
            pid, ppid = int(parts[0]), int(parts[1])
        except ValueError:
            continue
        ppid_map[pid] = ppid
    return ppid_map


def _parse_launchctl_print_job_pid(output: str) -> int | None:
    """Extract the supervisor label's own ``pid = N`` from ``launchctl print`` output —
    ``None`` when the label isn't loaded at all (empty/error output) or the line is missing.
    A dedicated helper rather than reusing ``_parse_launchctl_print``: that one returns
    ``pid`` as a display string (or ``"unknown"``/``None`` for ``state``/``pid``) for
    ``status``'s human-readable output; this one needs a real ``int`` (or ``None``) to feed
    ``_descendants``.
    """
    m = _PID_RE.search(output)
    return int(m.group(1)) if m else None


def _descendants(root_pid: int, ppid_map: dict[int, int]) -> set[int]:
    """``root_pid`` plus every pid transitively parented by it, per ``ppid_map``."""
    result = {root_pid}
    changed = True
    while changed:
        changed = False
        for pid, ppid in ppid_map.items():
            if ppid in result and pid not in result:
                result.add(pid)
                changed = True
    return result


def conflicting_scripts_start_pids(
    pgrep_pids: list[int], job_pid: int | None, ppid_map: dict[int, int]
) -> list[int]:
    """Pure decision: which of ``pgrep_pids`` (processes whose command line matched
    ``scripts.start``) are **not** part of the launchd-managed supervisor's own process tree.

    ``job_pid`` is ``com.ibkr.supervisor``'s own pid per ``launchctl print`` — ``None`` when
    the label isn't currently loaded at all, in which case there is no launchd-managed tree
    to exclude and every match is a stray by definition. Otherwise the excluded set is
    ``job_pid`` plus every descendant found by walking ``ppid_map`` — this covers both the
    textbook model (``caffeinate`` is the job's own pid, ``python`` is its child) and the
    reversed ancestry actually observed live during this task's verification (the job's own
    reported pid ends up running the python image, with a second, caffeinate-labelled pid
    parented under it) — either way, "job pid + its descendants" is the right closed set.
    """
    excluded: set[int] = set() if job_pid is None else _descendants(job_pid, ppid_map)
    return sorted(pid for pid in pgrep_pids if pid not in excluded)


def cmd_preflight(args: argparse.Namespace) -> int:
    """Refuse (exit 1, message on stderr) if a ``scripts.start`` process is running that
    launchd doesn't already own. Called by ``./ibkr install`` before it ever touches
    launchd; read-only itself (``pgrep``/``ps``/``launchctl print`` only — no bootstrap, no
    bootout, no kickstart)."""
    pgrep_out = subprocess.run(
        ["pgrep", "-f", "scripts.start"], capture_output=True, text=True
    ).stdout
    ps_out = subprocess.run(["ps", "-eo", "pid,ppid"], capture_output=True, text=True).stdout
    print_r = subprocess.run(
        ["launchctl", "print", _gui_target(LABEL_SUPERVISOR)], capture_output=True, text=True
    )
    print_out = print_r.stdout if print_r.returncode == 0 else ""

    strays = conflicting_scripts_start_pids(
        _parse_pgrep_pids(pgrep_out),
        _parse_launchctl_print_job_pid(print_out),
        _parse_ps_ppid_map(ps_out),
    )
    if strays:
        print(
            "stop the terminal-launched stack first (Ctrl-C) — found scripts.start "
            f"process(es) not managed by launchd: {', '.join(map(str, strays))}",
            file=sys.stderr,
        )
        return 1
    return 0


def _one_line(text: object, limit: int = 300) -> str:
    """*text* on one line (a validation error spans several), cut to *limit*."""
    line = " ".join(str(text).split()) or "unknown error"
    return line if len(line) <= limit else line[: limit - 1] + "…"


def cmd_check_config(args: argparse.Namespace) -> int:
    """Load every config file; exit 1 with the error if one does not load (O-7).

    ``./ibkr restart`` runs this before it stops anything: a config that does not load would
    make every service refuse to start, so stopping first would leave the stack down. Only a
    failing ``get_config()`` refuses (R-2); a mistyped typed feature block (sizing, the
    premium trial, the VRP lane) is printed as ``warning: <block>: <problem>`` and does not.
    """
    try:
        from src.common.config import get_config

        get_config()
    except Exception as exc:
        print(f"config error: {_one_line(exc)}", file=sys.stderr)
        return 1

    def _sizing() -> list[str]:
        from src.execution.approval import sizing_config_errors

        return list(sizing_config_errors())

    def _single(block: str, module: str) -> list[str]:
        import importlib

        problem = importlib.import_module(module).config_error()
        return [f"{block}: {problem}"] if problem else []

    # (block, checker, module that may not exist). The lane's module (Section C) is checked when it
    # is there; a tree without it is no problem.
    checkers = (
        ("sizing", _sizing, None),
        ("premium_trial", lambda: _single("premium_trial", "src.engine.premium_trial"), None),
        ("vrp_lane", lambda: _single("vrp_lane", "src.engine.vrp_lane"), "src.engine.vrp_lane"),
    )
    for block, check, may_be_missing in checkers:
        try:
            problems = check()
        except ModuleNotFoundError as exc:
            # A block whose module is not built yet is no problem; a dependency missing
            # *inside* a built module still is.
            if may_be_missing is None or exc.name != may_be_missing:
                print(f"warning: {block}: could not check ({_one_line(exc)})")
            continue
        except Exception as exc:
            print(f"warning: {block}: could not check ({_one_line(exc)})")
            continue
        for problem in problems:
            print(f"warning: {_one_line(problem)}")
    print("config ok")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    labels = _installed_labels()
    if not labels:
        print("No launchd agents installed. Run `./ibkr install` first.")
    for label in labels:
        r = subprocess.run(
            ["launchctl", "print", _gui_target(label)], capture_output=True, text=True
        )
        if r.returncode != 0:
            print(f"{label}: not loaded")
            continue
        state, pid = _parse_launchctl_print(r.stdout)
        pid_str = f" pid={pid}" if pid else ""
        print(f"{label}: {state}{pid_str}")

    print()
    print("Health checks:")
    try:
        from src.common.config import get_config
        from src.ops.watchdog import run_checks

        cfg = get_config().watchdog
        checks = run_checks(datetime.now(UTC), cfg)
        for c in checks:
            mark = "OK" if c.ok else "FAIL"
            detail = f" — {c.detail}" if c.detail else ""
            print(f"  [{mark}] {c.name}{detail}")
    except Exception as exc:  # best-effort diagnostic — status must never crash on this
        print(f"  (health checks unavailable: {exc})")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="scripts.launchd", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)

    p_install = sub.add_parser("install", help="Write + load every launchd agent plist")
    p_install.add_argument(
        "--with-gateway",
        action="store_true",
        help="Also install com.ibkr.gateway (IB Gateway via IBC)",
    )
    p_install.set_defaults(func=cmd_install)

    sub.add_parser("uninstall", help="Unload + delete every installed agent plist").set_defaults(
        func=cmd_uninstall
    )
    sub.add_parser("start", help="(Re)start every installed agent").set_defaults(func=cmd_start)
    sub.add_parser("stop", help="Stop every installed agent").set_defaults(func=cmd_stop)
    sub.add_parser(
        "status", help="Show agent state/pid plus the watchdog's own health checks"
    ).set_defaults(func=cmd_status)
    sub.add_parser(
        "preflight",
        help="Refuse (exit 1) if a scripts.start process is running that launchd doesn't own",
    ).set_defaults(func=cmd_preflight)

    sub.add_parser(
        "check-config",
        help="Load every config file; exit 1 with the error if one does not load",
    ).set_defaults(func=cmd_check_config)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
