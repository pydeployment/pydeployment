from contextlib import nullcontext as does_not_raise
from os.path import exists, join
from platform import machine, python_compiler

from pytest import mark, raises
from _pytest.capture import CaptureFixture
from _pytest.raises import RaisesExc

from pydeployment.build import Build

from . import TmpFile


@mark.order(4)
def test_build(build: Build) -> None:
    """
    Checks the state derived by the `Build` constructor.

    The package name is `FILENAME` followed by the machine architecture
    (no version is set in the test configuration), and a `--distpath`
    option has been stripped from `PYI_ARGS`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    assert build.package == f"tmp-{machine()}"
    assert "--distpath" not in build.config.PYI_ARGS


@mark.order(4)
def test_build_version(build: Build) -> None:
    """
    Checks that `VERSION` is included in the package name.

    When `VERSION` is set, the package name must be `FILENAME`,
    the version and the machine architecture separated by hyphens.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    # Add a version to the configuration used by this build
    build.config.VERSION = "1.2.3"
    # Reconstruct the build so the package name is derived again
    package = Build(build.config).package
    # The version must appear between filename and architecture
    assert package == f"tmp-1.2.3-{machine()}"


@mark.order(4)
def test_build_override_platform_vars(build: Build) -> None:
    """
    Checks that `override_platform_vars("LINUX_")` copies the prefixed
    attribute.

    `LINUX_FILENAME` is set on the configuration and must end up on the
    unprefixed `FILENAME` attribute.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    build.config.LINUX_FILENAME = "test"
    build.override_platform_vars("LINUX_")
    assert build.config.FILENAME == "test"


@mark.order(4)
@mark.parametrize(
    "pyi_args,result",
    (
            ([], ["-o", "opt"]),
            (["t"], ["t", "-o", "opt"]),
            (["--", "t"], ["-o", "opt", "--", "t"]),
            (["t", "--", "t"], ["t", "-o", "opt", "--", "t"]),
            (["-o", "opt"], ["-o", "opt"]),
            (["t", "--option", "opt"], ["t", "--option", "opt"]),
            (["-o", "opt", "--", "t"], ["-o", "opt", "--", "t"]),
            (
                    ["t", "--option", "opt", "--", "t"],
                    ["t", "--option", "opt", "--", "t"]
            )
    )
)
def test_build_validate_pyi_arg(
        build: Build,
        pyi_args: list[str],
        result: str
    ) -> None:
    """
    Checks how `validate_pyi_arg(["-o", "--option"], "opt")` edits
    `PYI_ARGS`.

    When either option is already present the list is left alone,
    otherwise `-o opt` is inserted at the end of the arguments that
    precede the `--` separator so the option never leaks into the spec
    file arguments.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param pyi_args: PyInstaller arguments
    :type pyi_args: list[str]
    :param result: Expected result
    :type result: str
    """
    build.config.PYI_ARGS = pyi_args
    build.validate_pyi_arg(["-o", "--option"], "opt")
    assert build.config.PYI_ARGS == result


@mark.order(4)
def test_build_is_set(build: Build) -> None:
    """
    Checks `is_set` against missing and empty values.

    An attribute that does not exist and an attribute set to `None`
    both report `False`, while an attribute holding a non-empty string
    reports `True`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    assert not build.is_set("ARG")
    build.config.ARG = None
    assert not build.is_set("ARG")
    build.config.ARG = "arg"
    assert build.is_set("ARG")


@mark.order(4)
def test_build_is_set_empty_values(build: Build) -> None:
    """
    Checks that `is_set` treats empty strings and lists as unset.

    Empty containers are documented as unset values and must not be
    treated as configured options.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    # An empty string is not a configured value
    build.config.ARG = ""
    assert not build.is_set("ARG")
    # An empty list is not a configured value
    build.config.ARG = []
    assert not build.is_set("ARG")


@mark.order(4)
def test_build_calc_dir_size(
        tmp_file: TmpFile
    ) -> None:
    """
    Checks that `calc_dir_size` returns an integer size.

    The argument is a directory created by the `tmp_file` fixture; the
    result must be an `int`.

    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    p = tmp_file()
    assert isinstance(Build.calc_dir_size(p[0]), int)


