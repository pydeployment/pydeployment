from collections.abc import Callable, Iterator
from contextlib import nullcontext as does_not_raise
from importlib import reload
from os import environ
from os.path import join
from pathlib import Path
from platform import python_compiler
from subprocess import CalledProcessError
from sys import executable

from pytest import mark, raises
from _pytest.monkeypatch import MonkeyPatch
from _pytest.raises import RaisesExc

import pydeployment

@mark.order(0)
@mark.parametrize(
    "command,redacted",
    (
        (["--password", "-Pcorrecthorse"], ["--password", "***"]),
        (
            ["--password", "--apple-id", "alice@example.com"],
            ["--password", "***", "***"]
        ),
        (
            ["--password", "s", "--apple-id", "a", "--team-id", "t"],
            ["--password", "***", "--apple-id", "***", "--team-id", "***"]
        ),
        (["-K", "--apple-id", "--team-id"], ["-K", "***", "***"]),
        (["--password"], ["--password"]),
        (["--password=secret"], ["--password=***"]),
        (["-A=id"], ["-A=***"]),
        (["-Ccert"], ["-C***"]),
        (["-T", "team"], ["-T", "***"]),
        (["-Path", "x"], ["-P***", "x"]),
        (["--passw=secret"], ["--passw=***"]),
        (["--passw", "secret"], ["--passw", "***"]),
        (["--codesign-id", "Developer ID"], ["--codesign-id", "***"]),
        (["--codesign-identity", "Developer ID"], ["--codesign-identity", "***"]),
        (["--key", "secret"], ["--key", "***"]),
        (["-P=secret"], ["-P=***"]),
        (["--Password", "x"], ["--Password", "x"]),
        (["--config", "x"], ["--config", "x"]),
        (["--p", "x"], ["--p", "***"])
    )
)
def test_redact_command(
    redact_cmd: Callable[[list], list[str]],
    command: list[str],
    redacted: list[str]
) -> None:
    """
    Checks how `redact_command` masks sensitive values on a command
    line.

    For each parametrized command the redacted result must match:
    values are masked in the separate-argument, `=`, glued short-flag
    and abbreviated long-flag forms, while unrelated options and
    wrongly cased options such as `--Password` are left alone. The
    original list must be unchanged afterward.

    :param redact_cmd: Redact command function
    :type redact_cmd: Callable[[list], list[str]]
    :param command: Command
    :type command: list[str]
    :param redacted: Expected redacted command
    :type redacted: list[str]
    """
    # Copy the command list
    original = list(command)
    # Check that the command is properly redacted
    assert redact_cmd(command) == redacted
    # Check that the function does not mutate the actual command
    assert command == original


@mark.order(0)
def test_redact_command_coerces_non_strings(
    redact_cmd: Callable[[list], list[str]]
) -> None:
    """
    Checks that `redact_command` converts every argument to `str`.

    A command containing a non-string value such as a `Path` must be
    rendered as strings and must still have the value of a sensitive
    flag masked.

    :param redact_cmd: Redact command function
    :type redact_cmd: Callable[[list], list[str]]
    """
    # A command mixing a sensitive flag, a path and a number
    command = ["--password", Path("secret.txt"), 3]
    # The value must be masked and the other arguments stringified
    assert redact_cmd(command) == ["--password", "***", "3"]


@mark.order(0)
@mark.parametrize(
    "command,output,exception",
    (
        (["echo", "test"], "test\n", does_not_raise()),
        ([], "", raises(ValueError))
    )
)
def test_run_command(
    run_cmd: Callable[[list], Iterator[str]],
    command: list,
    output: str,
    exception: does_not_raise | RaisesExc
) -> None:
    """
    Checks that `run_command` streams output and reports failures.

    The lines yielded for `echo test` must concatenate to the expected
    text with its trailing newline, and an empty command must raise
    inside the supplied exception context; on MSVC Python the command
    is prefixed with `cmd /c`.

    :param run_cmd: Run command function
    :type run_cmd: Callable[[list], Iterator[str]]
    :param command: Command
    :type command: list
    :param output: Expected output
    :type output: str
    :param exception: Expected exception context
    :type exception: contextlib.nullcontext | _pytest.raises.RaisesExc
    """
    if command and python_compiler()[:3] == "MSC":
        command = ["cmd", "/c"] + command
    out = ""
    with exception:
        for line in run_cmd(command):
            out += line
    assert out == output


@mark.order(0)
def test_run_command_forwards_kwargs(run_cmd: Callable) -> None:
    """
    Checks that `run_command` forwards keyword arguments to `Popen`.

    A command that prints an environment variable must see the value
    supplied through the `env` keyword, mirroring how the Linux
    appimagetool step passes its environment.

    :param run_cmd: Run command function
    :type run_cmd: Callable[[list], Iterator[str]]
    """
    # Command that reports the value of a variable set via kwargs
    command = [
        executable, "-c",
        "import os; print(os.environ.get('PYDEPLOY_TEST_VAR', ''))"
    ]
    # Forward a modified copy of the current environment to `Popen`
    env = {**environ, "PYDEPLOY_TEST_VAR": "forwarded"}
    out = "".join(run_cmd(command, env=env))
    assert out.strip() == "forwarded"


@mark.order(0)
def test_run_command_failure_redacts_cmd(run_cmd: Callable) -> None:
    """
    Checks that a failing `run_command` raises with a redacted command.

    A command that exits with a non-zero code must raise
    `CalledProcessError`, and its stored command must mask the value
    of a sensitive flag so secrets never reach the traceback.

    :param run_cmd: Run command function
    :type run_cmd: Callable
    """
    # A failing command carrying a sensitive flag
    command = [
        executable, "-c", "import sys; sys.exit(1)",
        "--password", "secret"
    ]
    with raises(CalledProcessError) as e:
        for _ in run_cmd(command):
            pass
    # The failing command must be reported with the value masked
    assert e.value.returncode == 1
    assert "--password" in e.value.cmd
    assert "secret" not in e.value.cmd
    assert e.value.cmd[-1] != "secret"


@mark.order(0)
@mark.parametrize(
    "compiler,expected_path",
    (
        ("MSC v.1938", join("Scripts", "python")),
        ("GCC 13.2.0", join("bin", "python3"))
    )
)
def test_pyexe_compiler_layout(
    monkeypatch: MonkeyPatch,
    compiler: str,
    expected_path: str
) -> None:
    """
    Checks that `PYEXE` follows the interpreter layout of the compiler.

    The interpreter path inside a virtual environment differs between
    MSVC Python (`Scripts/python`) and other builds (`bin/python3`).
    `platform.python_compiler` is patched to report each compiler in
    turn and the package is reloaded so the platform-dependent branch is
    exercised regardless of the host platform; the package is reloaded
    again afterward so the real value is restored for later tests.

    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param compiler: Compiler string reported by `platform`
    :type compiler: str
    :param expected_path: Expected interpreter path inside a venv
    :type expected_path: str
    """
    with monkeypatch.context() as m:
        # Pretend the interpreter was built with the given compiler
        m.setattr("platform.python_compiler", lambda: compiler)
        # Reloading re-executes the platform check at import time
        module = reload(pydeployment)
        assert module.PYEXE == expected_path
    # Restore the platform-dependent value for the rest of the tests
    reload(pydeployment)
    # The restored value must match the real host compiler
    expected = (
        join("Scripts", "python")
        if python_compiler()[:3] == "MSC"
        else join("bin", "python3")
    )
    assert pydeployment.PYEXE == expected
