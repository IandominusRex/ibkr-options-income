"""Tests for scripts/launchd.py — plist rendering + the small parsing helpers the
`status` subcommand uses.

`render_plists` is pure (no launchctl, no filesystem writes) so it's fully unit-testable;
the subprocess-driving `cmd_*` handlers (install/uninstall/start/stop/status) are exercised
live in Task 6's manual verification (which labels start/stop/uninstall touch is pinned below
against a fake `launchctl`, final review I3), the same way scripts/start.py's own supervision loop
is — see tests/test_start_launcher.py for the parallel (parser + pure-function tests only,
no mocked subprocess plumbing).
"""

from __future__ import annotations

import plistlib
import subprocess
from pathlib import Path

from scripts.launchd import render_plists


def test_render_supervisor_and_watchdog(tmp_path):
    out = render_plists(
        tmp_path, tmp_path / ".venv/bin/python", with_gateway=False, watchdog_interval=300
    )
    assert set(out) == {"com.ibkr.supervisor", "com.ibkr.watchdog"}
    sup = plistlib.loads(out["com.ibkr.supervisor"])
    assert sup["KeepAlive"] is True and sup["RunAtLoad"] is True
    assert sup["ProgramArguments"][:3] == ["/usr/bin/caffeinate", "-i", "-s"]
    assert sup["ProgramArguments"][-2:] == ["-m", "scripts.start"]
    assert sup["WorkingDirectory"] == str(tmp_path)
    wd = plistlib.loads(out["com.ibkr.watchdog"])
    assert wd["StartInterval"] == 300 and wd["ProgramArguments"][-1] == "scripts.watchdog"


def test_render_with_gateway_is_opt_in(tmp_path):
    out = render_plists(tmp_path, tmp_path / "py", with_gateway=True, watchdog_interval=300)
    gw = plistlib.loads(out["com.ibkr.gateway"])
    assert gw["KeepAlive"] is False
    # Launched through the venv python, not exec'd directly: macOS TCC blocks launchd's
    # /bin/bash from reading a script under ~/Desktop (exit 126 "Operation not permitted"),
    # while the venv python already holds that grant (the supervisor relies on it too).
    args = gw["ProgramArguments"]
    assert args[0] == str(tmp_path / "py")
    assert args[1] == "-c" and "subprocess.call" in args[2]
    assert args[-1].endswith("scripts/ibc/start_gateway.sh")


def test_control_script_exists_and_is_executable():
    p = Path(__file__).resolve().parents[1] / "ibkr"
    assert p.exists() and p.stat().st_mode & 0o111


# --- Additional coverage beyond the brief's three tests -------------------------------


def test_render_supervisor_throttle_and_workingdir_for_watchdog(tmp_path):
    out = render_plists(
        tmp_path, tmp_path / ".venv/bin/python", with_gateway=False, watchdog_interval=300
    )
    sup = plistlib.loads(out["com.ibkr.supervisor"])
    assert sup["ThrottleInterval"] == 30
    wd = plistlib.loads(out["com.ibkr.watchdog"])
    assert wd["WorkingDirectory"] == str(tmp_path)
    assert wd["RunAtLoad"] is True


def test_render_supervisor_path_includes_homebrew_bins(tmp_path):
    out = render_plists(
        tmp_path, tmp_path / ".venv/bin/python", with_gateway=False, watchdog_interval=300
    )
    sup = plistlib.loads(out["com.ibkr.supervisor"])
    path = sup["EnvironmentVariables"]["PATH"]
    assert "/opt/homebrew/bin" in path
    assert "/usr/local/bin" in path


def test_render_gateway_worksdir_and_runatload(tmp_path):
    out = render_plists(tmp_path, tmp_path / "py", with_gateway=True, watchdog_interval=60)
    gw = plistlib.loads(out["com.ibkr.gateway"])
    assert gw["WorkingDirectory"] == str(tmp_path)
    assert gw["RunAtLoad"] is True


def test_build_parser_install_with_gateway_flag():
    from scripts.launchd import _build_parser

    parser = _build_parser()
    args = parser.parse_args(["install", "--with-gateway"])
    assert args.with_gateway is True
    args2 = parser.parse_args(["install"])
    assert args2.with_gateway is False


