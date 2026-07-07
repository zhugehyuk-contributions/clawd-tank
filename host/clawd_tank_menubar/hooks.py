# host/clawd_tank_menubar/hooks.py
"""Install the Clawd Tank helper script and configure client integrations."""

import json
import logging
import textwrap
import tomllib
from pathlib import Path

logger = logging.getLogger("clawd-tank.hooks")

CLAWD_DIR = Path.home() / ".clawd-tank"
NOTIFY_SCRIPT_PATH = CLAWD_DIR / "clawd-tank-notify"
CLAUDE_SETTINGS_PATH = Path.home() / ".claude" / "settings.json"
CODEX_CONFIG_PATH = Path.home() / ".codex" / "config.toml"
CODEX_NOTIFY_FORWARD_PATH = CLAWD_DIR / "codex-notify-forward.json"
CODEX_NOTIFY_FLAG = "--codex-notify"

# Standalone hook script — uses only Python stdlib, no external imports.
NOTIFY_SCRIPT = textwrap.dedent('''\
    #!/usr/bin/env python3
    """clawd-tank-notify - Hook and notify handler for Clawd Tank.

    Reads Claude Code hook payloads from stdin or Codex notify payloads from
    argv, converts them to daemon messages, and forwards them via Unix socket.
    No external dependencies.
    """

    import json
    import socket
    import subprocess
    import sys
    from pathlib import Path

    SOCKET_PATH = str(Path.home() / ".clawd-tank" / "sock")
    CODEX_FORWARD_PATH = Path.home() / ".clawd-tank" / "codex-notify-forward.json"
    CODEX_NOTIFY_FLAG = "--codex-notify"


    def codex_notify_to_message(payload):
        """Convert a Codex notify payload to a daemon message."""
        if payload.get("type") != "agent-turn-complete":
            return None

        session_id = payload.get("thread-id", "")
        cwd = payload.get("cwd", "")
        project = Path(cwd).name if cwd else "unknown"
        return {
            "event": "add",
            "hook": "Stop",
            "session_id": session_id,
            "project": project or "unknown",
            "message": "Waiting for input",
        }


    def hook_to_message(hook):
        """Convert a Claude Code hook payload to a daemon message."""
        event_name = hook.get("hook_event_name", "")
        session_id = hook.get("session_id", "")
        cwd = hook.get("cwd", "")
        project = Path(cwd).name if cwd else ""

        if event_name == "SessionStart":
            return {"event": "session_start", "session_id": session_id, "project": project}

        if event_name == "PreToolUse":
            return {"event": "tool_use", "session_id": session_id, "tool_name": hook.get("tool_name", ""), "project": project}

        if event_name == "PreCompact":
            return {"event": "compact", "session_id": session_id}

        if event_name == "Stop":
            cwd = hook.get("cwd", "")
            project = Path(cwd).name if cwd else "unknown"
            return {
                "event": "add",
                "hook": "Stop",
                "session_id": session_id,
                "project": project or "unknown",
                "message": "Waiting for input",
            }

        if event_name == "StopFailure":
            cwd = hook.get("cwd", "")
            project = Path(cwd).name if cwd else "unknown"
            message = hook.get("error", "") or hook.get("stop_reason", "") or "API error"
            return {
                "event": "add",
                "hook": "StopFailure",
                "session_id": session_id,
                "project": project or "unknown",
                "message": message,
            }

        if event_name == "Notification":
            if hook.get("notification_type") != "idle_prompt":
                return None
            cwd = hook.get("cwd", "")
            project = Path(cwd).name if cwd else "unknown"
            return {
                "event": "add",
                "hook": "Notification",
                "session_id": session_id,
                "project": project or "unknown",
                "message": hook.get("message", "Waiting for input"),
            }

        if event_name == "UserPromptSubmit":
            return {"event": "dismiss", "hook": "UserPromptSubmit", "session_id": session_id}

        if event_name == "SessionEnd":
            return {"event": "dismiss", "hook": "SessionEnd", "session_id": session_id}

        if event_name == "SubagentStart":
            return {
                "event": "subagent_start",
                "session_id": session_id,
                "agent_id": hook.get("agent_id", ""),
            }

        if event_name == "SubagentStop":
            return {
                "event": "subagent_stop",
                "session_id": session_id,
                "agent_id": hook.get("agent_id", ""),
            }

        if event_name == "session_start":
            return {"event": "session_start", "session_id": session_id, "project": project}

        if event_name == "TaskStarted":
            return {"event": "tool_use", "session_id": session_id, "tool_name": "Task", "project": project}

        if event_name == "stop":
            cwd = hook.get("cwd", "")
            project = Path(cwd).name if cwd else "unknown"
            return {
                "event": "add",
                "hook": "Stop",
                "session_id": session_id,
                "project": project or "unknown",
                "message": "Waiting for input",
            }

        if event_name == "TaskComplete":
            return {"event": "dismiss", "hook": "TaskComplete", "session_id": session_id}

        if event_name == "TurnAborted":
            cwd = hook.get("cwd", "")
            project = Path(cwd).name if cwd else "unknown"
            return {
                "event": "add",
                "hook": "TurnAborted",
                "session_id": session_id,
                "project": project or "unknown",
                "message": "Turn aborted",
            }

        return None


    def parse_payload():
        """Read either stdin hook JSON or Codex notify JSON argument."""
        if len(sys.argv) >= 3 and sys.argv[1] == CODEX_NOTIFY_FLAG:
            return sys.argv[2], json.loads(sys.argv[2]), True

        raw = sys.stdin.read()
        if not raw.strip():
            sys.exit(0)
        return raw, json.loads(raw), False


    def forward_codex_notify(raw_payload):
        """Forward the raw Codex notify payload to a pre-existing command."""
        try:
            command = json.loads(CODEX_FORWARD_PATH.read_text())
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return

        if not isinstance(command, list) or not all(isinstance(item, str) for item in command):
            return

        try:
            subprocess.run(
                command + [raw_payload],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            return


    def main():
        try:
            raw, payload, is_codex_notify = parse_payload()
        except json.JSONDecodeError:
            sys.exit(1)

        msg = codex_notify_to_message(payload) if is_codex_notify else hook_to_message(payload)

        if msg is not None:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                sock.settimeout(3.0)
                sock.connect(SOCKET_PATH)
                sock.sendall(json.dumps(msg).encode("utf-8") + b"\\n")
            except (ConnectionRefusedError, FileNotFoundError, socket.timeout):
                pass
            finally:
                sock.close()

        if is_codex_notify:
            forward_codex_notify(raw)


    if __name__ == "__main__":
        main()
''')

