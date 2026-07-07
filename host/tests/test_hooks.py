import json
import tomllib

from clawd_tank_menubar import hooks


def _patch_codex_paths(monkeypatch, tmp_path):
    clawd_dir = tmp_path / ".clawd-tank"
    monkeypatch.setattr(hooks, "CLAWD_DIR", clawd_dir)
    monkeypatch.setattr(hooks, "CODEX_CONFIG_PATH", tmp_path / "config.toml")
    monkeypatch.setattr(hooks, "CODEX_NOTIFY_FORWARD_PATH", clawd_dir / "codex-notify-forward.json")
    monkeypatch.setattr(hooks, "HOOK_COMMAND", "/tmp/clawd-tank-notify")


def test_install_codex_notify_adds_top_level_notify(monkeypatch, tmp_path):
    _patch_codex_paths(monkeypatch, tmp_path)
    hooks.CODEX_CONFIG_PATH.write_text(
        'model = "gpt-5.4"\n\n[projects."/tmp/project"]\ntrust_level = "trusted"\n'
    )

    assert hooks.install_codex_notify() is True
    assert hooks.are_codex_notify_installed() is True

    parsed = tomllib.loads(hooks.CODEX_CONFIG_PATH.read_text())
    assert parsed["notify"] == ["/tmp/clawd-tank-notify", "--codex-notify"]

    text = hooks.CODEX_CONFIG_PATH.read_text()
    assert text.index("notify") < text.index("[projects.")


def test_uninstall_codex_notify_restores_previous_notify(monkeypatch, tmp_path):
    _patch_codex_paths(monkeypatch, tmp_path)
    hooks.CODEX_CONFIG_PATH.write_text(
        'notify = ["python3", "/tmp/original-notify.py"]\n'
        '\n'
        '[projects."/tmp/project"]\n'
        'trust_level = "trusted"\n'
    )

    assert hooks.install_codex_notify() is True
    assert json.loads(hooks.CODEX_NOTIFY_FORWARD_PATH.read_text()) == [
        "python3",
        "/tmp/original-notify.py",
    ]

    assert hooks.uninstall_codex_notify() is True

    parsed = tomllib.loads(hooks.CODEX_CONFIG_PATH.read_text())
    assert parsed["notify"] == ["python3", "/tmp/original-notify.py"]
    assert not hooks.CODEX_NOTIFY_FORWARD_PATH.exists()