def test_build_parser_dispatches_every_subcommand():
    from scripts.launchd import (
        _build_parser,
        cmd_install,
        cmd_start,
        cmd_status,
        cmd_stop,
        cmd_uninstall,
    )

    parser = _build_parser()
    assert parser.parse_args(["install"]).func is cmd_install
    assert parser.parse_args(["uninstall"]).func is cmd_uninstall
    assert parser.parse_args(["start"]).func is cmd_start
    assert parser.parse_args(["stop"]).func is cmd_stop
    assert parser.parse_args(["status"]).func is cmd_status


def test_parse_launchctl_print_running_with_pid():
    from scripts.launchd import _parse_launchctl_print

    sample = """
    com.ibkr.supervisor = {
        active count = 1
        path = /Users/ianlim/Library/LaunchAgents/com.ibkr.supervisor.plist
        state = running

        program = /usr/bin/caffeinate
        arguments = {
        }

        pid = 12345
        immediate reason = something
    }
    """
    state, pid = _parse_launchctl_print(sample)
    assert state == "running"
    assert pid == "12345"


def test_parse_launchctl_print_waiting_has_no_pid():
    from scripts.launchd import _parse_launchctl_print

    sample = """
    com.ibkr.watchdog = {
        active count = 0
        state = waiting
    }
    """
    state, pid = _parse_launchctl_print(sample)
    assert state == "waiting"
    assert pid is None


def test_parse_launchctl_print_unparseable_defaults_to_unknown():
    from scripts.launchd import _parse_launchctl_print

    state, pid = _parse_launchctl_print("garbage output, no such service")
    assert state == "unknown"
    assert pid is None


# --- Fix round 1: preflight (the install conflict guard) ------------------------------
#
# `./ibkr install` must refuse to run over a terminal-launched `scripts.start`, but the
# original bash-only guard only ran the check when the supervisor label wasn't already
# loaded — so a *re*-install (label already loaded from a prior `./ibkr install`) never
# caught a second, terminal-launched `scripts.start` running alongside it. The fix moves
# the decision into Python (`conflicting_scripts_start_pids`, a pure function) so it can be
# unit-tested against fake pgrep/ps/launchctl output — no real subprocess call in any test
# below.


def test_parse_pgrep_pids_basic():
    from scripts.launchd import _parse_pgrep_pids

    assert _parse_pgrep_pids("123\n456\n") == [123, 456]


def test_parse_pgrep_pids_ignores_blank_lines_and_garbage():
    from scripts.launchd import _parse_pgrep_pids

    assert _parse_pgrep_pids("\n123\n\nnotapid\n") == [123]


def test_parse_pgrep_pids_empty_output_is_no_pids():
    from scripts.launchd import _parse_pgrep_pids

    assert _parse_pgrep_pids("") == []


def test_parse_ps_ppid_map_skips_header():
    from scripts.launchd import _parse_ps_ppid_map

    text = "  PID  PPID\n   100     1\n   101   100\n   999     1\n"
    assert _parse_ps_ppid_map(text) == {100: 1, 101: 100, 999: 1}


def test_parse_ps_ppid_map_empty_output():
    from scripts.launchd import _parse_ps_ppid_map

    assert _parse_ps_ppid_map("") == {}


def test_parse_launchctl_print_job_pid_present():
    from scripts.launchd import _parse_launchctl_print_job_pid

    text = "com.ibkr.supervisor = {\n\tstate = running\n\tpid = 22138\n}\n"
    assert _parse_launchctl_print_job_pid(text) == 22138


def test_parse_launchctl_print_job_pid_absent_when_not_loaded():
    from scripts.launchd import _parse_launchctl_print_job_pid

    assert _parse_launchctl_print_job_pid("") is None
    assert _parse_launchctl_print_job_pid("Could not find service") is None


def test_descendants_multi_level_tree():
    from scripts.launchd import _descendants

    # 100 -> 101 -> 102 ; 100 -> 103 ; 999 unrelated (parented under a different pid, 1).
    ppid_map = {101: 100, 102: 101, 103: 100, 999: 1}
    assert _descendants(100, ppid_map) == {100, 101, 102, 103}


def test_descendants_leaf_pid_is_just_itself():
    from scripts.launchd import _descendants

    assert _descendants(50, {}) == {50}