HOOK_COMMAND = str(NOTIFY_SCRIPT_PATH)


def _codex_notify_command() -> list[str]:
    return [HOOK_COMMAND, CODEX_NOTIFY_FLAG]

HOOKS_CONFIG = {
    "SessionStart": [
        {"hooks": [{"type": "command", "command": HOOK_COMMAND}]}
    ],
    "Stop": [
        {"hooks": [{"type": "command", "command": HOOK_COMMAND}]}
    ],
    "Notification": [
        {
            "matcher": "idle_prompt",
            "hooks": [{"type": "command", "command": HOOK_COMMAND}],
        }
    ],
    "UserPromptSubmit": [
        {"hooks": [{"type": "command", "command": HOOK_COMMAND}]}
    ],
    "PreToolUse": [
        {"hooks": [{"type": "command", "command": HOOK_COMMAND}]}
    ],
    "PreCompact": [
        {"hooks": [{"type": "command", "command": HOOK_COMMAND}]}
    ],
    "SessionEnd": [
        {"hooks": [{"type": "command", "command": HOOK_COMMAND}]}
    ],
    "SubagentStart": [
        {"hooks": [{"type": "command", "command": HOOK_COMMAND}]}
    ],
    "SubagentStop": [
        {"hooks": [{"type": "command", "command": HOOK_COMMAND}]}
    ],
}


def install_notify_script() -> None:
    """Write the standalone notify script to ~/.clawd-tank/clawd-tank-notify."""
    CLAWD_DIR.mkdir(parents=True, exist_ok=True)
    NOTIFY_SCRIPT_PATH.write_text(NOTIFY_SCRIPT, encoding="utf-8")
    NOTIFY_SCRIPT_PATH.chmod(0o755)
    logger.info("Installed hook script: %s", NOTIFY_SCRIPT_PATH)


def are_hooks_installed() -> bool:
    """Check if Claude Code settings have all required Clawd Tank hooks."""
    if not CLAUDE_SETTINGS_PATH.exists():
        return False
    try:
        settings = json.loads(CLAUDE_SETTINGS_PATH.read_text())
        hooks = settings.get("hooks", {})
        # Every hook event in HOOKS_CONFIG must be present and point to our script
        for event_name in HOOKS_CONFIG:
            if event_name not in hooks:
                return False
            found = False
            for entry in hooks[event_name]:
                for h in entry.get("hooks", []):
                    if HOOK_COMMAND in h.get("command", ""):
                        found = True
                        break
            if not found:
                return False
        return True
    except (json.JSONDecodeError, OSError):
        pass
    return False


def install_hooks() -> bool:
    """Add Clawd Tank hooks to Claude Code settings. Returns True on success."""
    CLAUDE_SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)

    if CLAUDE_SETTINGS_PATH.exists():
        try:
            settings = json.loads(CLAUDE_SETTINGS_PATH.read_text())
        except (json.JSONDecodeError, OSError):
            settings = {}
    else:
        settings = {}

    settings.setdefault("hooks", {})
    settings["hooks"].update(HOOKS_CONFIG)

    CLAUDE_SETTINGS_PATH.write_text(json.dumps(settings, indent=2) + "\n")
    logger.info("Installed hooks in %s", CLAUDE_SETTINGS_PATH)
    return True


