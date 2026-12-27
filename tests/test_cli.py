import json
import sys

from hangup import __version__
from hangup.cli import main


def test_version():
    assert __version__ == "0.1.0"


def test_targets_subcommand_prints_pinned_manifest(capsys):
    rc = main(["targets"])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert len(data) >= 6
    assert "litellm" in data and "mlflow" in data
    assert data["litellm"]["images"][0]["digest"].startswith("sha256:")


def test_main_module_help_exits_zero():
    import subprocess
    proc = subprocess.run([sys.executable, "-m", "hangup", "--help"],
                          capture_output=True, text=True)
    assert proc.returncode == 0
    assert "run" in proc.stdout and "check" in proc.stdout