def test_conflicting_pids_no_label_with_stray():
    from scripts.launchd import conflicting_scripts_start_pids

    # Supervisor label not loaded at all (job_pid=None) -- there is no launchd-managed tree
    # to exclude, so any pgrep match for "scripts.start" is a stray.
    assert conflicting_scripts_start_pids([555], None, {}) == [555]


def test_conflicting_pids_label_loaded_only_its_own_tree():
    from scripts.launchd import conflicting_scripts_start_pids

    # job pid 100 (the supervisor label's own pid per `launchctl print`) plus 101, its own
    # child (the caffeinate/python pair, in whichever direction the OS actually parents
    # them) -- both belong to the launchd-managed tree, so this is not a conflict.
    ppid_map = {101: 100}
    assert conflicting_scripts_start_pids([100, 101], 100, ppid_map) == []


def test_conflicting_pids_label_loaded_plus_a_stray():
    from scripts.launchd import conflicting_scripts_start_pids

    # Same launchd-managed tree as above, but pgrep also found a third pid (777) that is
    # NOT a descendant of the job pid -- a second, terminal-launched scripts.start running
    # alongside the (already-loaded) launchd-managed one. This is exactly the case the
    # original bash-only guard could never catch on a re-install.
    ppid_map = {101: 100}
    assert conflicting_scripts_start_pids([100, 101, 777], 100, ppid_map) == [777]


def test_build_parser_preflight_dispatches():
    from scripts.launchd import _build_parser, cmd_preflight

    parser = _build_parser()
    assert parser.parse_args(["preflight"]).func is cmd_preflight


# --- final review I3: stop/start/restart never touch the watchdog --------------------------
#
# `./ibkr stop` used to bootout every installed label, com.ibkr.watchdog included — so a
# stopped stack was exactly the state the out-of-process watchdog exists to alert on, and it
# was never running to do so. Ruling: stop/start/restart act on the supervisor (and gateway,
# if installed) only; the watchdog is loaded/unloaded solely by install/uninstall.


def _fake_launchctl(monkeypatch):
    import argparse
    import subprocess

    import scripts.launchd as launchd

    calls: list[list[str]] = []

    def fake_run(argv, *a, **k):
        calls.append(list(argv))
        # `launchctl print` fails (label not loaded) so stop's unload-wait returns at once.
        rc = 1 if argv[:2] == ["launchctl", "print"] else 0
        return subprocess.CompletedProcess(argv, rc, stdout="", stderr="")

    def fake_stop_gateway():
        calls.append(["<stop gateway group>"])
        return True, "stopped (pid=4242)"

    def fake_wait_port():
        calls.append(["<wait gateway port>"])
        return True, "API port 4002 accepting connections"

    monkeypatch.setattr(launchd.subprocess, "run", fake_run)
    monkeypatch.setattr(
        launchd,
        "_installed_labels",
        lambda: [launchd.LABEL_SUPERVISOR, launchd.LABEL_WATCHDOG, launchd.LABEL_GATEWAY],
    )
    # The real ones reach src/ops/gateway_control.py (signals, launchctl, a port probe).
    monkeypatch.setattr(launchd, "_stop_loaded_gateway", fake_stop_gateway)
    monkeypatch.setattr(launchd, "_wait_for_gateway_port", fake_wait_port)
    return launchd, calls, argparse.Namespace()


def _touched(calls: list[list[str]]) -> set[str]:
    return {arg.rsplit("/", 1)[-1] for argv in calls for arg in argv if "com.ibkr." in arg}


def test_stop_leaves_the_watchdog_loaded(monkeypatch):
    launchd, calls, ns = _fake_launchctl(monkeypatch)
    assert launchd.cmd_stop(ns) == 0
    assert all(argv[:2] in (["launchctl", "bootout"], ["launchctl", "print"]) for argv in calls)
    assert _touched(calls) == {launchd.LABEL_SUPERVISOR, launchd.LABEL_GATEWAY}


def test_start_does_not_kickstart_the_watchdog(monkeypatch):
    launchd, calls, ns = _fake_launchctl(monkeypatch)
    assert launchd.cmd_start(ns) == 0
    assert _touched(calls) == {launchd.LABEL_SUPERVISOR, launchd.LABEL_GATEWAY}