@mark.order(4)
@mark.parametrize(
    "command,output,exception",
    (
        (["echo", "test"], "test", does_not_raise()),
        ([], "", raises(Exception))
    )
)
def test_build_run_command(
        build: Build,
        command: list,
        output: str,
        exception: does_not_raise | RaisesExc
    ) -> None:
    """
    Checks that `Build.run_command` returns a command's output and
    propagates failures.

    `echo test` must return `test` with the trailing newline removed,
    while an empty command must raise through the given exception
    context; on MSVC Python the command is prefixed with `cmd /c`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param command: Command
    :type command: list
    :param output: Expected output
    :type output: str
    :param exception: Expected exception context
    :type exception: contextlib.nullcontext | _pytest.raises.RaisesExc
    """
    if command and python_compiler()[:3] == "MSC":
        command = ["cmd", "/c"] + command
    with exception:
        assert build.run_command(command) == output


@mark.order(4)
def test_build_run_pyinstaller(
        build: Build,
        tmp_file: TmpFile,
        capfd: CaptureFixture
    ) -> None:
    """
    Checks that a PyInstaller run completes successfully.

    A temporary script is built after the virtual environment is
    created, and the captured output must contain the message that the
    one-folder `COLLECT` step finished successfully.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param capfd: Capture fixture
    :type capfd: _pytest.capture.CaptureFixture
    """
    _, p = tmp_file(path="tmp.py")
    build._set_up_venv()
    build.run_pyinstaller(p)
    output = capfd.readouterr()
    success = "INFO: Building COLLECT COLLECT-00.toc completed successfully."
    assert success in output.err


@mark.order(4)
def test_build_validate_paths(
        build: Build,
        tmp_file: TmpFile
    ) -> None:
    """
    Checks that `_validate_paths` accepts existing paths.

    `LICENSE` is pointed at a temporary file created by the fixture,
    and the method must return `0`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    _, p = tmp_file(path="tmp.txt")
    build.config.LICENSE = p
    assert build._validate_paths() == 0


@mark.order(4)
def test_build_validate_paths_missing(
    build: Build,
    tmp_file: TmpFile
) -> None:
    """
    Checks that `_validate_paths` rejects a missing configured path.

    A configured `LICENSE` path that does not exist must produce a
    non-zero return code.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    # Create a directory so the missing path is clearly absent
    d, _ = tmp_file(dir_="paths", path="tmp.txt")
    build.config.LICENSE = f"{d}/missing.txt"
    # Validation must fail for a non-existent configured file
    assert build._validate_paths() != 0


@mark.order(4)
def test_build_format_options(build: Build) -> None:
    """
    Checks the shape of the rendered build summary.

    The returned text must start with `OPTIONS: {\n` and end with `}`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    options = build._format_options()
    assert options.startswith("OPTIONS:\n{\n")
    assert options.endswith("}")


@mark.order(4)
def test_build_format_options_redacts_sensitive(build: Build) -> None:
    """
    Checks that `_format_options` hides sensitive values.

    With `CERT` set to a recognizable value, the rendered options
    must not contain that value.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    # Set a sensitive option to a value that is easy to detect
    build.config.CERT = "super-secret-cert"
    options = build._format_options()
    # The raw sensitive value must not be rendered
    assert "super-secret-cert" not in options


@mark.order(4)
def test_build_confirm_delete_dirs(build: Build) -> None:
    """
    Checks that `_confirm_delete_dirs` returns `0`.

    In the test configuration `NO_CONFIRM` is set, so deletion is
    assumed without prompting.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    assert build._confirm_delete_dirs() == 0


@mark.order(4)
def test_build_set_up_venv(
        build: Build,
        tmp_file: TmpFile,
        py: str
    ) -> None:
    """
    Checks that `_set_up_venv` creates a usable interpreter.

    The build is pointed at a temporary directory as its virtual
    environment, `_set_up_venv` is run, and the interpreter path (or
    `python.exe` on Windows) must then exist.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param py: Relative path to python executable
    :type py: str
    """
    p = tmp_file()
    build.venv = p[0]
    build.py = join(build.venv, py)
    build._set_up_venv()
    assert exists(build.py) or exists(f"{build.py}.exe")


@mark.order(4)
def test_build_clean(build: Build) -> None:
    """
    Checks that `_clean` returns `0` when removing build artifacts.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    assert build._clean() == 0


@mark.order(4)
def test_build_move_app(
        build: Build,
        tmp_file: TmpFile
    ) -> None:
    """
    Checks that `_move_app` moves a package into the output directory.

    A temporary file is moved into the configured `OUTDIR` and the
    method must return `0`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    _, p = tmp_file(path="tmp.txt")
    assert build._move_app(p) == 0
