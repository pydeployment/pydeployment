from contextlib import nullcontext as does_not_raise
from os import access, chmod, listdir, symlink, W_OK
from os.path import abspath, exists, basename, join
from pathlib import Path
from platform import machine, python_compiler
from shutil import Error as ShutilError
from subprocess import CalledProcessError
from sys import executable

from pytest import mark, raises, skip
from _pytest.logging import LogCaptureFixture
from _pytest.raises import RaisesExc
from _pytest.monkeypatch import MonkeyPatch

from pydeployment import (
    DISPLAY_ORDER, PYEXE, PYI_VERSION, SENSITIVE_KEYS
)
from pydeployment.build import Build

from . import TmpFile


@mark.order(4)
def test_build(build: Build) -> None:
    """
    Checks the state derived by the `Build` constructor.

    The package name is `FILENAME` followed by the machine architecture
    (no version is set in the test configuration).

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    assert build.package == f"tmp-{machine()}"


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
def test_build_strips_distpath_from_pyi_args(build: Build) -> None:
    """
    Checks that `Build.__init__` removes `--distpath` and its value.

    `PYI_ARGS` is set to a list containing `--distpath`, its value and
    another PyInstaller option; rebuilding from the configuration must
    drop only the `--distpath` pair.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    build.config.PYI_ARGS = [
        "--onefile", "--distpath", "ignored", "--noconfirm"
    ]
    rebuilt = Build(build.config)
    assert rebuilt.config.PYI_ARGS == ["--onefile", "--noconfirm"]


@mark.order(4)
def test_build_strips_distpath_equals_form(build: Build) -> None:
    """
    Checks that `Build.__init__` removes `--distpath=value`.

    PyInstaller accepts the equals form as well as the separate
    argument form; the whole token must be dropped so PyInstaller
    writes to the `dist` directory the rest of the build expects.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    build.config.PYI_ARGS = [
        "--onefile", "--distpath=ignored", "--noconfirm"
    ]
    rebuilt = Build(build.config)
    assert rebuilt.config.PYI_ARGS == ["--onefile", "--noconfirm"]


@mark.order(4)
def test_build_override_platform_vars(build: Build) -> None:
    """
    Checks that `override_platform_vars("LINUX_")` copies the prefixed
    attribute.

    `LINUX_FILENAME`, `LINUX_VERSION`, `LINUX_VENV` and
    `LINUX_PYI_VERSION` are set on the configuration. They must reach
    the generic names, and the derived package name, interpreter path
    and PyInstaller pin must be recomputed.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    build.config.LINUX_FILENAME = "test"
    build.config.LINUX_VERSION = "1.2.3"
    build.config.LINUX_VENV = "custom-venv"
    build.config.LINUX_PYI_VERSION = "9.9.9"
    build.override_platform_vars("LINUX_")
    assert build.config.FILENAME == "test"
    assert build.config.VERSION == "1.2.3"
    # The derived package name must include the overridden version
    assert build.package == f"test-1.2.3-{machine()}"
    # The interpreter paths and PyInstaller pin must be recomputed
    assert build.venv == "custom-venv"
    assert build.py == join("custom-venv", PYEXE)
    assert build.pyi_version == "9.9.9"


@mark.order(4)
def test_build_override_platform_vars_new_key(build: Build) -> None:
    """
    Checks that `override_platform_vars` copies a prefixed key whose
    unprefixed name is not already on the namespace.

    A `.env` file may set any platform-prefixed key, including ones
    the argument parser does not define (for example the desktop-entry
    keys). Setting such a key while the namespace is being iterated
    must not raise, and the value must end up on the unprefixed name.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    # A prefixed key with no matching unprefixed attribute yet
    build.config.LINUX_NAME = "Value"
    assert build.override_platform_vars("LINUX_") == 0
    # The value must reach the unprefixed attribute
    assert build.config.NAME == "Value"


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
    result: list[str]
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
    :type result: list[str]
    """
    build.config.PYI_ARGS = pyi_args
    build.validate_pyi_arg(["-o", "--option"], "opt")
    assert build.config.PYI_ARGS == result


@mark.order(4)
def test_build_validate_pyi_arg_flag_only(build: Build) -> None:
    """
    Checks that `validate_pyi_arg` can insert a flag with no value.

    With an empty `arg`, the first option spelling must be inserted on
    its own before the `--` separator, as used for macOS windowed
    builds.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    build.config.PYI_ARGS = ["t", "--", "spec-arg"]
    build.validate_pyi_arg(["-w", "--windowed"], "")
    assert build.config.PYI_ARGS == ["t", "-w", "--", "spec-arg"]


@mark.order(4)
def test_build_validate_pyi_arg_recognizes_equals_form(build: Build) -> None:
    """
    Checks that `validate_pyi_arg` treats `--option=value` as the
    option already being present.

    PyInstaller accepts the equals form for long options, and the
    platform constructors append their bundled icon after user
    `PYI_ARGS`. A user-supplied `--icon=/custom/icon.ico` must
    therefore be recognized so no duplicate option is appended.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    # The icon option is already supplied in `--option=value` form
    build.config.PYI_ARGS = ["--icon=/custom/icon.ico"]
    build.validate_pyi_arg(["-i", "--icon"], "/bundled/icon.ico")
    # The existing option must be recognized and nothing appended
    assert build.config.PYI_ARGS == ["--icon=/custom/icon.ico"]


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
def test_build_calc_dir_size(tmp_file: TmpFile) -> None:
    """
    Checks that `calc_dir_size` returns an integer size.

    The argument is a directory created by the `tmp_file` fixture; the
    result must be an `int`.

    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    p = tmp_file()
    size = Build.calc_dir_size(p[0])
    assert isinstance(size, int)
    # An empty directory falls back to the documented one-kilobyte floor
    assert size == 1024
    # A directory holding a large file must grow past the floor
    (Path(p[0]) / "big.bin").write_bytes(b"\0" * (2048 * 1024))
    assert Build.calc_dir_size(p[0]) > 1024


@mark.order(4)
def test_build_calc_dir_size_missing_path(tmp_file: TmpFile) -> None:
    """
    Checks that `calc_dir_size` fails on a path that does not exist.

    `calc_dir_size` calls `Path(path).stat()` directly, so a missing
    directory must surface as `FileNotFoundError` rather than a size.

    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    # A directory that exists, but a path inside it that does not
    d, _ = tmp_file(dir_="sizes", path="tmp.txt")
    missing = join(d, "does-not-exist")
    with raises(FileNotFoundError):
        Build.calc_dir_size(missing)