# --- Codex CLI notify integration ---


def _read_codex_config() -> dict | None:
    if not CODEX_CONFIG_PATH.exists():
        return {}
    try:
        with CODEX_CONFIG_PATH.open("rb") as f:
            return tomllib.load(f)
    except (tomllib.TOMLDecodeError, OSError):
        return None


def _string_list(value: object) -> list[str] | None:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return None
    return value


def _save_forwarded_codex_notify(command: list[str] | None) -> None:
    if command is None:
        CODEX_NOTIFY_FORWARD_PATH.unlink(missing_ok=True)
        return
    CLAWD_DIR.mkdir(parents=True, exist_ok=True)
    CODEX_NOTIFY_FORWARD_PATH.write_text(json.dumps(command, indent=2) + "\n")


def _load_forwarded_codex_notify() -> list[str] | None:
    try:
        command = json.loads(CODEX_NOTIFY_FORWARD_PATH.read_text())
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None
    return _string_list(command)


def _toml_array(items: list[str]) -> str:
    return "[" + ", ".join(json.dumps(item) for item in items) + "]"


def _bracket_balance(fragment: str) -> int:
    balance = 0
    in_string = False
    escaped = False
    for char in fragment:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "[":
            balance += 1
        elif char == "]":
            balance -= 1
    return balance


def _update_top_level_notify(text: str, notify: list[str] | None) -> str:
    lines = text.splitlines(keepends=True)
    first_section = len(lines)
    for index, line in enumerate(lines):
        if line.lstrip().startswith("["):
            first_section = index
            break

    prelude = lines[:first_section]
    rest = lines[first_section:]
    updated: list[str] = []
    index = 0
    while index < len(prelude):
        line = prelude[index]
        left, sep, right = line.partition("=")
        if sep and left.strip() == "notify":
            balance = _bracket_balance(right)
            index += 1
            while balance > 0 and index < len(prelude):
                balance += _bracket_balance(prelude[index])
                index += 1
            continue
        updated.append(line)
        index += 1

    while updated and not updated[-1].strip():
        updated.pop()

    if notify is not None:
        if updated:
            updated.append("\n")
        updated.append(f"notify = {_toml_array(notify)}\n")

    if rest and updated and updated[-1].strip():
        updated.append("\n")

    return "".join(updated + rest)


def are_codex_notify_installed() -> bool:
    """Check if Codex notify is configured for Clawd Tank in config.toml."""
    config = _read_codex_config()
    if config is None:
        return False
    return _string_list(config.get("notify")) == _codex_notify_command()


def install_codex_notify() -> bool:
    """Install a Codex turn-complete notify command in config.toml."""
    CODEX_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)

    config = _read_codex_config()
    if config is None:
        return False

    existing_notify = _string_list(config.get("notify"))
    command = _codex_notify_command()
    if existing_notify == command:
        return True

    if existing_notify is not None:
        _save_forwarded_codex_notify(existing_notify)
    else:
        _save_forwarded_codex_notify(None)

    existing_text = ""
    if CODEX_CONFIG_PATH.exists():
        try:
            existing_text = CODEX_CONFIG_PATH.read_text()
        except OSError:
            return False

    updated = _update_top_level_notify(existing_text, command)
    if not updated:
        updated = f"notify = {_toml_array(command)}\n"
    elif not updated.endswith("\n"):
        updated += "\n"

    CODEX_CONFIG_PATH.write_text(updated)
    logger.info("Installed Codex notify command in %s", CODEX_CONFIG_PATH)
    return True


def uninstall_codex_notify() -> bool:
    """Remove the Clawd Tank Codex notify command from config.toml."""
    if not CODEX_CONFIG_PATH.exists():
        _save_forwarded_codex_notify(None)
        return True

    config = _read_codex_config()
    if config is None:
        return False

    command = _codex_notify_command()
    existing_notify = _string_list(config.get("notify"))
    if existing_notify != command:
        _save_forwarded_codex_notify(None)
        return True

    restore_notify = _load_forwarded_codex_notify()
    try:
        existing_text = CODEX_CONFIG_PATH.read_text()
    except OSError:
        return False

    updated = _update_top_level_notify(existing_text, restore_notify)
    if updated and not updated.endswith("\n"):
        updated += "\n"

    CODEX_CONFIG_PATH.write_text(updated)
    _save_forwarded_codex_notify(None)
    logger.info("Removed Codex notify command from %s", CODEX_CONFIG_PATH)
    return True


def are_codex_hooks_installed() -> bool:
    """Backward-compatible alias for older call sites."""
    return are_codex_notify_installed()


def install_codex_hooks() -> bool:
    """Backward-compatible alias for older call sites."""
    return install_codex_notify()


def uninstall_codex_hooks() -> bool:
    """Backward-compatible alias for older call sites."""
    return uninstall_codex_notify()