def test_uninstall_still_removes_the_watchdog(monkeypatch, tmp_path):
    launchd, calls, ns = _fake_launchctl(monkeypatch)
    monkeypatch.setattr(launchd, "LAUNCH_AGENTS_DIR", tmp_path)
    assert launchd.cmd_uninstall(ns) == 0
    assert launchd.LABEL_WATCHDOG in _touched(calls)


def test_stop_waits_until_the_label_is_actually_unloaded(monkeypatch):
    """`launchctl bootout` returns before launchd has finished tearing the job down (the
    supervisor spends up to STOP_GRACE_SECONDS stopping its daemons). `./ibkr restart` runs
    `start` straight after, and a `bootstrap` issued while the old job is still being removed
    fails with "Bootstrap failed: 5: Input/output error" — observed live during the final
    review's C1 verification (2026-09-30). `stop` must not return until the label is gone."""
    launchd, calls, ns = _fake_launchctl(monkeypatch)
    polls = {"n": 0}

    def fake_is_loaded(label):
        polls["n"] += 1
        return polls["n"] < 3  # still loaded for the first two polls

    monkeypatch.setattr(launchd, "_is_loaded", fake_is_loaded)
    monkeypatch.setattr(launchd.time, "sleep", lambda s: None)
    assert launchd.cmd_stop(ns) == 0
    assert polls["n"] >= 3


def test_stop_reports_failure_if_a_label_never_unloads(monkeypatch):
    launchd, calls, ns = _fake_launchctl(monkeypatch)
    monkeypatch.setattr(launchd, "_is_loaded", lambda label: True)
    monkeypatch.setattr(launchd, "BOOTOUT_WAIT_SECONDS", 0.0)
    monkeypatch.setattr(launchd.time, "sleep", lambda s: None)
    assert launchd.cmd_stop(ns) == 1


def test_start_restarts_a_loaded_gateway_without_kickstart_k(monkeypatch):
    """`kickstart -k` on the gateway relaunches while the old JVM is still exiting;
    start_gateway.sh's duplicate guard then starts nothing and Gateway is left down
    (2026-10-02). A loaded gateway must go through the stop-wait-start path instead."""
    launchd, calls, ns = _fake_launchctl(monkeypatch)
    monkeypatch.setattr(launchd, "_is_loaded", lambda label: label == launchd.LABEL_GATEWAY)
    restarted: list[bool] = []

    def fake_restart():
        restarted.append(True)
        return True, "API port 4002 accepting connections"

    monkeypatch.setattr(launchd, "_restart_loaded_gateway", fake_restart)
    assert launchd.cmd_start(ns) == 0
    assert restarted == [True]
    gateway_kickstarts = [
        argv
        for argv in calls
        if argv[:2] == ["launchctl", "kickstart"] and argv[-1].endswith(launchd.LABEL_GATEWAY)
    ]
    assert gateway_kickstarts == []


def test_start_reports_a_failed_gateway_restart(monkeypatch):
    launchd, calls, ns = _fake_launchctl(monkeypatch)
    monkeypatch.setattr(launchd, "_is_loaded", lambda label: label == launchd.LABEL_GATEWAY)
    monkeypatch.setattr(launchd, "_restart_loaded_gateway", lambda: (False, "port never opened"))
    assert launchd.cmd_start(ns) == 1


# --- 2026-10-09: `./ibkr restart` left Gateway down until it was run a second time ----------
#
# `stop` booted the gateway label out, and bootout returns once the job's own pid exits — the
# Gateway JVM (a grandchild in the job's process group) was still shutting down. `start` then
# bootstrapped the plist, start_gateway.sh's duplicate-instance guard saw the dying JVM and
# exited 0, and `start` printed "ok (reloaded)" for a Gateway that never came up. The second
# restart worked only because by then nothing was left running.


