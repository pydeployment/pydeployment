from collections.abc import Callable, Iterator
from contextlib import nullcontext as does_not_raise
from platform import python_compiler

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