@mark.order(4)
@mark.parametrize(
    "command,output,exception",
    (
        (["echo", "test"], "test", does_not_raise()),
        ([], "", raises(ValueError)),
        (
                [executable, "-c", "import sys; sys.exit(2)"],
                "",
                raises(CalledProcessError)
        )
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
def test_build_run_command_streams_lines_to_method(
    build: Build
) -> None:
    """
    Checks that `Build.run_command` forwards output lines to `method`.

    A command printing two lines is run with `list.append` as the
    `method` callback; each line must arrive stripped, and the returned
    output must contain both lines with trailing whitespace removed.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    # Collect the lines passed to the callback
    lines = []
    output = build.run_command(
        [executable, "-c", "print('one'); print('two')"], lines.append
    )
    assert lines == ["one", "two"]
    assert output == "one\ntwo"


@mark.order(4)
def test_build_run_command_logs_redacted_command(
    build: Build,
    caplog: LogCaptureFixture
) -> None:
    """
    Checks that `Build.run_command` logs the command with secrets masked.

    A command carrying `--password secret` is executed under the `DEBUG`
    log level; the debug record must name the flag but must not contain
    the secret value.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param caplog: Log capture fixture
    :type caplog: _pytest.logging.LogCaptureFixture
    """
    # Capture debug records emitted by the package logger
    with caplog.at_level("DEBUG", logger="PyDeployment"):
        output = build.run_command(
            [executable, "-c", "print('ok')", "--password", "secret"]
        )
    assert output == "ok"
    # The flag must be logged together with a masked value
    assert "--password" in caplog.text
    assert "secret" not in caplog.text


@mark.order(4)
def test_build_derive_state_defaults(build: Build) -> None:
    """
    Checks the fallback values derived by `_derive_state`.

    With `VENV` and `PYI_VERSION` both unset, the virtual environment
    must default to `build/venv` and the PyInstaller pin to
    `PYI_VERSION`; with `VENV` set, that path must be used verbatim.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    # Unset both options so the fallbacks are exercised
    build.config.VENV = None
    build.config.PYI_VERSION = None
    rebuilt = Build(build.config)
    assert rebuilt.venv == abspath(join("build", "venv"))
    assert rebuilt.pyi_version == PYI_VERSION
    # A configured environment path must be used as given
    build.config.VENV = "custom-venv"
    assert Build(build.config).venv == "custom-venv"


@mark.order(4)
def test_build_confirm_delete_dirs_accepts_prompt(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_confirm_delete_dirs` deletes on an affirmative answer.

    Both `build` and `dist` are created, the confirmation prompt is
    enabled and `input` answers `Y`; the method must return `0` and
    both directories must be gone.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Create both directories so the deletion branch removes them
    tmp_file(dir_="build", path="artifact.txt")
    tmp_file(dir_="dist", path="artifact.txt")
    with monkeypatch.context() as m:
        # Enable the confirmation prompt
        m.setitem(build.config.__dict__, "NO_CONFIRM", False)
        # Answer the prompt with `Y`
        m.setattr("builtins.input", lambda _: "Y")
        assert build._confirm_delete_dirs() == 0
    assert not exists("build")
    assert not exists("dist")


@mark.order(4)
def test_build_run_pyinstaller(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run_pyinstaller` issues a non-interactive PyInstaller
    command and moves the generated default spec file.

    A temporary script is used as the target while the command runner
    is stubbed; the `tmp.spec` file staged where PyInstaller would
    generate it must be moved into `build`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The `build` directory receives the moved spec file
    tmp_file(dir_="build")
    _, p = tmp_file(path="tmp.py")
    # The default-named spec file PyInstaller would generate
    with open("tmp.spec", "w", encoding="utf-8") as f:
        f.write("")
    # Record the command handed to the stub
    commands = []
    with monkeypatch.context() as m:
        # Skip the real PyInstaller run
        m.setattr(
            build,
            "run_command",
            lambda cmd, method=None, **kw: commands.append(cmd) or ""
        )
        assert build.run_pyinstaller(p) == 0
    # PyInstaller must have been invoked non-interactively on the target
    assert "--noconfirm" in commands[0]
    assert p in commands[0]
    # The build interpreter must launch PyInstaller in optimized mode
    assert commands[0][0] == build.py
    assert commands[0][1:4] == ["-OO", "-m", "PyInstaller"]
    # The configured log level must reach PyInstaller unchanged at INFO
    assert commands[0][commands[0].index("--log") + 1] == "INFO"
    # The generated spec file must have been moved into `build`
    assert exists(join("build", "tmp.spec"))


@mark.order(4)
def test_build_run_pyinstaller_rejects_dash_target(
    build: Build,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run_pyinstaller` rejects a target beginning with `-`.

    PyInstaller would parse such a token as an option rather than as a
    script, so the method must return `1` without invoking the runner.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    def fail_run(cmd: list[str], **kwargs: object) -> object:
        # Any run attempt means the invalid target was not rejected
        raise AssertionError("run_command must not be called")
    with monkeypatch.context() as m:
        # Skip the real PyInstaller run
        m.setattr("pydeployment.build.run_command", fail_run)
        assert build.run_pyinstaller("-evil.py") == 1


@mark.order(4)
@mark.parametrize(
    "key",
    (
        "ICON", "LICENSE", "VENV", "REQUIREMENTS", "APPDATA",
        "APPIMAGETOOL", "RUNTIME_FILE", "ENTI", "NSIS", "MAKENSIS"
    )
)
def test_build_validate_paths(
    build: Build,
    tmp_file: TmpFile,
    key: str
) -> None:
    """
    Checks that `_validate_paths` accepts an existing configured path.

    Every key inspected by `_validate_paths` is set to a temporary
    file created by the fixture, and the method must return `0`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param key: Configuration key
    :type key: str
    """
    _, p = tmp_file(path="tmp.txt")
    # `_validate_paths` requires APPIMAGETOOL and MAKENSIS to be
    # executable regular files, so give those keys an executable file
    if key in ("APPIMAGETOOL", "MAKENSIS"):
        chmod(p, 0o755)
    # Point the key under test at an existing path
    setattr(build.config, key, p)
    assert build._validate_paths() == 0


@mark.order(4)
@mark.parametrize(
    "key",
    (
        "ICON", "LICENSE", "VENV", "REQUIREMENTS", "APPDATA",
        "APPIMAGETOOL", "RUNTIME_FILE", "ENTI", "NSIS", "MAKENSIS"
    )
)
def test_build_validate_paths_missing(
    build: Build,
    tmp_file: TmpFile,
    key: str
) -> None:
    """
    Checks that `_validate_paths` rejects a missing configured path.

    Every key inspected by `_validate_paths` is set to a path that does
    not exist, and the method must produce a non-zero return code.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param key: Configuration key
    :type key: str
    """
    # Create a directory so the missing path is clearly absent
    d, _ = tmp_file(dir_="paths", path="tmp.txt")
    setattr(build.config, key, f"{d}/missing.txt")
    # Validation must fail for a non-existent configured file
    assert build._validate_paths() == 1


@mark.order(4)
@mark.parametrize("key", ("APPIMAGETOOL", "MAKENSIS"))
@mark.parametrize("kind", ("file", "dir"))
def test_build_validate_paths_executable_check(
    build: Build,
    tmp_file: TmpFile,
    key: str,
    kind: str
) -> None:
    """
    Checks that `_validate_paths` rejects a configured executable that
    is not a regular executable file.

    `APPIMAGETOOL` and `MAKENSIS` are executed during packaging, so an
    existing path that is either a plain non-executable file or a
    directory must be reported as `1` instead of being accepted.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param key: Configuration key
    :type key: str
    :param kind: Kind of path placed at the key (`file` or `dir`)
    :type kind: str
    """
    if kind == "file":
        if python_compiler()[:3] == "MSC":
            # Windows has no execute bits; `access(X_OK)` is always true
            skip("POSIX execute bits are not enforced on Windows")
        # An existing file without any execute bit must be rejected
        _, p = tmp_file(path="tool")
        chmod(p, 0o644)
    else:
        # A directory is not a regular file and must be rejected
        p = tmp_file(dir_="tool")[0]
    # Point the executable key at the non-executable path
    setattr(build.config, key, p)
    assert build._validate_paths() == 1


@mark.order(4)
def test_build_validate_paths_runtime_file_not_a_file(
    build: Build,
    tmp_file: TmpFile
) -> None:
    """
    Checks that `_validate_paths` rejects a `RUNTIME_FILE` that is not
    a regular file.

    The AppImage runtime is appended rather than executed, so it is
    only checked with `isfile`; pointing `RUNTIME_FILE` at a directory
    must therefore fail with `1` rather than passing validation.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    # A directory exists but is not a regular file
    d = tmp_file(dir_="runtime")[0]
    build.config.RUNTIME_FILE = d
    assert build._validate_paths() == 1


@mark.order(4)
@mark.parametrize(
    "version,code",
    (
        ("1.2.3", 0),
        ("bad;rm -rf", 1),
        ("1.2.3.4", 0),
        ("", 0),
        (None, 0)
    )
)
def test_build_validate_pyi_version(
    build: Build,
    version: str | None,
    code: int
) -> None:
    """
    Checks that `_validate_paths` accepts well-formed PyInstaller
    version strings and rejects anything that could escape the pip
    requirement string.

    An empty or unset version is accepted, since it falls back to the
    default pin.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param version: PyInstaller version under test
    :type version: str | None
    :param code: Expected return code
    :type code: int
    """
    build.config.PYI_VERSION = version
    # An empty or unset version falls back to the default and is valid
    assert build._validate_paths() == code


@mark.order(4)
@mark.parametrize("key", ("FILENAME", "VERSION", "ID"))
@mark.parametrize(
    "value",
    (
        ".",
        "..",
        "../escape",
        "sub/name",
        "back\\slash",
        "line\nbreak"
    )
)
def test_build_validate_paths_rejects_unsafe_name(
    build: Build,
    caplog: LogCaptureFixture,
    key: str,
    value: str
) -> None:
    """
    Checks that `_validate_paths` rejects an unsafe package name.

    `FILENAME`, `VERSION`, and `ID` become parts of package, archive,
    image, and desktop file names, so each key is set in turn to a
    value that is a dot-only name, contains a path separator, or
    contains a control character. The method must return `1` and name
    the offending key and value in the error log.

    An empty value is not part of this test, because `is_set` treats
    empty strings as unset and `_handle_defaults` supplies the
    fallback instead.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param caplog: Log capture fixture
    :type caplog: _pytest.logging.LogCaptureFixture
    :param key: Configuration key under test
    :type key: str
    :param value: Unsafe value placed at the key
    :type value: str
    """
    # Point the key at a value that must not survive validation
    setattr(build.config, key, value)
    with caplog.at_level("ERROR", logger="PyDeployment"):
        assert build._validate_paths() == 1
    # The error must name the key and the rejected value
    assert key in caplog.text
    assert repr(value) in caplog.text


@mark.order(4)
def test_build_validate_paths_accepts_safe_names(build: Build) -> None:
    """
    Checks that `_validate_paths` accepts ordinary names.

    `FILENAME`, `VERSION`, and `ID` are set to plain, file-name-safe
    values, including a dotted reverse-DNS identifier; the method must
    return `0` so a normal configuration is not blocked by the
    unsafe-name check.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    # Ordinary values for every key checked by the unsafe-name loop
    build.config.FILENAME = "app"
    build.config.VERSION = "1.2.3"
    build.config.ID = "com.example.app"
    assert build._validate_paths() == 0


@mark.order(4)
def test_build_format_options(build: Build) -> None:
    """
    Checks the shape of the rendered build summary.

    The returned text must start with `OPTIONS:`, a newline and `{`,
    and end with `}`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    options = build._format_options()
    assert options.startswith("OPTIONS:\n{\n")
    assert "FILENAME: tmp" in options
    # Keys that are empty or outside DISPLAY_ORDER (e.g. LOG) are omitted
    assert "LOG:" not in options
    assert options.endswith("}")
    # Rendered keys must follow DISPLAY_ORDER
    keys = [line.strip().split(":")[0] for line in options.splitlines()[2:-1]]
    assert keys == [
        key for key in DISPLAY_ORDER
        if key in vars(build.config) and vars(build.config)[key]
    ]


@mark.order(4)
def test_build_format_options_redacts_sensitive(build: Build) -> None:
    """
    Checks that `_format_options` hides sensitive values.

    Every key in `SENSITIVE_KEYS` is set to a recognizable value and
    the rendered options must not contain any of them. A `PYI_ARGS`
    list containing a password flag must be redacted as well.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    # Give every sensitive option a value that is easy to detect
    for key in SENSITIVE_KEYS:
        setattr(build.config, key, f"super-secret-{key}")
    # Put a secret on the PyInstaller command line as well
    build.config.PYI_ARGS = ["--password", "super-secret-pyi"]
    options = build._format_options()
    assert "super-secret" not in options
    # Every sensitive key must be rendered as a masked value
    for key in SENSITIVE_KEYS:
        assert f"{key}: ***" in options
    # The redacted PYI_ARGS list must still be printed with the value hidden
    assert "PYI_ARGS: ['--password', '***']" in options


@mark.order(4)
def test_build_format_options_redacts_pyi_args_forms(build: Build) -> None:
    """
    Checks that `_format_options` masks every supported secret form in
    `PYI_ARGS`.

    The arguments contain secrets in the separate-argument, `=` and
    glued short-flag forms; the rendered summary must mask all three
    and must not contain any secret value.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    # One secret in each form accepted by `redact_command`
    build.config.PYI_ARGS = [
        "--password", "secret-separate",
        "--password=secret-equals",
        "-Psecret-glued"
    ]
    options = build._format_options()
    # No secret value may reach the summary
    assert "secret-" not in options
    # Each form must be rendered with its value masked
    assert (
        "PYI_ARGS: ['--password', '***', '--password=***', '-P***']"
        in options
    )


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
def test_build_confirm_delete_dirs_declined(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_confirm_delete_dirs` returns `1` when declined.

    A `build` directory exists, the confirmation prompt is enabled and
    `input` answers `n`; the method must return `1`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Create a build directory so the warning branch is reached
    tmp_file(dir_="build")
    with monkeypatch.context() as m:
        # Enable the confirmation prompt
        m.setitem(build.config.__dict__, "NO_CONFIRM", False)
        # Answer the prompt with `n`
        m.setattr("builtins.input", lambda _: "n")
        assert build._confirm_delete_dirs() == 1


@mark.order(4)
def test_build_confirm_delete_dirs_empty_input(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_confirm_delete_dirs` treats an empty answer as a
    decline.

    Pressing Enter sends an empty string to `input`; the response is
    uppercased and compared with `Y`, so an empty answer must return
    `1` and leave the `build` directory in place, even though the
    prompt text shows `Y` as the default.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Create a build directory so the deletion branch is reached
    tmp_file(dir_="build")
    with monkeypatch.context() as m:
        # Enable the confirmation prompt
        m.setitem(build.config.__dict__, "NO_CONFIRM", False)
        # Answer the prompt with an empty line
        m.setattr("builtins.input", lambda _: "")
        assert build._confirm_delete_dirs() == 1
    # An empty answer must not delete the directory
    assert exists("build")


@mark.order(4)
@mark.parametrize(
    "answer,code",
    (
        ("y", 0),
        ("Y", 0),
        ("yes", 1),
        ("Y ", 1)
    )
)
def test_build_confirm_delete_dirs_answer_forms(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch,
    answer: str,
    code: int
) -> None:
    """
    Checks how `_confirm_delete_dirs` interprets different answers.

    The answer is uppercased but not stripped or truncated, so a single
    `y`/`Y` confirms deletion while `yes` and `Y ` (with a trailing
    space) are treated as a decline and must leave the directory in
    place.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param answer: Answer sent to the prompt
    :type answer: str
    :param code: Expected return code
    :type code: int
    """
    # Create a build directory so the deletion branch is reached
    tmp_file(dir_="build")
    with monkeypatch.context() as m:
        # Enable the confirmation prompt
        m.setitem(build.config.__dict__, "NO_CONFIRM", False)
        # Answer the prompt with the given form
        m.setattr("builtins.input", lambda _: answer)
        assert build._confirm_delete_dirs() == code
    # Only an accepted answer may delete the directory
    assert exists("build") is (code == 1)


@mark.order(4)
def test_build_confirm_delete_dirs_eof(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_confirm_delete_dirs` declines when stdin is closed.

    With a closed stdin `input` raises `EOFError`; the method treats
    that as a decline, returns `1` and leaves the `build` directory in
    place rather than deleting it without an answer.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Create a build directory so the prompt is reached
    tmp_file(dir_="build")
    def eof_input(_: str) -> str:
        # Stand in for non-interactive stdin
        raise EOFError
    with monkeypatch.context() as m:
        # Enable the confirmation prompt
        m.setitem(build.config.__dict__, "NO_CONFIRM", False)
        # Prompting against closed stdin must fail loudly
        m.setattr("builtins.input", eof_input)
        # A prompt that cannot be answered is a refusal, not a deletion
        assert build._confirm_delete_dirs() == 1
    # The directory must survive an unanswered prompt
    assert exists("build")


@mark.order(4)
def test_build_confirm_delete_dirs_error_log_prompts(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_confirm_delete_dirs` still prompts at `ERROR` level.

    A `build` directory exists, the confirmation prompt is enabled and
    `LOG` is set to `ERROR`; the log level must not bypass the prompt,
    so an answer of `y` is required before the directory is deleted.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Create a build directory so the deletion branch is reached
    tmp_file(dir_="build")
    # The prompt must be shown regardless of the log level
    def yes_input(_: str) -> str:
        # Confirm the deletion
        return "y"
    with monkeypatch.context() as m:
        # Enable the confirmation prompt
        m.setitem(build.config.__dict__, "NO_CONFIRM", False)
        # Use the log level that used to skip the prompt
        m.setitem(build.config.__dict__, "LOG", "ERROR")
        # Answer the prompt with `y`
        m.setattr("builtins.input", yes_input)
        assert build._confirm_delete_dirs() == 0
    assert not exists("build")


@mark.order(4)
def test_build_confirm_delete_dirs_only_dist(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_confirm_delete_dirs` handles `dist` on its own.

    Only `dist` exists and `NO_CONFIRM` is set; deletion must proceed
    without prompting, the method must return `0` and `dist` must be
    removed.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Only the `dist` directory exists
    tmp_file(dir_="dist", path="artifact.txt")
    # Prompting without confirmation means the guard is missing
    def fail_input(_: str) -> str:
        # Any prompt is a failure
        raise AssertionError("Deletion prompted without confirmation")
    with monkeypatch.context() as m:
        # Deletion proceeds without prompting
        m.setitem(build.config.__dict__, "NO_CONFIRM", True)
        # Any prompt fails the test
        m.setattr("builtins.input", fail_input)
        assert build._confirm_delete_dirs() == 0
    assert not exists("dist")


@mark.order(4)
def test_build_set_up_venv(build: Build, tmp_file: TmpFile, py: str) -> None:
    """
    Checks that `_set_up_venv` creates a usable interpreter.

    The build is pointed at a temporary directory as its virtual
    environment, `_set_up_venv` is run, and the interpreter path (or
    that path with a `.exe` suffix on Windows) must then exist.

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
def test_build_set_up_venv_pins_pyinstaller(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks the pip commands issued by `_set_up_venv`.

    The environment is created at `self.venv`; when `REQUIREMENTS` is
    set, a `pip install -r` command must be run first, followed by a
    command that installs PyInstaller pinned to `self.pyi_version`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    _, req = tmp_file(dir_="reqs", path="requirements.txt")
    # Record environment creation and pip invocations
    created = []
    commands = []
    def fake_create(path: str, **kwargs: object) -> None:
        # Record the environment path; kwargs are not under test
        created.append(path)
    def fake_run(
        cmd: list[str],
        method: object = None,
        **kwargs: object
    ) -> str:
        # Record the pip command without executing it
        commands.append(cmd)
        return ""
    with monkeypatch.context() as m:
        # Skip the real venv creation and pip runs
        m.setattr("pydeployment.build.create", fake_create)
        m.setattr(build, "run_command", fake_run)
        # Supply a requirements file and a recognizable PyInstaller pin
        m.setitem(build.config.__dict__, "REQUIREMENTS", req)
        m.setattr(build, "pyi_version", "9.9.9")
        assert build._set_up_venv() == 0
    assert created == [build.venv]
    assert commands[0] == [build.py, "-m", "pip", "install", "-r", req]
    assert commands[1] == [
        build.py, "-m", "pip", "install", "pyinstaller==9.9.9"
    ]


@mark.order(4)
def test_build_set_up_venv_unpinned_pyinstaller(
    build: Build,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_set_up_venv` installs unpinned PyInstaller when no
    version is set.

    With `pyi_version` cleared and no requirements file, the only pip
    command must install plain `pyinstaller` without a version pin.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    commands = []
    def fake_create(path: str, **kwargs: object) -> None:
        # Skip the real environment creation
        pass
    def fake_run(
        cmd: list[str],
        method: object = None,
        **kwargs: object
    ) -> str:
        # Record the pip command without executing it
        commands.append(cmd)
        return ""
    with monkeypatch.context() as m:
        # Skip the real venv creation and pip runs
        m.setattr("pydeployment.build.create", fake_create)
        m.setattr(build, "run_command", fake_run)
        # Clear the requirements file and PyInstaller pin
        m.setitem(build.config.__dict__, "REQUIREMENTS", None)
        m.setattr(build, "pyi_version", None)
        assert build._set_up_venv() == 0
    assert commands == [[build.py, "-m", "pip", "install", "pyinstaller"]]


@mark.order(4)
def test_build_set_up_venv_requirements_without_pin(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_set_up_venv` installs unpinned PyInstaller after the
    requirements file when no PyInstaller version is set.

    With `REQUIREMENTS` set and `pyi_version` cleared, the requirements
    file must be installed first and PyInstaller must be installed
    without a version pin.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    _, req = tmp_file(dir_="reqs", path="requirements.txt")
    # Record the pip invocations that are attempted
    commands = []
    def fake_create(path: str, **kwargs: object) -> None:
        # Skip the real environment creation
        pass
    def fake_run(
        cmd: list[str],
        method: object = None,
        **kwargs: object
    ) -> str:
        # Record the pip command without executing it
        commands.append(cmd)
        return ""
    with monkeypatch.context() as m:
        # Skip the real venv creation and pip runs
        m.setattr("pydeployment.build.create", fake_create)
        m.setattr(build, "run_command", fake_run)
        # Supply a requirements file but no PyInstaller pin
        m.setitem(build.config.__dict__, "REQUIREMENTS", req)
        m.setattr(build, "pyi_version", None)
        assert build._set_up_venv() == 0
    # The requirements file is installed first, then unpinned PyInstaller
    assert commands == [
        [build.py, "-m", "pip", "install", "-r", req],
        [build.py, "-m", "pip", "install", "pyinstaller"]
    ]


@mark.order(4)
def test_build_set_up_venv_warns_without_pin(
    build: Build,
    monkeypatch: MonkeyPatch,
    caplog: LogCaptureFixture
) -> None:
    """
    Checks that `_set_up_venv` warns when PyInstaller is unpinned.

    With `pyi_version` cleared, pip must be asked for bare `pyinstaller`
    and a warning must report that the latest release will be used.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param caplog: Log capture fixture
    :type caplog: _pytest.logging.LogCaptureFixture
    """
    # Record the pip invocations that are attempted
    commands = []
    def fake_create(path: str, **kwargs: object) -> None:
        # Skip the real environment creation
        pass
    def fake_run(
        cmd: list[str],
        method: object = None,
        **kwargs: object
    ) -> str:
        # Record the pip command without executing it
        commands.append(cmd)
        return ""
    with caplog.at_level("WARNING", logger="PyDeployment"):
        with monkeypatch.context() as m:
            # Skip the real venv creation and pip runs
            m.setattr("pydeployment.build.create", fake_create)
            m.setattr(build, "run_command", fake_run)
            # Supply no PyInstaller pin
            m.setattr(build, "pyi_version", None)
            assert build._set_up_venv() == 0
    # The bare package must be installed and the missing pin reported
    assert commands == [[build.py, "-m", "pip", "install", "pyinstaller"]]
    assert "without a version pin" in caplog.text


@mark.order(4)
def test_build_set_up_venv_requirements_failure_stops_pyinstaller(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that a failed requirements installation aborts setup.

    The environment creation is stubbed and the command runner is
    replaced with a stub raising `CalledProcessError`; `_set_up_venv`
    must propagate the error and must not go on to install PyInstaller.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    _, req = tmp_file(dir_="reqs", path="requirements.txt")
    # Record the pip invocations that are attempted
    commands = []
    def fake_create(path: str, **kwargs: object) -> None:
        # Skip the real environment creation
        pass
    def fail_run(
        cmd: list[str],
        method: object = None,
        **kwargs: object
    ) -> str:
        # Record the command and stand in for a non-zero pip exit
        commands.append(cmd)
        raise CalledProcessError(1, cmd)
    with monkeypatch.context() as m:
        # Skip the real venv creation and pip runs
        m.setattr("pydeployment.build.create", fake_create)
        m.setattr(build, "run_command", fail_run)
        # Supply a requirements file so the first pip step runs
        m.setitem(build.config.__dict__, "REQUIREMENTS", req)
        with raises(CalledProcessError):
            build._set_up_venv()
    # PyInstaller must not be installed after the requirements step fails
    assert len(commands) == 1


@mark.order(4)
def test_build_set_up_venv_creation_failure(
    build: Build,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that a failed environment creation aborts setup.

    `create` is replaced with a stub raising `OSError`; `_set_up_venv`
    must propagate the error and must not run any pip command.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Record any pip command that might run
    commands = []
    def fail_create(path: str, **kwargs: object) -> None:
        # Stand in for a failed virtual environment creation
        raise OSError("venv creation failed")
    def fake_run(
        cmd: list[str],
        method: object = None,
        **kwargs: object
    ) -> str:
        # Record the pip command without executing it
        commands.append(cmd)
        return ""
    with monkeypatch.context() as m:
        # Skip the real venv creation and pip runs
        m.setattr("pydeployment.build.create", fail_create)
        m.setattr(build, "run_command", fake_run)
        with raises(OSError):
            build._set_up_venv()
    # No pip command may run when the environment cannot be created
    assert not commands


@mark.order(4)
def test_build_set_up_venv_create_options(
    build: Build,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks the options handed to `venv.create` by `_set_up_venv`.

    The environment must be created from scratch with pip and upgraded
    dependencies, and without system site packages; `create` and the
    command runner are stubbed so no environment is actually built.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Record the keyword options passed to environment creation
    options = {}
    def fake_create(path: str, **kwargs: object) -> None:
        # Capture the creation options without creating an environment
        options.update(kwargs)
    def fake_run(
        cmd: list[str],
        method: object = None,
        **kwargs: object
    ) -> str:
        # Skip the pip commands without executing them
        return ""
    with monkeypatch.context() as m:
        # Skip the real venv creation and pip runs
        m.setattr("pydeployment.build.create", fake_create)
        m.setattr(build, "run_command", fake_run)
        assert build._set_up_venv() == 0
    # The environment must be recreated (not reused) with pip available
    assert options["clear"] is True
    assert options["with_pip"] is True
    assert options["upgrade_deps"] is True
    assert options["system_site_packages"] is False


@mark.order(4)
def test_build_set_up_venv_refuses_non_venv_directory(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_set_up_venv` refuses to clear a non-empty directory
    that is not a virtual environment.

    The environment path is pointed at a directory holding a regular
    file and no `pyvenv.cfg`; `_set_up_venv` must return `1` without
    creating an environment or running any pip command, so data in a
    user directory is not deleted.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A non-empty directory that was never a virtual environment
    d, _ = tmp_file(dir_="not-a-venv", path="artifact.txt")
    build.venv = d
    # Any creation or pip command means the guard is missing
    def fail(message: str) -> object:
        # Reaching this stub means the directory was not protected
        raise AssertionError(message)
    def fail_create(path: str, **kwargs: object) -> None:
        # Creating an environment would clear the directory
        raise AssertionError("venv.create must not be called")
    with monkeypatch.context() as m:
        # Guard against clearing the directory and running pip
        m.setattr("pydeployment.build.create", fail_create)
        m.setattr(
            build,
            "run_command",
            lambda cmd, method=None, **kw: fail("pip must not run")
        )
        assert build._set_up_venv() == 1
    # The directory and its contents must survive the refusal
    assert exists(join(d, "artifact.txt"))


@mark.order(4)
def test_build_set_up_venv_refuses_symlinked_venv(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_set_up_venv` refuses a symlinked environment path.

    The `VENV` attribute is pointed at a symlink to a real directory
    holding `pyvenv.cfg` and a regular file, so the non-empty directory
    guard alone would pass and `venv.create(clear=True)` would clear
    the link target. `_set_up_venv` must return `1` without creating an
    environment or running any pip command, and the target and its
    contents must survive.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A real directory that looks like an existing virtual environment
    d, _ = tmp_file(dir_="real-venv", path="artifact.txt")
    with open(join(d, "pyvenv.cfg"), "w", encoding="utf-8") as f:
        f.write("home = /usr/bin\n")
    # A symlink pointing at that directory stands in for `VENV`
    link_dir = tmp_file(dir_="links")[0]
    link = join(link_dir, "venv")
    symlink(d, link)
    build.venv = link
    build.py = join(link, PYEXE)
    # Any creation or pip command means the guard is missing
    def fail(message: str) -> object:
        # Reaching this stub means the link was not protected
        raise AssertionError(message)
    def fail_create(path: str, **kwargs: object) -> None:
        # Creating an environment would clear the link target
        raise AssertionError("venv.create must not be called")
    with monkeypatch.context() as m:
        # Guard against clearing the target and running pip
        m.setattr("pydeployment.build.create", fail_create)
        m.setattr(
            build,
            "run_command",
            lambda cmd, method=None, **kw: fail("pip must not run")
        )
        assert build._set_up_venv() == 1
    # The target and its contents must survive the refusal
    assert exists(join(d, "artifact.txt"))
    assert exists(join(d, "pyvenv.cfg"))


@mark.order(4)
def test_build_clean(build: Build) -> None:
    """
    Checks that `_clean` returns `0` when there are no artifacts.

    Neither `build` nor `dist` exists in the test configuration, so
    `_clean` takes the early-return path and still reports `0`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    """
    assert build._clean() == 0


@mark.order(4)
def test_build_clean_removes_artifacts(
    build: Build,
    tmp_file: TmpFile
) -> None:
    """
    Checks that `_clean` removes existing build and dist directories.

    Both directories are created with a file inside, `_clean` is run,
    and neither directory may remain afterward. This exercises the
    deletion path rather than the early-return path used when the
    directories do not exist.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    tmp_file(dir_="build", path="artifact.txt")
    tmp_file(dir_="dist", path="artifact.txt")
    assert build._clean() == 0
    assert not exists("build")
    assert not exists("dist")


@mark.order(4)
def test_build_clean_removes_readonly_file(
    build: Build,
    tmp_file: TmpFile
) -> None:
    """
    Checks that `_clean` removes read-only artifacts.

    A file inside `build` is made read-only before `_clean` runs, so
    the chmod branch that exists to address Windows permission errors
    is exercised; the directory must be gone afterward.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    _, p = tmp_file(dir_="build", path="readonly.txt")
    # Make the artifact read-only so deletion needs the chmod fixup
    chmod(p, 0o444)
    assert build._clean() == 0
    assert not exists("build")


@mark.order(4)
def test_build_clean_refuses_symlinked_build_dir(
    build: Build,
    tmp_file: TmpFile
) -> None:
    """
    Checks that `_clean` refuses to delete through a symlinked `build`.

    A real directory outside the build tree is linked to as `build`;
    `_clean` must return `1`, leave the real directory intact, and not
    remove the symlink.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    target = tmp_file(dir_="real", path="artifact.txt")[0]
    symlink(target, "build")
    assert build._clean() == 1
    assert exists(target)
    assert exists(join(target, "artifact.txt"))


@mark.order(4)
def test_build_clean_refuses_broken_symlink(
    build: Build,
    tmp_file: TmpFile
) -> None:
    """
    Checks that `_clean` refuses a `build` entry that is a broken symlink.

    `exists` follows the link and reports `False`, so the entry must be
    caught through `islink` instead of being skipped.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    target = tmp_file(dir_="gone")[0]
    symlink(join(target, "missing"), "build")
    assert build._clean() == 1


@mark.order(4)
def test_build_clean_skips_symlink_inside_build(
    build: Build,
    tmp_file: TmpFile
) -> None:
    """
    Checks that `_clean` does not follow or chmod a symlink inside
    `build`.

    A file outside the build tree is linked from inside `build`; the
    link must be skipped by the permission fixup, the `build` directory
    must be removed with `rmtree` and the target file must survive
    untouched.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    # A file outside the build tree that the symlink points at
    _, target = tmp_file(dir_="real", path="artifact.txt")
    # A build directory holding a link to that file
    d, _ = tmp_file(dir_="build", path="artifact.txt")
    symlink(target, join(d, "link.txt"))
    assert build._clean() == 0
    # The directory and the link must be gone, the target must survive
    assert not exists("build")
    assert exists(target)


@mark.order(4)
def test_build_clean_skips_symlinked_directory(
    build: Build,
    tmp_file: TmpFile
) -> None:
    """
    Checks that `_clean` does not chmod through a symlinked directory.

    A directory outside the build tree holds a read-only file and is
    linked from inside `build`; the link must be skipped by the
    permission fixup, the `build` directory must be removed, and the
    target file must keep its read-only mode.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    # A read-only file in a directory outside the build tree
    target_dir, target = tmp_file(dir_="real", path="ro.txt")
    chmod(target, 0o444)
    # A build directory holding a link to that directory
    d, _ = tmp_file(dir_="build", path="artifact.txt")
    symlink(target_dir, join(d, "linkdir"))
    assert build._clean() == 0
    # The directory and the link must be gone, the target must survive
    # with its read-only mode intact, so the fixup did not follow it
    assert not exists("build")
    assert exists(target)
    assert not access(target, W_OK)


@mark.order(4)
def test_build_move_app(build: Build, tmp_file: TmpFile) -> None:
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
    # The package must now live in the configured output directory
    assert exists(join(build.config.OUTDIR, basename(p)))
    # A missing output directory, including its parents, must be created
    nested = tmp_file(dir_="nested")[0]
    build.config.OUTDIR = join(nested, "does", "not", "exist")
    _, q = tmp_file(dir_="pkg", path="pkg.bin")
    assert build._move_app(q) == 0
    assert exists(join(build.config.OUTDIR, basename(q)))


@mark.order(4)
def test_build_move_app_warns_when_overwriting(
    build: Build,
    tmp_file: TmpFile,
    caplog: LogCaptureFixture
) -> None:
    """
    Checks that `_move_app` warns when a package already exists in the
    output directory.

    A file with the same base name as the package is placed in
    `OUTDIR` beforehand; the move must still succeed, return `0`,
    replace the old file and log a warning naming the overwritten path.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param caplog: Log capture fixture
    :type caplog: _pytest.logging.LogCaptureFixture
    """
    # An existing output file with the same name as the package
    out = tmp_file(dir_="out")[0]
    with open(join(out, "pkg.bin"), "w", encoding="utf-8") as f:
        f.write("old")
    # The package to move shares that base name
    _, p = tmp_file(dir_="pkg", path="pkg.bin")
    build.config.OUTDIR = out
    with caplog.at_level("WARNING", logger="PyDeployment"):
        assert build._move_app(p) == 0
    # Overwrite must be reported and the old file replaced
    assert "Overwriting existing file" in caplog.text
    assert exists(join(out, "pkg.bin"))
    assert not exists(p)


@mark.order(4)
def test_build_move_app_failure(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_move_app` returns `1` when moving the package fails.

    The module-level `move` function is replaced with a stub raising
    `ShutilError`; `_move_app` must catch it and return `1`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A temporary package path
    _, p = tmp_file(path="tmp.txt")
    # Stub that always fails the move
    def fail_move(src: str, dst: str) -> None:
        raise ShutilError("move failed")
    with monkeypatch.context() as m:
        # Make the file move raise a shutil error
        m.setattr("pydeployment.build.move", fail_move)
        assert build._move_app(p) == 1


@mark.order(4)
def test_build_run_success(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run` sequences the build steps and returns `0`.

    Every step that touches the filesystem or spawns PyInstaller is
    replaced with a stub returning success, and `run` must return `0`
    after calling validation, environment setup, packaging, cleaning
    and the final move.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Record the order in which the steps are called
    calls = []
    # A package path the stubbed move step can consume
    _, p = tmp_file(path="tmp.txt")
    with monkeypatch.context() as m:
        # Stub the path validation step
        m.setattr(build, "_validate_paths", lambda: calls.append("validate") or 0)
        # Stub virtual environment creation
        m.setattr(build, "_set_up_venv", lambda: calls.append("venv") or 0)
        # Stub packaging
        m.setattr(build, "make_app", lambda: calls.append("make") or p)
        # Stub artifact cleanup
        m.setattr(build, "_clean", lambda: calls.append("clean") or 0)
        # Stub the final move
        m.setattr(build, "_move_app", lambda package: calls.append("move") or 0)
        assert build.run() == 0
    # Validation must happen before anything is built
    assert calls[0] == "validate"
    # All steps must have run, ending with the move
    assert calls == ["validate", "venv", "make", "clean", "move"]


@mark.order(4)
def test_build_run_archive(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run` packages with `make_arc` when `ARCHIVE` is set.

    Every step is stubbed and the recorded call order must show that
    archive packaging was used instead of application packaging.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Record the order in which the steps are called
    calls = []
    # A package path the stubbed move step can consume
    _, p = tmp_file(path="tmp.txt")
    with monkeypatch.context() as m:
        # Enable archive mode
        m.setitem(build.config.__dict__, "ARCHIVE", True)
        # Stub the steps that touch the filesystem
        m.setattr(
            build,
            "_validate_paths",
            lambda: calls.append("validate") or 0
        )
        m.setattr(build, "_set_up_venv", lambda: calls.append("venv") or 0)
        m.setattr(build, "make_arc", lambda: calls.append("archive") or p)
        m.setattr(build, "make_app", lambda: calls.append("app") or p)
        m.setattr(build, "_clean", lambda: calls.append("clean") or 0)
        m.setattr(
            build,
            "_move_app",
            lambda package: calls.append(("move", package)) or 0
        )
        assert build.run() == 0
        # Archive packaging must replace application packaging
        assert calls == ["validate", "venv", "archive", "clean", ("move", p)]


@mark.order(4)
def test_build_run_make_app_failure(
    build: Build,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run` returns a packaging failure code unchanged.

    `make_app` is replaced with a stub returning `1`; `run` must
    return `1` and must not run cleanup or the final move.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Record calls made after packaging
    calls = []
    with monkeypatch.context() as m:
        # Stub every step around packaging
        m.setattr(build, "_validate_paths", lambda: 0)
        m.setattr(build, "_set_up_venv", lambda: 0)
        m.setattr(build, "make_app", lambda: 1)
        m.setattr(build, "_clean", lambda: calls.append("clean") or 0)
        m.setattr(build, "_move_app", lambda package: calls.append("move") or 0)
        assert build.run() == 1
        # Packaging failure must stop cleanup and the move
        assert "clean" not in calls
        assert "move" not in calls


@mark.order(4)
def test_build_run_propagates_make_app_exception(
    build: Build,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run` propagates an exception raised while packaging.

    `make_app` is replaced with a stub raising `CalledProcessError`, as
    a failing PyInstaller run does; `run` must let the error reach the
    caller and must not run cleanup or the final move.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Record calls made after packaging
    calls = []
    def fail_make() -> str:
        # Stand in for a PyInstaller failure during packaging
        raise CalledProcessError(1, ["pyinstaller"])
    with monkeypatch.context() as m:
        # Stub the steps around packaging
        m.setattr(build, "_validate_paths", lambda: 0)
        m.setattr(build, "_set_up_venv", lambda: 0)
        m.setattr(build, "make_app", fail_make)
        m.setattr(build, "_clean", lambda: calls.append("clean") or 0)
        m.setattr(
            build, "_move_app", lambda package: calls.append("move") or 0
        )
        with raises(CalledProcessError):
            build.run()
    # A packaging exception must stop cleanup and the move
    assert "clean" not in calls
    assert "move" not in calls


@mark.order(4)
def test_build_run_make_arc_failure(
    build: Build,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run` returns an archive packaging failure code.

    With `ARCHIVE` set and `make_arc` stubbed to return `1`, `run` must
    return `1` and must not run cleanup or the final move.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Record calls made after packaging
    calls = []
    with monkeypatch.context() as m:
        # Enable archive mode and stub the steps around packaging
        m.setitem(build.config.__dict__, "ARCHIVE", True)
        m.setattr(build, "_validate_paths", lambda: 0)
        m.setattr(build, "_set_up_venv", lambda: 0)
        m.setattr(build, "make_arc", lambda: 1)
        m.setattr(build, "_clean", lambda: calls.append("clean") or 0)
        m.setattr(build, "_move_app", lambda package: calls.append("move") or 0)
        assert build.run() == 1
        # Packaging failure must stop cleanup and the move
        assert "clean" not in calls
        assert "move" not in calls


@mark.order(4)
def test_build_run_validation_failure(
    build: Build,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run` stops when path validation fails.

    `_validate_paths` is stubbed to return `1`; `run` must return `1`
    without setting up the environment, packaging or moving anything.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Record any step that would run after validation
    calls = []
    with monkeypatch.context() as m:
        # Fail path validation
        m.setattr(build, "_validate_paths", lambda: 1)
        # Stub the remaining steps
        m.setattr(build, "_set_up_venv", lambda: calls.append("venv") or 0)
        m.setattr(build, "make_app", lambda: calls.append("make") or "")
        assert build.run() == 1
        # Nothing may run after a failed validation
        assert not calls


@mark.order(4)
def test_build_run_venv_failure_code(
    build: Build,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run` stops when `_set_up_venv` returns a failure code.

    `_validate_paths` is stubbed to succeed and `_set_up_venv` to
    return `1`; `run` must return `1` without calling packaging, so a
    non-zero environment-setup code is not silently ignored.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Record whether packaging ran
    calls = []
    with monkeypatch.context() as m:
        # Validate paths and reach environment setup
        m.setattr(build, "_validate_paths", lambda: 0)
        # Report a failed environment setup through the return code
        m.setattr(build, "_set_up_venv", lambda: 1)
        # Record packaging in case the failure is swallowed
        m.setattr(build, "make_app", lambda: calls.append("make") or "")
        assert build.run() == 1
        # Packaging must not run after environment setup fails
        assert not calls


@mark.order(4)
def test_build_run_propagates_venv_failure(
    build: Build,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run` aborts when setting up the virtual environment
    raises.

    `_validate_paths` succeeds and `_set_up_venv` raises
    `CalledProcessError`, as the module-level command runner does when
    `pip install` exits non-zero; `run` must propagate the error and
    must not call packaging.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Record whether packaging ran
    calls = []
    def fail_venv() -> int:
        # Stand in for a failed pip installation
        raise CalledProcessError(1, ["pip", "install", "pyinstaller"])
    def fake_make() -> str:
        # Record packaging if it is reached
        calls.append("make")
        return ""
    with monkeypatch.context() as m:
        # Validate paths and reach environment setup
        m.setattr(build, "_validate_paths", lambda: 0)
        # Fail environment setup
        m.setattr(build, "_set_up_venv", fail_venv)
        # Record packaging in case the failure is swallowed
        m.setattr(build, "make_app", fake_make)
        with raises(CalledProcessError):
            build.run()
    # Packaging must not run after environment setup fails
    assert not calls


@mark.order(4)
def test_build_run_move_app_failure(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run` returns the failure code from `_move_app`.

    Every earlier step is stubbed to succeed, packaging returns a
    temporary path and `_move_app` is stubbed to return `1`; `run`
    must return `1` rather than reporting success.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A package path the stubbed packaging step can return
    _, p = tmp_file(path="tmp.txt")
    with monkeypatch.context() as m:
        # Stub the steps before the move
        m.setattr(build, "_validate_paths", lambda: 0)
        m.setattr(build, "_set_up_venv", lambda: 0)
        m.setattr(build, "make_app", lambda: p)
        m.setattr(build, "_clean", lambda: 0)
        # Fail the final move while recording the package path
        received = []
        m.setattr(
            build,
            "_move_app",
            lambda package: received.append(package) or 1
        )
        assert build.run() == 1
        # `run` must hand packaging's returned path to `_move_app`
        assert received == [p]


@mark.order(4)
def test_build_run_clean_failure(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run` returns the failure code from `_clean`.

    Every earlier step is stubbed to succeed and packaging returns a
    temporary path, but the final cleanup is stubbed to return `1`;
    `run` must return `1` without moving the package.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A package path the stubbed packaging step can return
    _, p = tmp_file(path="tmp.txt")
    # Record whether the package was moved
    calls = []
    with monkeypatch.context() as m:
        # Stub the steps before cleanup
        m.setattr(build, "_validate_paths", lambda: 0)
        m.setattr(build, "_set_up_venv", lambda: 0)
        m.setattr(build, "make_app", lambda: p)
        # Fail the final cleanup
        m.setattr(build, "_clean", lambda: 1)
        # Record a move in case the failure is swallowed
        m.setattr(
            build, "_move_app", lambda package: calls.append(package) or 0
        )
        assert build.run() == 1
    # A failed cleanup must stop before the package is moved
    assert not calls


@mark.order(4)
def test_build_run_skips_confirmation_at_warning(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run` does not ask for confirmation at `WARNING` level.

    `LOG` is set to `WARNING` and `NO_CONFIRM` is cleared, while
    `input` is replaced with a stub that fails the test if it is
    called; `run` must succeed without prompting.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A package path the stubbed packaging step can return
    _, p = tmp_file(path="tmp.txt")
    # Prompting at this log level means the guard is missing
    def fail_input(_: str) -> str:
        # Any prompt is a failure
        raise AssertionError("Build prompted at WARNING level")
    with monkeypatch.context() as m:
        # Use a log level that skips the confirmation prompt
        m.setitem(build.config.__dict__, "LOG", "WARNING")
        # Enable prompting in case it is not skipped
        m.setitem(build.config.__dict__, "NO_CONFIRM", False)
        # Stub the steps that touch the filesystem
        m.setattr(build, "_validate_paths", lambda: 0)
        m.setattr(build, "_set_up_venv", lambda: 0)
        m.setattr(build, "make_app", lambda: p)
        m.setattr(build, "_clean", lambda: 0)
        m.setattr(build, "_move_app", lambda package: 0)
        # Any prompt fails the test
        m.setattr("builtins.input", fail_input)
        assert build.run() == 0


@mark.order(4)
def test_build_run_pyinstaller_warning_log_level(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run_pyinstaller` translates `WARNING` to `WARN`.

    PyInstaller does not accept `--log WARNING`; with `LOG` set to
    `WARNING`, the recorded command must pass `--log WARN`. The command
    runner is stubbed and the generated spec file is staged so the
    move into `build` succeeds.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The `build` directory receives the moved spec file
    tmp_file(dir_="build")
    # A script target and the spec file PyInstaller would generate
    _, p = tmp_file(path="app.py")
    with open("app.spec", "w", encoding="utf-8") as f:
        f.write("")
    # Record the command handed to the stub
    commands = []
    with monkeypatch.context() as m:
        # Use the log level that needs translating
        m.setitem(build.config.__dict__, "LOG", "WARNING")
        # Skip the real PyInstaller run
        m.setattr(
            build,
            "run_command",
            lambda cmd, method=None, **kw: commands.append(cmd) or ""
        )
        assert build.run_pyinstaller(p) == 0
    # PyInstaller must be told `WARN`, not `WARNING`
    index = commands[0].index("--log")
    assert commands[0][index + 1] == "WARN"


@mark.order(4)
@mark.parametrize("name_flag", ("-n", "--name"))
def test_build_run_pyinstaller_moves_generated_spec(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch,
    name_flag: str
) -> None:
    """
    Checks that `run_pyinstaller` moves the spec file PyInstaller
    generates.

    With `-n custom` and `--specpath specs` in `PYI_ARGS` and a spec
    file staged where PyInstaller would write it, the spec file must be
    moved into `build` under the custom name. `run_command` is stubbed
    so PyInstaller is not actually executed.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The `build` directory receives the moved spec file
    tmp_file(dir_="build")
    # The `--specpath` directory holds the generated spec file
    d = tmp_file(dir_="specs")[0]
    with open(join(d, "custom.spec"), "w", encoding="utf-8") as f:
        f.write("")
    # Record the command handed to the stub
    commands = []
    with monkeypatch.context() as m:
        # Provide the name and specpath options
        m.setitem(
            build.config.__dict__, "PYI_ARGS", [
                name_flag, "custom", "--specpath", "specs"
            ]
        )
        # Skip the real PyInstaller run
        m.setattr(
            build,
            "run_command",
            lambda cmd, method=None, **kw: commands.append(cmd) or ""
        )
        assert build.run_pyinstaller("app.py") == 0
    # PyInstaller must have been invoked non-interactively
    assert "--noconfirm" in commands[0]
    assert commands[0][-5:] == [
        "app.py", name_flag, "custom", "--specpath", "specs"
    ]
    # The generated spec file must have been moved into `build`
    assert exists(join("build", "custom.spec"))


@mark.order(4)
def test_build_run_pyinstaller_moves_generated_spec_equals_form(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run_pyinstaller` honors `--name=value` and
    `--specpath=value` in `PYI_ARGS`.

    PyInstaller accepts the equals form for long options; the generated
    spec file must be looked up under the custom name and spec path and
    moved into `build`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The `build` directory receives the moved spec file
    tmp_file(dir_="build")
    # The `--specpath` directory holds the generated spec file
    tmp_file(dir_="specs")
    with open(join("specs", "custom.spec"), "w", encoding="utf-8") as f:
        f.write("")
    # Record the command handed to the stub
    commands = []
    with monkeypatch.context() as m:
        # Use the equals form for both name and spec path
        m.setitem(
            build.config.__dict__, "PYI_ARGS", [
                "--name=custom", "--specpath=specs"
            ]
        )
        # Skip the real PyInstaller run
        m.setattr(
            build,
            "run_command",
            lambda cmd, method=None, **kw: commands.append(cmd) or ""
        )
        assert build.run_pyinstaller("app.py") == 0
    # The generated spec file must have been moved into `build`
    assert exists(join("build", "custom.spec"))
    # PyInstaller must have received the equals-form options unchanged
    assert "--name=custom" in commands[0]
    assert "--specpath=specs" in commands[0]


@mark.order(4)
def test_build_run_pyinstaller_name_flag_without_specpath(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run_pyinstaller` moves a renamed spec file generated in
    the working directory.

    With `-n custom` and no `--specpath` in `PYI_ARGS`, PyInstaller
    writes the spec file beside the current directory; a `custom.spec`
    staged there must be moved into `build`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The `build` directory receives the moved spec file
    tmp_file(dir_="build")
    # The spec file PyInstaller would generate under the custom name
    with open("custom.spec", "w", encoding="utf-8") as f:
        f.write("")
    # Record the command handed to the stub
    commands = []
    with monkeypatch.context() as m:
        # Provide only the name option, so no spec path is set
        m.setitem(build.config.__dict__, "PYI_ARGS", ["-n", "custom"])
        # Skip the real PyInstaller run
        m.setattr(
            build,
            "run_command",
            lambda cmd, method=None, **kw: commands.append(cmd) or ""
        )
        assert build.run_pyinstaller("app.py") == 0
    # PyInstaller must have been invoked non-interactively
    assert "--noconfirm" in commands[0]
    # The renamed spec file must have been moved into `build`
    assert exists(join("build", "custom.spec"))


@mark.order(4)
@mark.parametrize("name_flag", ("-n", "--name"))
@mark.parametrize(
    "bad_name", ("", ".", "..", "sub/app", "../escape", "bad\nname")
)
def test_build_run_pyinstaller_rejects_invalid_name(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch,
    caplog: LogCaptureFixture,
    name_flag: str,
    bad_name: str
) -> None:
    """
    Checks that `run_pyinstaller` rejects an unsafe `-n`/`--name` value.

    The name becomes the basename of the spec file that is moved into
    `build`, so an empty value, a dot-only name or a value with a path
    separator or control character must make the method return `1`. The
    check runs after PyInstaller itself, so the command may have run,
    but no file may be moved into `build`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param caplog: Log capture fixture
    :type caplog: _pytest.logging.LogCaptureFixture
    :param name_flag: Name option spelling under test
    :type name_flag: str
    :param bad_name: Invalid PyInstaller name
    :type bad_name: str
    """
    # The `build` directory receives the moved spec if the check fails
    tmp_file(dir_="build")
    # A script target and the spec file PyInstaller would generate
    _, p = tmp_file(path="app.py")
    # Record the command handed to the stub
    commands = []
    with caplog.at_level("ERROR", logger="PyDeployment"):
        with monkeypatch.context() as m:
            # Supply only the invalid name option
            m.setitem(build.config.__dict__, "PYI_ARGS", [name_flag, bad_name])
            # Skip the real PyInstaller run
            m.setattr(
                build,
                "run_command",
                lambda cmd, method=None, **kw: commands.append(cmd) or ""
            )
            assert build.run_pyinstaller(p) == 1
    # PyInstaller ran, but no spec may have been moved into `build`
    assert len(commands) == 1
    assert listdir("build") == []
    # The refusal must be logged
    assert "Invalid PyInstaller name" in caplog.text


@mark.order(4)
def test_build_run_pyinstaller_spec_target(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run_pyinstaller` leaves a spec target in place.

    With `MODE` set to `SPEC` the target itself is the spec file, so no
    generated spec may be moved into `build`; the PyInstaller command
    must name the target and the file must still exist afterward.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    _, spec = tmp_file(path="app.spec")
    # Record the command handed to the stub
    commands = []
    with monkeypatch.context() as m:
        # A spec target must not trigger the generated-spec move
        m.setitem(build.config.__dict__, "MODE", "SPEC")
        m.setattr(
            build,
            "run_command",
            lambda cmd, method=None, **kw: commands.append(cmd) or ""
        )
        assert build.run_pyinstaller(spec) == 0
    # PyInstaller must be invoked on the spec file itself
    assert commands[0][-1] == spec
    # The user's spec file must not have been moved away
    assert exists(spec)


@mark.order(4)
def test_build_run_pyinstaller_failure_propagates(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that a failing PyInstaller run is not reported as success.

    The build's command runner is replaced with a stub raising
    `CalledProcessError`, as the module-level `run_command` does when
    PyInstaller exits non-zero; `run_pyinstaller` must propagate the
    error and the generated spec file must not be moved into `build`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The `build` directory is where the spec file would be moved
    tmp_file(dir_="build")
    # A script target and the spec file PyInstaller would generate
    _, p = tmp_file(path="app.py")
    with open("app.spec", "w", encoding="utf-8") as f:
        f.write("")
    def fail_run(
        cmd: list[str],
        method: object = None,
        **kwargs: object
    ) -> str:
        # Stand in for a non-zero PyInstaller exit
        raise CalledProcessError(1, cmd)
    with monkeypatch.context() as m:
        # Skip the real PyInstaller run with a failing stub
        m.setattr(build, "run_command", fail_run)
        with raises(CalledProcessError):
            build.run_pyinstaller(p)
    # The generated spec file must not have been moved on failure
    assert not exists(join("build", "app.spec"))
    assert exists("app.spec")


@mark.order(4)
def test_build_run_pyinstaller_missing_generated_spec(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run_pyinstaller` fails when PyInstaller produced no
    spec file.

    The command runner is stubbed to report success without writing the
    spec file PyInstaller would normally generate; the move into
    `build` is unguarded and must surface as `FileNotFoundError`
    instead of being silently skipped.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The `build` directory is where the spec file would be moved
    tmp_file(dir_="build")
    # A script target whose spec file is never created
    _, p = tmp_file(path="app.py")
    with monkeypatch.context() as m:
        # Report a successful PyInstaller run with no generated spec
        m.setattr(build, "run_command", lambda cmd, method=None, **kw: "")
        with raises(FileNotFoundError):
            build.run_pyinstaller(p)


@mark.order(4)
def test_build_run_pyinstaller_refuses_symlinked_build(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch,
    caplog: LogCaptureFixture
) -> None:
    """
    Checks that `run_pyinstaller` refuses to move the generated spec
    into a symlinked `build` directory.

    A real directory outside the build tree is linked to as `build`
    and the spec file PyInstaller would generate is staged in the
    working directory; `run_pyinstaller` must return `1`, leave the
    spec file where it is, and not place it in the link target.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param caplog: Log capture fixture
    :type caplog: _pytest.logging.LogCaptureFixture
    """
    # A real directory outside the build tree that `build` links to
    target = tmp_file(dir_="real", path="artifact.txt")[0]
    symlink(target, "build")
    # A script target and the spec file PyInstaller would generate
    _, p = tmp_file(path="app.py")
    with open("app.spec", "w", encoding="utf-8") as f:
        f.write("")
    with caplog.at_level("ERROR", logger="PyDeployment"):
        with monkeypatch.context() as m:
            # Report a successful PyInstaller run without executing it
            m.setattr(build, "run_command", lambda cmd, method=None, **kw: "")
            assert build.run_pyinstaller(p) == 1
    # The spec must stay beside the source and never reach the target
    assert exists("app.spec")
    assert not exists(join(target, "app.spec"))
    # The refusal must be logged
    assert "symlinked directory" in caplog.text


@mark.order(4)
def test_build_run_skips_venv_and_clean(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run` skips environment setup and cleanup when asked.

    With `VENV` configured and `NO_CLEAN` set, `run` must not call
    `_set_up_venv` or `_clean`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Record the order in which the steps are called
    calls = []
    # A package path the stubbed move step can consume
    _, p = tmp_file(path="tmp.txt")
    with monkeypatch.context() as m:
        # Supply a virtual environment and keep build artifacts
        m.setitem(build.config.__dict__, "VENV", "some-venv")
        m.setitem(build.config.__dict__, "NO_CLEAN", True)
        # Stub the remaining steps
        m.setattr(build, "_validate_paths", lambda: 0)
        m.setattr(build, "_set_up_venv", lambda: calls.append("venv") or 0)
        m.setattr(build, "make_app", lambda: calls.append("make") or p)
        m.setattr(build, "_clean", lambda: calls.append("clean") or 0)
        m.setattr(build, "_move_app", lambda package: calls.append("move") or 0)
        assert build.run() == 0
        # Only packaging and the final move must run
        assert calls == ["make", "move"]


@mark.order(4)
def test_build_run_warns_when_venv_makes_options_inert(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch,
    caplog: LogCaptureFixture
) -> None:
    """
    Checks that `run` warns about options `VENV` disables.

    With `VENV` set, `_set_up_venv` is skipped, so a configured
    `PYI_VERSION` pin and `REQUIREMENTS` file are not applied; both
    must produce a warning, and no pip installation may be attempted.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param caplog: Log capture fixture
    :type caplog: _pytest.logging.LogCaptureFixture
    """
    # A package path the stubbed packaging step can consume
    _, p = tmp_file(path="tmp.txt")
    def fail_venv() -> int:
        # The environment step must not run when VENV is set
        raise AssertionError("_set_up_venv must not be called")
    with caplog.at_level("WARNING", logger="PyDeployment"):
        with monkeypatch.context() as m:
            # Supply the user's own environment with inert options set
            m.setitem(build.config.__dict__, "VENV", ".venv")
            m.setitem(build.config.__dict__, "PYI_VERSION", "6.16.0")
            m.setitem(
                build.config.__dict__, "REQUIREMENTS", "requirements.txt"
            )
            # Stub every remaining step
            m.setattr(build, "_validate_paths", lambda: 0)
            m.setattr(build, "_set_up_venv", fail_venv)
            m.setattr(build, "make_app", lambda: p)
            m.setattr(build, "_clean", lambda: 0)
            m.setattr(build, "_move_app", lambda package: 0)
            assert build.run() == 0
    # Both disabled options must be called out explicitly
    assert "PYI_VERSION is ignored" in caplog.text
    assert "REQUIREMENTS not installed" in caplog.text


@mark.order(4)
def test_build_run_confirm_delete_failure(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run` stops when deleting existing directories is declined.

    A `build` directory is created so the deletion prompt is reached,
    `_validate_paths` is stubbed to succeed, and
    `_confirm_delete_dirs` is stubbed to return `1`; `run` must
    return `1` without starting the build.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Record calls made after the declined deletion
    calls = []
    # Create a build directory so the prompt branch is reached
    tmp_file(dir_="build")
    with monkeypatch.context() as m:
        # Simulate a declined deletion prompt
        m.setattr(build, "_confirm_delete_dirs", lambda: 1)
        # Stub the remaining steps
        m.setattr(build, "_validate_paths", lambda: 0)
        m.setattr(build, "_set_up_venv", lambda: calls.append("venv") or 0)
        m.setattr(build, "make_app", lambda: calls.append("make") or "")
        assert build.run() == 1
        # No build step must run after the declined deletion
        assert not calls


@mark.order(4)
def test_build_run_replaces_existing_artifacts(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run` deletes pre-existing artifacts and then builds.

    `build` and `dist` are created with a file inside and `NO_CONFIRM`
    is set, so the real `_confirm_delete_dirs` removes both without
    prompting; packaging must see neither directory and `run` must
    return `0`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Pre-existing artifacts the build must remove before packaging
    tmp_file(dir_="build", path="artifact.txt")
    tmp_file(dir_="dist", path="artifact.txt")
    # Record the state of the artifact directories at packaging time
    observed = []
    # A package path the stubbed move step can consume
    _, p = tmp_file(dir_="pkg", path="pkg.bin")
    def fake_make() -> str:
        # Record whether the old directories were deleted first
        observed.append((exists("build"), exists("dist")))
        return p
    with monkeypatch.context() as m:
        # Deletion proceeds without prompting
        m.setitem(build.config.__dict__, "NO_CONFIRM", True)
        # Stub the steps that would touch the filesystem
        m.setattr(build, "_validate_paths", lambda: 0)
        m.setattr(build, "_set_up_venv", lambda: 0)
        m.setattr(build, "make_app", fake_make)
        m.setattr(build, "_move_app", lambda package: 0)
        assert build.run() == 0
    # Both directories must have been gone before packaging started
    assert observed == [(False, False)]
    # The final cleanup must have removed them again
    assert not exists("build")
    assert not exists("dist")


@mark.order(4)
def test_build_run_declined_confirmation(
    build: Build,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run` aborts when the build is not confirmed.

    `NO_CONFIRM` is cleared so the prompt is shown, `input` is
    replaced with a stub answering `n`, and `make_app` is replaced
    with a stub that fails the test if called. `run` must return `1`
    without starting a build.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A build must never start after a declined prompt
    def fail() -> str:
        # Reaching packaging means the prompt was ignored
        raise AssertionError("Build started without confirmation")
    with monkeypatch.context() as m:
        # Enable the confirmation prompt
        m.setitem(build.config.__dict__, "NO_CONFIRM", False)
        # Validate paths successfully so the prompt is reached
        m.setattr(build, "_validate_paths", lambda: 0)
        # Answer the prompt with `n`
        m.setattr("builtins.input", lambda _: "n")
        # Guard against building anyway
        m.setattr(build, "make_app", fail)
        assert build.run() == 1


@mark.order(4)
def test_build_run_confirmation_eof(
    build: Build,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run` declines when the build confirmation has no
    stdin.

    With `NO_CONFIRM` cleared and `input` raising `EOFError`, as on
    non-interactive stdin, `run` must return `1` and must not start
    packaging.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A build must never start when the prompt cannot be answered
    def fail() -> str:
        # Reaching packaging means the prompt was bypassed
        raise AssertionError("Build started without confirmation")
    def eof_input(_: str) -> str:
        # Stand in for non-interactive stdin
        raise EOFError
    with monkeypatch.context() as m:
        # Enable the confirmation prompt
        m.setitem(build.config.__dict__, "NO_CONFIRM", False)
        # Validate paths successfully so the prompt is reached
        m.setattr(build, "_validate_paths", lambda: 0)
        # Prompting against closed stdin must fail loudly
        m.setattr("builtins.input", eof_input)
        # Guard against building anyway
        m.setattr(build, "make_app", fail)
        assert build.run() == 1


@mark.order(4)
def test_build_run_accepts_confirmation(
    build: Build,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `run` proceeds when the build confirmation is accepted.

    `NO_CONFIRM` is cleared and `input` answers `y`; the packaging step
    must run and `run` must return `0`.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Record whether packaging ran
    calls = []
    # A package path the stubbed move step can consume
    _, p = tmp_file(path="tmp.txt")
    with monkeypatch.context() as m:
        # Enable the confirmation prompt
        m.setitem(build.config.__dict__, "NO_CONFIRM", False)
        # Stub the steps that touch the filesystem
        m.setattr(build, "_validate_paths", lambda: 0)
        m.setattr(build, "_set_up_venv", lambda: 0)
        m.setattr(build, "make_app", lambda: calls.append("make") or p)
        m.setattr(build, "_clean", lambda: calls.append("clean") or 0)
        m.setattr(
            build, "_move_app", lambda package: calls.append("move") or 0
        )
        # Accept the build confirmation with a lowercase answer
        m.setattr("builtins.input", lambda _: "y")
        assert build.run() == 0
    # Packaging must run after the confirmation is accepted
    assert calls == ["make", "clean", "move"]


@mark.order(4)
@mark.parametrize("level", ("DEBUG", "INFO"))
def test_build_run_prompts_at_debug_and_info(
    build: Build,
    monkeypatch: MonkeyPatch,
    level: str
) -> None:
    """
    Checks that `run` asks for confirmation at `DEBUG` and `INFO`
    level.

    `LOG` is set to each prompting level and `NO_CONFIRM` is cleared,
    with `input` answering `n`; `run` must return `1` without starting
    packaging, so dropping `DEBUG` from the guard would fail this test.

    :param build: Instance of Build
    :type build: pydeployment.build.Build
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param level: Log level under test
    :type level: str
    """
    # A build must never start after a declined prompt
    def fail() -> str:
        # Reaching packaging means the prompt was skipped
        raise AssertionError("Build started without confirmation")
    with monkeypatch.context() as m:
        # Use the prompting log level and enable the prompt
        m.setitem(build.config.__dict__, "LOG", level)
        m.setitem(build.config.__dict__, "NO_CONFIRM", False)
        # Validate paths successfully so the prompt is reached
        m.setattr(build, "_validate_paths", lambda: 0)
        # Answer the prompt with `n`
        m.setattr("builtins.input", lambda _: "n")
        # Guard against building anyway
        m.setattr(build, "make_app", fail)
        assert build.run() == 1