def test_stop_stops_the_gateway_group_before_bootout(monkeypatch):
    launchd, calls, ns = _fake_launchctl(monkeypatch)
    loaded = {launchd.LABEL_SUPERVISOR: False, launchd.LABEL_GATEWAY: True}

    def fake_bootout(label):
        calls.append(["launchctl", "bootout", label])
        loaded[label] = False

    monkeypatch.setattr(launchd, "_is_loaded", lambda label: loaded[label])
    monkeypatch.setattr(launchd, "_bootout", fake_bootout)
    assert launchd.cmd_stop(ns) == 0
    gw = calls.index(["<stop gateway group>"])
    assert calls[gw + 1] == ["launchctl", "bootout", launchd.LABEL_GATEWAY]


def test_stop_skips_the_group_stop_when_the_gateway_is_not_loaded(monkeypatch):
    launchd, calls, ns = _fake_launchctl(monkeypatch)
    assert launchd.cmd_stop(ns) == 0
    assert ["<stop gateway group>"] not in calls


def test_stop_fails_when_the_gateway_group_will_not_die(monkeypatch):
    launchd, calls, ns = _fake_launchctl(monkeypatch)
    loaded = {launchd.LABEL_SUPERVISOR: False, launchd.LABEL_GATEWAY: True}

    def fake_bootout(label):
        loaded[label] = False

    monkeypatch.setattr(launchd, "_is_loaded", lambda label: loaded[label])
    monkeypatch.setattr(launchd, "_bootout", fake_bootout)
    monkeypatch.setattr(
        launchd, "_stop_loaded_gateway", lambda: (False, "process group still alive")
    )
    # Non-zero, so `./ibkr restart` (set -e) never bootstraps over a Gateway that is still up.
    assert launchd.cmd_stop(ns) == 1


def _kickstart_fails_unloaded(monkeypatch, launchd, calls):
    """kickstart of an unloaded label fails, forcing `start` down the bootstrap path."""

    def fake_run(argv, *a, **k):
        calls.append(list(argv))
        rc = 113 if argv[1] == "kickstart" else 0
        return subprocess.CompletedProcess(argv, rc, stdout="", stderr="")

    monkeypatch.setattr(launchd, "_is_loaded", lambda label: False)
    monkeypatch.setattr(launchd.subprocess, "run", fake_run)


def test_start_waits_for_the_gateway_port_after_a_bootstrap(monkeypatch):
    launchd, calls, ns = _fake_launchctl(monkeypatch)
    _kickstart_fails_unloaded(monkeypatch, launchd, calls)
    assert launchd.cmd_start(ns) == 0
    gw_bootstrap = [c for c in calls if c[:2] == ["launchctl", "bootstrap"]][-1]
    assert gw_bootstrap[-1].endswith(f"{launchd.LABEL_GATEWAY}.plist")
    assert calls[-1] == ["<wait gateway port>"]


def test_start_fails_when_a_bootstrapped_gateway_never_opens_its_port(monkeypatch):
    launchd, calls, ns = _fake_launchctl(monkeypatch)
    _kickstart_fails_unloaded(monkeypatch, launchd, calls)
    monkeypatch.setattr(
        launchd, "_wait_for_gateway_port", lambda: (False, "port 4002 not accepting")
    )
    assert launchd.cmd_start(ns) == 1


# --- O-7: restart validates the config before it stops anything ------------------------------
#
# A bad config/spreads.yaml made `stop` raise (the gateway restarter read get_config()), `set -e`
# skipped `start`, and every service stayed stopped. `restart` now runs `check-config` first and
# refuses with nothing stopped; once the config loads it starts even after a failed stop (R-1).
# Only a config that does not load refuses; a mistyped feature block only warns (R-2).


def test_check_config_reports_a_bad_file_and_fails(monkeypatch, capsys):
    import scripts.launchd as launchd

    def boom():
        raise ValueError("spreads: bad")

    monkeypatch.setattr("src.common.config.get_config", boom)
    assert launchd.main(["check-config"]) == 1
    err = capsys.readouterr().err
    assert "config error:" in err and "spreads: bad" in err


def test_check_config_passes_and_only_warns_on_a_bad_feature_block(monkeypatch, capsys):
    import scripts.launchd as launchd

    monkeypatch.setattr("src.common.config.get_config", lambda: object())
    monkeypatch.setattr("src.execution.approval.sizing_config_errors", lambda: ["regime: x"])
    monkeypatch.setattr("src.engine.premium_trial.config_error", lambda: None)
    monkeypatch.setattr("src.engine.vrp_lane.config_error", lambda: None)
    assert launchd.main(["check-config"]) == 0
    out = capsys.readouterr().out
    assert "warning: regime: x" in out
    assert "config ok" in out
    # The VRP lane's module exists (Section C) and its block loads: no warning of its own.
    assert "could not check" not in out and "vrp_lane" not in out


