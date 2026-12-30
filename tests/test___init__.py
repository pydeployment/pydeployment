from collections.abc import Callable, Iterator
from contextlib import nullcontext as does_not_raise
from platform import python_compiler
from subprocess import CalledProcessError
from sys import executable

from pytest import mark, raises
from _pytest.raises import RaisesExc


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
@mark.parametrize(
    "command,output,exception",
    (
        (["echo", "test"], "test\n", does_not_raise()),
        ([], "", raises(Exception))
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
