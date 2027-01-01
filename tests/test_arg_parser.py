from argparse import Namespace as Ns

from pytest import mark
from _pytest.capture import CaptureFixture

from pydeployment.arg_parser import ArgParser


@mark.order(1)
@mark.parametrize(
    "input_,attr,result",
    (
        (["-h"], None, "usage: pydeploy"),
        (["--help"], None, "usage: pydeploy"),
        (["-v"], None, "PyDeployment"),
        (["--version"], None, "PyDeployment"),
        (["--log", "DEBUG"], "LOG", Ns(**{"LOG": "DEBUG"})),
        (["--log", "INFO"], "LOG", Ns(**{"LOG": "INFO"})),
        (["--log", "WARNING"], "LOG", Ns(**{"LOG": "WARNING"})),
        (["--log", "ERROR"], "LOG", Ns(**{"LOG": "ERROR"})),
        (["--log", "BADINPUT"], None, "invalid choice"),
        (["-y"], "NO_CONFIRM", Ns(**{"NO_CONFIRM": True})),
        (["--no-confirm"], "NO_CONFIRM", Ns(**{"NO_CONFIRM": True})),
        (["--no-clean"], "NO_CLEAN", Ns(**{"NO_CLEAN": True})),
        (["--archive"], "ARCHIVE", Ns(**{"ARCHIVE": True})),
        (["-f", "0"], "FILENAME", Ns(**{"FILENAME": "0"})),
        (["--filename", "0"], "FILENAME", Ns(**{"FILENAME": "0"})),
        (["-a", "0"], "APPNAME", Ns(**{"APPNAME": "0"})),
        (["--appname", "0"], "APPNAME", Ns(**{"APPNAME": "0"})),
        (["--id", "0"], "ID", Ns(**{"ID": "0"})),
        (["--appv", "0"], "VERSION", Ns(**{"VERSION": "0"})),
        (["--app-version", "0"], "VERSION", Ns(**{"VERSION": "0"})),
        (["--author", "0"], "AUTHOR", Ns(**{"AUTHOR": "0"})),
        (["--publisher", "0"], "PUBLISHER", Ns(**{"PUBLISHER": "0"})),
        (["-d", "0"], "DESCRIPTION", Ns(**{"DESCRIPTION": "0"})),
        (["--description", "0"], "DESCRIPTION", Ns(**{"DESCRIPTION": "0"})),
        (["--pyi-version", "0"], "PYI_VERSION", Ns(**{"PYI_VERSION": "0"})),
        (["-i", "0"], "ICON", Ns(**{"ICON": "0"})),
        (["--icon", "0"], "ICON", Ns(**{"ICON": "0"})),
        (["-l", "0"], "LICENSE", Ns(**{"LICENSE": "0"})),
        (["--license", "0"], "LICENSE", Ns(**{"LICENSE": "0"})),
        (["-o", "0"], "OUTDIR", Ns(**{"OUTDIR": "0"})),
        (["--outdir", "0"], "OUTDIR", Ns(**{"OUTDIR": "0"})),
        (["-r", "0"], "REQUIREMENTS", Ns(**{"REQUIREMENTS": "0"})),
        (["--requirements", "0"], "REQUIREMENTS", Ns(**{"REQUIREMENTS": "0"})),
        (["--venv", "0"], "VENV", Ns(**{"VENV": "0"})),
        (["0"], "TARGET", Ns(**{"TARGET": ["0"]})),
        (["0", "1"], "TARGET", Ns(**{"TARGET": ["0", "1"]})),
        (["--appdata", "0"], "APPDATA", Ns(**{"APPDATA": "0"})),
        (["--appimagetool", "0"], "APPIMAGETOOL", Ns(**{"APPIMAGETOOL": "0"})),
        (["--runtime-file", "0"], "RUNTIME_FILE", Ns(**{"RUNTIME_FILE": "0"})),
        (["-E", "0"], "ENTI", Ns(**{"ENTI": "0"})),
        (["--enti", "0"], "ENTI", Ns(**{"ENTI": "0"})),
        (["--entitlements", "0"], "ENTI", Ns(**{"ENTI": "0"})),
        (["-C", "0"], "CERT", Ns(**{"CERT": "0"})),
        (["--cert", "0"], "CERT", Ns(**{"CERT": "0"})),
        (["--certificate", "0"], "CERT", Ns(**{"CERT": "0"})),
        (["-K", "0"], "KEYC", Ns(**{"KEYC": "0"})),
        (["--keyc", "0"], "KEYC", Ns(**{"KEYC": "0"})),
        (["--keychain-profile", "0"], "KEYC", Ns(**{"KEYC": "0"})),
        (["-A", "0"], "APID", Ns(**{"APID": "0"})),
        (["--apid", "0"], "APID", Ns(**{"APID": "0"})),
        (["--apple-id", "0"], "APID", Ns(**{"APID": "0"})),
        (["-T", "0"], "TMID", Ns(**{"TMID": "0"})),
        (["--tmid", "0"], "TMID", Ns(**{"TMID": "0"})),
        (["--team-id", "0"], "TMID", Ns(**{"TMID": "0"})),
        (["-P", "0"], "PASS", Ns(**{"PASS": "0"})),
        (["--pass", "0"], "PASS", Ns(**{"PASS": "0"})),
        (["--password", "0"], "PASS", Ns(**{"PASS": "0"})),
        (["--nsis", "0"], "NSIS", Ns(**{"NSIS": "0"})),
        (["--makensis", "0"], "MAKENSIS", Ns(**{"MAKENSIS": "0"}))
    )
)
def test_arg_parser(
    arg_parser: ArgParser,
    capsys: CaptureFixture,
    input_: list[str],
    attr: str | None,
    result: str | Ns
) -> None:
    """
    Checks that `ArgParser.parse_args` stores every option under the
    expected attribute.

    Each parametrized command line is parsed with the all-platform
    parser: when `attr` is given, the parsed namespace must contain
    that attribute with the expected value, and when `attr` is `None`
    the captured output must contain the expected help, version or
    error text. Both short and long spellings of each option are
    covered, including the Linux, macOS and Windows specific flags.

    :param arg_parser: Instance of ArgParser with all possible options
    :type arg_parser: pydeployment.arg_parser.ArgParser
    :param capsys: System capture fixture
    :type capsys: _pytest.capture.CaptureFixture
    :param input_: Input for argument parser
    :type input_: list[str]
    :param attr: Attribute name
    :type attr: str | None
    :param result: Expected output string or namespace
    :type result: str | argparse.Namespace
    """
    try:
        config = arg_parser.parse_args(input_)
    except SystemExit:
        config = {}
    if attr:
        assert getattr(config, attr) == getattr(result, attr)
    else:
        output = capsys.readouterr()
        assert result in output.out or result in output.err