def test_check_config_a_checker_that_crashes_only_warns(monkeypatch, capsys):
    import scripts.launchd as launchd

    def crash():
        raise RuntimeError("cannot say")

    monkeypatch.setattr("src.common.config.get_config", lambda: object())
    monkeypatch.setattr("src.execution.approval.sizing_config_errors", crash)
    monkeypatch.setattr("src.engine.premium_trial.config_error", lambda: "trial: bad")
    monkeypatch.setattr("src.engine.vrp_lane.config_error", lambda: None)
    assert launchd.main(["check-config"]) == 0
    out = capsys.readouterr().out
    assert "warning: sizing: could not check (cannot say)" in out
    assert "warning: premium_trial: trial: bad" in out
    assert "config ok" in out


def test_check_config_reads_the_vrp_lane_checker_when_the_module_exists(monkeypatch, capsys):
    import sys
    import types

    import scripts.launchd as launchd

    monkeypatch.setattr("src.common.config.get_config", lambda: object())
    monkeypatch.setattr("src.execution.approval.sizing_config_errors", lambda: [])
    monkeypatch.setattr("src.engine.premium_trial.config_error", lambda: None)
    monkeypatch.setitem(
        sys.modules, "src.engine.vrp_lane", types.SimpleNamespace(config_error=lambda: "lane: bad")
    )
    assert launchd.main(["check-config"]) == 0
    out = capsys.readouterr().out
    assert "warning: vrp_lane: lane: bad" in out and "config ok" in out


def test_check_config_warns_when_a_built_module_misses_a_dependency(monkeypatch, capsys):
    import sys
    import types

    import scripts.launchd as launchd

    def broken():
        raise ModuleNotFoundError("No module named 'nope'", name="nope")

    monkeypatch.setattr("src.common.config.get_config", lambda: object())
    monkeypatch.setattr("src.execution.approval.sizing_config_errors", lambda: [])
    monkeypatch.setattr("src.engine.premium_trial.config_error", lambda: None)
    monkeypatch.setitem(
        sys.modules, "src.engine.vrp_lane", types.SimpleNamespace(config_error=broken)
    )
    assert launchd.main(["check-config"]) == 0
    assert "warning: vrp_lane: could not check" in capsys.readouterr().out


def _ibkr_text() -> str:
    return (Path(__file__).resolve().parents[1] / "ibkr").read_text()


def _restart_branch() -> str:
    text = _ibkr_text()
    start = text.index("  restart)")
    return text[start : text.index(";;", start)]


def test_restart_checks_the_config_before_stopping():
    branch = _restart_branch()
    assert "check-config" in branch and "launchd stop" in branch
    assert branch.index("check-config") < branch.index("launchd stop")
    assert "exit 1" in branch[: branch.index("launchd stop")]


def test_restart_still_starts_after_a_failed_stop():
    branch = _restart_branch()
    stop_line = next(line for line in branch.splitlines() if "launchd stop" in line)
    assert "||" in stop_line
    assert branch.index(stop_line) < branch.index("exec")
    assert "launchd start" in branch[branch.index("exec") :]


def _run_restart(tmp_path, statuses: dict[str, int]):
    """Run a copy of ./ibkr restart against a stub interpreter that only logs its argv.

    Nothing real runs: the stub stands in for .venv/bin/python, so no launchctl, no service.
    """
    import os
    import shutil
    import stat
    import subprocess

    shutil.copy(Path(__file__).resolve().parents[1] / "ibkr", tmp_path / "ibkr")
    py = tmp_path / ".venv" / "bin" / "python"
    py.parent.mkdir(parents=True)
    log = tmp_path / "calls.log"
    py.write_text(
        "#!/bin/sh\n"
        f'echo "$@" >> "{log}"\n'
        'case "$*" in\n'
        f"  *check-config*) exit {statuses.get('check-config', 0)} ;;\n"
        f'  *" stop"*) exit {statuses.get("stop", 0)} ;;\n'
        f'  *" start"*) exit {statuses.get("start", 0)} ;;\n'
        "esac\nexit 0\n"
    )
    py.chmod(py.stat().st_mode | stat.S_IXUSR)
    r = subprocess.run(
        ["bash", str(tmp_path / "ibkr"), "restart"],
        capture_output=True,
        text=True,
        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
    )
    calls = log.read_text().splitlines() if log.exists() else []
    return r, calls


def test_restart_script_refuses_and_stops_nothing_on_a_bad_config(tmp_path):
    r, calls = _run_restart(tmp_path, {"check-config": 1})
    assert r.returncode == 1
    assert calls == ["-m scripts.launchd check-config"]
    assert "restart refused" in r.stderr and "nothing was stopped" in r.stderr


def test_restart_script_starts_even_when_stop_fails(tmp_path):
    r, calls = _run_restart(tmp_path, {"stop": 1, "start": 3})
    assert calls == [
        "-m scripts.launchd check-config",
        "-m scripts.launchd stop",
        "-m scripts.launchd start",
    ]
    assert r.returncode == 3
    assert "starting anyway" in r.stderr


def test_restart_script_runs_check_stop_start_in_order(tmp_path):
    r, calls = _run_restart(tmp_path, {})
    assert r.returncode == 0
    assert [c.split()[-1] for c in calls] == ["check-config", "stop", "start"]


# --- O-7: stop never depends on a valid config -----------------------------------------------


def test_stop_needs_no_valid_config(monkeypatch):
    import scripts.launchd as real_launchd
    import src.common.config as config_mod
    import src.ops.gateway_control as gateway_control

    real_stop_gateway = real_launchd._stop_loaded_gateway
    launchd, calls, ns = _fake_launchctl(monkeypatch)
    built: list[tuple[object, int]] = []

    class FakeRestarter:
        def __init__(self, cfg, *, port, **kwargs):
            built.append((cfg, port))

        def stop(self):
            calls.append(["<restarter stop>"])
            return True, "stopped"

    def no_config():
        raise ValueError("spreads: bad")

    # Put the real _stop_loaded_gateway -> _gateway_restarter path back (the helper fakes it).
    monkeypatch.setattr(launchd, "_stop_loaded_gateway", real_stop_gateway)
    monkeypatch.setattr(config_mod, "get_config", no_config)
    monkeypatch.setattr(gateway_control, "GatewayRestarter", FakeRestarter)
    loaded = {launchd.LABEL_SUPERVISOR: False, launchd.LABEL_GATEWAY: True}
    monkeypatch.setattr(launchd, "_is_loaded", lambda label: loaded[label])
    monkeypatch.setattr(launchd, "_bootout", lambda label: loaded.__setitem__(label, False))
    assert launchd.cmd_stop(ns) == 0
    assert ["<restarter stop>"] in calls
    assert len(built) == 1
    assert isinstance(built[0][0], config_mod.GatewayRecoveryCfg)


def test_the_fallback_reads_the_paper_port_when_settings_is_unreadable(monkeypatch):
    import scripts.launchd as launchd
    import src.common.config as config_mod

    def unreadable(name):
        raise FileNotFoundError(name)

    # LIVE_TRADING comes from the environment (the operator's .env is not this test's business).
    monkeypatch.setenv("LIVE_TRADING", "false")
    monkeypatch.setattr(config_mod, "_load_yaml", unreadable)
    assert launchd._fallback_port() == config_mod.IBKRCfg().paper_port
    assert isinstance(launchd._fallback_recovery_cfg(), config_mod.GatewayRecoveryCfg)


def test_the_fallback_port_follows_live_trading_and_the_ibkr_block_alone(monkeypatch):
    import scripts.launchd as launchd
    import src.common.config as config_mod

    monkeypatch.setattr(
        config_mod,
        "_load_yaml",
        lambda name: {"ibkr": {"paper_port": 4002, "live_port": 4001}, "spreads": "not read"},
    )
    monkeypatch.setenv("LIVE_TRADING", "false")
    assert launchd._fallback_port() == 4002
    monkeypatch.setenv("LIVE_TRADING", "true")
    assert launchd._fallback_port() == 4001