@mark.order(1)
def test_arg_parser_platform_scoping() -> None:
    """
    Checks that platform-specific options are only registered for
    their own platform.

    A Linux parser must reject the macOS-only `--cert` option.
    A Windows parser must reject the Linux-only `--appdata` option.
    A macOS parser must reject the Windows-only `--nsis` option.

    Each parser must also accept the option group for its own platform:
    `--appdata` on Linux, `--cert` on macOS and `--nsis` on Windows, so
    a parser that registered no platform groups at all cannot pass by
    rejecting everything.
    """
    linux_parser = ArgParser("Linux")
    windows_parser = ArgParser("Windows")
    macos_parser = ArgParser("Darwin")
    # Parsing a macOS-only option on Linux must exit with an error
    try:
        linux_parser.parse_args(["--cert", "x"])
        linux_failed = False
    except SystemExit:
        linux_failed = True
    assert linux_failed
    # Parsing a Linux-only option on Windows must exit with an error
    try:
        windows_parser.parse_args(["--appdata", "x"])
        windows_failed = False
    except SystemExit:
        windows_failed = True
    assert windows_failed
    # Parsing a Windows-only option on macOS must exit with an error
    try:
        macos_parser.parse_args(["--nsis", "x"])
        macos_failed = False
    except SystemExit:
        macos_failed = True
    assert macos_failed
    # Linux must accept its AppImage options
    assert linux_parser.parse_args(["--appdata", "x"]).APPDATA == "x"
    # macOS must accept its signing options
    assert macos_parser.parse_args(["--cert", "x"]).CERT == "x"
    # Windows must accept its NSIS options
    assert windows_parser.parse_args(["--nsis", "x"]).NSIS == "x"
