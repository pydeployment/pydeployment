from argparse import Namespace
from os import environ

from pytest import mark
from _pytest.logging import LogCaptureFixture
from _pytest.monkeypatch import MonkeyPatch

from pydeployment.build_config import BuildConfig

from . import TmpFile


@mark.order(3)
def test_build_config(build_config: BuildConfig) -> None:
    """
    Checks that the constructor records the host operating system.

    `build_config.system` must be one of the systems PyDeployment
    supports.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    """
    assert build_config.system in ("Linux", "Darwin", "Windows")


@mark.order(3)
@mark.parametrize(
    "key,dict_,result",
    (
        ("key", {"key": True}, True),
        ("key", {"key": None}, False),
        ("key", {}, False),
        ("key", {"key": ""}, False),
        ("key", {"key": []}, False)
    )
)
def test_build_config_is_set(
    key: str,
    dict_: dict[str, str | list[str]],
    result: bool
) -> None:
    """
    Checks `is_set` for present, empty and missing keys.

    It must return `True` only when the key exists in the dictionary
    with a truthy value, and `False` for a `None` value or a key that
    is not present.

    :param key: Key
    :type key: str
    :param dict_: Dictionary
    :type dict_: dict[str, str | list[str]]
    :param result: Expected result
    :type result: bool
    """
    assert BuildConfig._is_set(key, dict_) is result


@mark.order(3)
def test_build_config_get_config_from_env(
    build_config: BuildConfig,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch,
    caplog: LogCaptureFixture
) -> None:
    """
    Checks that `_get_config_from_env` reads the environment file.

    With `ENV_FILE` unset the result must be an empty dictionary. When
    `ENV_FILE` points at a temporary environment file the values in
    that file must be returned. A missing file must again yield an
    empty dictionary and must not log a `PYI_ARGS` warning.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param caplog: Log capture fixture
    :type caplog: _pytest.logging.LogCaptureFixture
    """
    # Write an environment file into a temporary directory
    d, _ = tmp_file(dir_="env", path=".env")
    env_file = f"{d}/.env"
    with open(env_file, "w", encoding="utf-8") as f:
        f.write("FILENAME=envname\n")
    with monkeypatch.context() as m:
        # No ENV_FILE means an empty configuration
        m.delenv("ENV_FILE", raising=False)
        assert build_config._get_config_from_env() == {}
        # Point the loader at the temporary environment file
        m.setenv("ENV_FILE", env_file)
        config = build_config._get_config_from_env()
        # The value from the file must be loaded
        assert config["FILENAME"] == "envname"
        # A missing environment file must yield an empty configuration
        m.setenv("ENV_FILE", f"{d}/missing.env")
        assert build_config._get_config_from_env() == {}
        # A file without `PYI_ARGS` must not log the `PYI_ARGS` warning
        assert not any(
            "PYI_ARGS" in record.getMessage() for record in caplog.records
        )


@mark.order(3)
def test_build_config_get_config_from_env_default_path(
    build_config: BuildConfig,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_get_config_from_env` falls back to `.env` in the
    current directory when `ENV_FILE` is unset.

    A `.env` file is written to the working directory and `ENV_FILE` is
    removed from the environment; the loader must read the values from
    that default file.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Write the default `.env` file in the test working directory
    with open(".env", "w", encoding="utf-8") as f:
        f.write("FILENAME=defaultname\n")
    with monkeypatch.context() as m:
        # No ENV_FILE means the default `.env` path is used
        m.delenv("ENV_FILE", raising=False)
        config = build_config._get_config_from_env()
    # The value from the default file must be loaded
    assert config["FILENAME"] == "defaultname"


@mark.order(3)
def test_build_config_implicit_env_drops_unsafe_keys(
    build_config: BuildConfig,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch,
    caplog: LogCaptureFixture
) -> None:
    """
    Checks that `_get_config_from_env` drops executable paths from an
    implicit `.env`.

    When `ENV_FILE` is unset, the `.env` in the working directory is
    not trusted to point at arbitrary binaries or to name the build
    target. So `VENV`, `TARGET`, and keys whose platform-stripped name
    is one of the unsafe keys (`Exec`, `TryExec`, `APPIMAGETOOL`,
    `MAKENSIS`) must be removed, while unrelated values must be kept.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param caplog: Log capture fixture
    :type caplog: _pytest.logging.LogCaptureFixture
    """
    # Write an implicit `.env` containing unsafe and safe keys
    d = tmp_file(dir_="env")[0]
    with open(f"{d}/.env", "w", encoding="utf-8") as f:
        f.write(
            "FILENAME=envname\n"
            "VENV=evil-venv\n"
            "LINUX_MAKENSIS=evil-makensis\n"
            "Exec=evil-exec\n"
            "TryExec=evil-try\n"
            "TARGET=evil.spec\n"
            "LINUX_NAME=App\n"
        )
    with monkeypatch.context() as m:
        # Use the implicit `.env` in a temporary working directory
        m.delenv("ENV_FILE", raising=False)
        m.chdir(d)
        config = build_config._get_config_from_env()
    # Unsafe executable paths must be dropped; `TARGET` belongs here
    # because a `.spec` target is executed by PyInstaller as Python
    for key in ("VENV", "LINUX_MAKENSIS", "Exec", "TryExec", "TARGET"):
        assert key not in config
    # Each dropped key must be announced, naming the implicit file
    for key in ("VENV", "LINUX_MAKENSIS", "Exec", "TryExec", "TARGET"):
        assert any(
            key in record.getMessage() and ".env" in record.getMessage()
            for record in caplog.records
            if record.levelname == "WARNING"
        ), f"no warning logged for dropped key {key}"
    # Safe values must be preserved
    assert config["FILENAME"] == "envname"
    assert config["LINUX_NAME"] == "App"


@mark.order(3)
def test_build_config_get_config_cli_overrides_env(
    build_config: BuildConfig,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that a non-empty command line value overrides the env file.

    The environment file supplies `FILENAME=envname` while the command
    line supplies `--filename name`; the command line value must win.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    with monkeypatch.context() as m:
        # Supply a filename only through the environment file
        m.setattr(
            build_config,
            "_get_config_from_env",
            lambda: {"FILENAME": "envname"}
        )
        # Set the same option to a non-empty value on the command line
        m.setattr(
            "pydeployment.build_config.argv",
            ["pydeploy", "--filename", "name", "tmp.py"]
        )
        config = build_config.get_config(skip_validation=True)
    assert isinstance(config, Namespace)
    # A non-empty command line value must override the environment
    assert config.FILENAME == "name"


@mark.order(3)
def test_build_config_get_config_from_argv(
    build_config: BuildConfig,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_get_config_from_argv` parses the supplied command
    line.

    The process arguments are replaced with a fixed command line
    carrying a target and a filename, and the returned dictionary
    must contain that filename, the default `LOG` level of `INFO`,
    and an empty `PYI_ARGS` list.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    with monkeypatch.context() as m:
        # Pin the command line so the test does not depend on how
        # pytest itself was invoked
        m.setattr(
            "pydeployment.build_config.argv",
            ["pydeploy", "--filename", "name", "tmp.py"]
        )
        config = build_config._get_config_from_argv()
        # The command line option must be parsed
        assert config["FILENAME"] == "name"
        # The target must be parsed
        assert config["TARGET"] == ["tmp.py"]
        # The default log level must be applied
        assert config["LOG"] == "INFO"
        # No arguments after `--` means an empty PyInstaller argument list
        assert config["PYI_ARGS"] == []


@mark.order(3)
def test_build_config_get_config_from_argv_pyi_args(
    build_config: BuildConfig,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that arguments after `--` are collected into `PYI_ARGS`.

    Command line options before the separator must still be parsed as
    PyDeployment options, while everything after it must be passed
    through verbatim as PyInstaller arguments.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    with monkeypatch.context() as m:
        # Supply normal options followed by a PyInstaller separator
        m.setattr(
            "pydeployment.build_config.argv",
            [
                "pydeploy", "--filename", "name", "tmp.py",
                "--", "--onefile", "--windowed"
            ]
        )
        config = build_config._get_config_from_argv()
    # Options before `--` are parsed normally
    assert config["FILENAME"] == "name"
    assert config["TARGET"] == ["tmp.py"]
    # Options after `--` are preserved for PyInstaller
    assert config["PYI_ARGS"] == ["--onefile", "--windowed"]


@mark.order(3)
@mark.parametrize(
    "target,exists_,code",
    (
        ("tmp.py", True, 0),
        ("tmp.py", False, 1),
        (None, False, 1)
    )
)
def test_build_config_validate_target(
    build_config: BuildConfig,
    tmp_file: TmpFile,
    target: str | None,
    exists_: bool,
    code: int
) -> None:
    """
    Checks that `_validate_target` detects missing targets.

    It must return `0` when `TARGET` points to an existing temporary
    file, and `1` when the target file does not exist or no target is
    configured.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param target: Target filename, or `None` for no target
    :type target: str | None
    :param exists_: Whether the target file is created on disk
    :type exists_: bool
    :param code: Return code
    :type code: int
    """
    if target and exists_:
        _, p = tmp_file(path=target)
        config = {"TARGET": [p]}
    elif target:
        d = tmp_file(dir_="missing")[0]
        config = {"TARGET": [f"{d}/{target}"]}
    else:
        config = {}
    assert build_config._validate_target(config) == code


@mark.order(3)
def test_build_config_validate_target_multiple_targets(
    build_config: BuildConfig,
    tmp_file: TmpFile
) -> None:
    """
    Checks that `_validate_target` inspects every target in the list.

    A list whose second entry points to a missing file must fail with
    `1`, while a list in which every target exists must return `0`.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    # One valid target followed by a missing one
    _, p = tmp_file(path="app.py")
    d = tmp_file(dir_="missing")[0]
    config = {"TARGET": [p, f"{d}/missing.py"]}
    assert build_config._validate_target(config) == 1
    # Two existing targets must pass validation
    _, q = tmp_file(dir_="other", path="other.py")
    assert build_config._validate_target({"TARGET": [p, q]}) == 0


@mark.order(3)
def test_build_config_validate_target_rejects_directory(
    build_config: BuildConfig,
    tmp_file: TmpFile
) -> None:
    """
    Checks that `_validate_target` rejects a directory target.

    `exists` is true for a directory, but PyInstaller needs a script or
    spec file, so a `TARGET` pointing at a directory must fail with
    `1` instead of passing validation. A regular file target in the
    same test must still return `0`.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    # A directory exists on disk but is not a file PyInstaller can run
    d = tmp_file(dir_="pkg")[0]
    assert build_config._validate_target({"TARGET": [d]}) == 1
    # A regular file target must still pass validation
    _, p = tmp_file(dir_="files", path="app.py")
    assert build_config._validate_target({"TARGET": [p]}) == 0


@mark.order(3)
@mark.parametrize(
    "target,pyi_args,output",
    (
            (["a", "b", "c"], [], ("a", ["b", "c"])),
            (["a"], [], ("a", [])),
            (["a", "b"], ["--onefile"], ("a", ["b", "--onefile"]))
    )
)
def test_build_config_handle_target(
    target: list[str],
    pyi_args: list[str],
    output: tuple[str, list[str]]
) -> None:
    """
    Checks that `_handle_target` splits the target from the PyInstaller
    arguments.

    `TARGET` must be reduced to its first element and the remaining
    elements must be prepended in front of any `PYI_ARGS` that were
    already supplied, both for a single target and for several targets.

    :param target: List of targets
    :type target: list[str]
    :param pyi_args: Existing PyInstaller arguments
    :type pyi_args: list[str]
    :param output: Expected output
    :type output: tuple[str, list[str]]
    """
    input_cfg = {"TARGET": target, "PYI_ARGS": pyi_args}
    output_cfg = {"TARGET": output[0], "PYI_ARGS": output[1]}
    assert BuildConfig._handle_target(input_cfg) == 0
    assert input_cfg == output_cfg


@mark.order(3)
@mark.parametrize(
    "target,mode",
    (
        ("test.spec", "SPEC"),
        ("test.py", "PY")
    )
)
def test_build_config_handle_defaults(target: str, mode: str) -> None:
    """
    Checks that `_handle_defaults` derives values from the target name.

    `MODE` must become `SPEC` for a `.spec` target and `PY` for a `.py`
    target. `FILENAME`, `ID`, and `OUTDIR` must be filled in from the
    target, `APPNAME` must fall back to the filename, and `PUBLISHER`
    must fall back to `AUTHOR`.

    :param target: Target filename
    :type target: str
    :param mode: Build mode
    :type mode: str
    """
    input_ = {"TARGET": target, "AUTHOR": target}
    output = {
        **input_, "MODE": mode, "FILENAME": "test", "ID": "id.not.found.test",
        "OUTDIR": "dist", "APPNAME": "test", "PUBLISHER": target
    }
    assert BuildConfig._handle_defaults(input_) == 0
    assert input_ == output


@mark.order(3)
def test_build_config_handle_defaults_preserves_values() -> None:
    """
    Checks that `_handle_defaults` keeps explicit configuration values.

    When `FILENAME`, `ID`, `OUTDIR`, `APPNAME` and `PUBLISHER` are
    already set, `_handle_defaults` must not overwrite them with the
    target-derived defaults.
    """
    input_ = {
        "TARGET": "app.py",
        "FILENAME": "custom",
        "ID": "com.example.custom",
        "OUTDIR": "out",
        "APPNAME": "Custom App",
        "PUBLISHER": "Custom Publisher",
        "AUTHOR": "Author"
    }
    output = {
        **input_,
        "MODE": "PY"
    }
    assert BuildConfig._handle_defaults(input_) == 0
    assert input_ == output


@mark.order(3)
@mark.parametrize(
    "attr,val,syst",
    (
        ("LOG", "INFO", None),
        ("NO_CONFIRM", False, None),
        ("NO_CLEAN", False, None),
        ("ARCHIVE", False, None),
        ("FILENAME", "tmp", None),
        ("APPNAME", "tmp", None),
        ("ID", "id.not.found.tmp", None),
        ("VERSION", None, None),
        ("AUTHOR", None, None),
        ("PUBLISHER", None, None),
        ("DESCRIPTION", None, None),
        ("PYI_VERSION", None, None),
        ("ICON", None, None),
        ("LICENSE", None, None),
        ("OUTDIR", "dist", None),
        ("REQUIREMENTS", None, None),
        ("VENV", None, None),
        ("APPDATA", None, "Linux"),
        ("APPIMAGETOOL", None, "Linux"),
        ("RUNTIME_FILE", None, "Linux"),
        ("ENTI", None, "Darwin"),
        ("CERT", None, "Darwin"),
        ("KEYC", None, "Darwin"),
        ("APID", None, "Darwin"),
        ("TMID", None, "Darwin"),
        ("PASS", None, "Darwin"),
        ("NSIS", None, "Windows"),
        ("MAKENSIS", None, "Windows"),
        ("PYI_ARGS", [], None),
        ("MODE", "PY", None)
    )
)
def test_build_config_get_config(
    build_config: BuildConfig,
    monkeypatch: MonkeyPatch,
    attr: str,
    val: str | bool | list,
    syst: str | None
) -> None:
    """
    Checks that `get_config` returns the expected value for each
    configuration attribute.

    For every option, including the platform-specific ones, the
    returned namespace must give `attr` the expected default or
    configured value for the given system, with the environment file
    and command line neutralized through `monkeypatch`.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param attr: Attribute
    :type attr: str
    :param val: Attribute value
    :type val: str | bool | list
    :param syst: System OS
    :type syst: str | None
    """
    with monkeypatch.context() as m:
        m.delitem(environ, "ENV_FILE", raising=False)
        # Neutralize pydeployment.build_config.argv
        m.setattr("pydeployment.build_config.argv", ["pydeploy", "tmp.py"])
        ns = build_config.get_config(skip_validation=True)
        if not syst or build_config.system == syst:
            assert getattr(ns, attr) == val


@mark.order(3)
def test_build_config_cli_precedence_over_env(
    build_config: BuildConfig,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that command-line values override environment-file values.

    The environment file supplies `FILENAME` and `VERSION`; the command
    line supplies only `FILENAME`. The command-line value must win while
    the environment-only `VERSION` must be preserved.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    with monkeypatch.context() as m:
        # Provide an environment configuration containing two values
        m.setattr(
            build_config,
            "_get_config_from_env",
            lambda: {"FILENAME": "envname", "VERSION": "1.0"}
        )
        # Provide a command-line value for only one of them
        m.setattr(
            "pydeployment.build_config.argv",
            ["pydeploy", "--filename", "cliname", "tmp.py"]
        )
        config = build_config.get_config(skip_validation=True)
    assert isinstance(config, Namespace)
    # The command-line value wins
    assert config.FILENAME == "cliname"
    # The environment-only value survives
    assert config.VERSION == "1.0"


@mark.order(3)
def test_build_config_empty_cli_value_keeps_env(
    build_config: BuildConfig,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that an unset command-line option does not erase an
    environment-file value.

    The environment file sets `FILENAME`; the command line omits it.
    `get_config` must retain the environment value rather than
    replacing it with an empty value.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    with monkeypatch.context() as m:
        # Supply a filename only through the environment file
        m.setattr(
            build_config,
            "_get_config_from_env",
            lambda: {"FILENAME": "envname"}
        )
        # The command line does not set `--filename`
        m.setattr(
            "pydeployment.build_config.argv",
            ["pydeploy", "tmp.py"]
        )
        config = build_config.get_config(skip_validation=True)
    assert isinstance(config, Namespace)
    # The environment value must survive
    assert config.FILENAME == "envname"


@mark.order(3)
def test_build_config_get_config_invalid_target(
    build_config: BuildConfig,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `get_config` returns a validation error code.

    When the target does not exist and validation is not skipped,
    `get_config` must return the non-zero code from
    `_validate_target` instead of a namespace.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    with monkeypatch.context() as m:
        # Ensure no repository `.env` supplies a valid target
        m.delitem(environ, "ENV_FILE", raising=False)
        # Point the parser at a file that does not exist
        m.setattr(
            "pydeployment.build_config.argv",
            ["pydeploy", "does-not-exist.py"]
        )
        result = build_config.get_config()
    assert result == 1


@mark.order(3)
def test_build_config_get_config_empty_target(
    build_config: BuildConfig,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `get_config` fails when no target is supplied.

    With an empty environment file and a command line that omits the
    positional target, `_handle_target` must report failure and
    `get_config` must return `1` instead of building a namespace.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    with monkeypatch.context() as m:
        # Ensure the environment file supplies no target
        m.setattr(
            build_config,
            "_get_config_from_env",
            lambda: {}
        )
        # Command line supplies no positional target
        m.setattr("pydeployment.build_config.argv", ["pydeploy"])
        result = build_config.get_config(skip_validation=True)
    assert result == 1


@mark.order(3)
def test_build_config_get_config_from_env_target(
    build_config: BuildConfig,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch,
    caplog: LogCaptureFixture
) -> None:
    """
    Checks that an environment-file target is coerced to a list and
    that `PYI_ARGS` is removed.

    A temporary `.env` file sets `TARGET` to a single string and
    `PYI_ARGS` to a string. `_get_config_from_env` must return the
    target as a one-element list and must not expose `PYI_ARGS`.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param caplog: Log capture fixture
    :type caplog: _pytest.logging.LogCaptureFixture
    """
    # Create a temporary directory and write a `.env` file inside it
    d = tmp_file(dir_="env")[0]
    env_file = f"{d}/.env"
    with open(env_file, "w", encoding="utf-8") as f:
        f.write("TARGET=app.py\nPYI_ARGS=--onefile\n")
    with monkeypatch.context() as m:
        # Point the loader at the temporary environment file
        m.setenv("ENV_FILE", env_file)
        config = build_config._get_config_from_env()
    # A string target must be wrapped in a list
    assert config["TARGET"] == ["app.py"]
    # `PYI_ARGS` is not supported in the environment file
    assert "PYI_ARGS" not in config
    # The dropped `PYI_ARGS` must be announced exactly once
    pyi_warnings = [
        record.getMessage() for record in caplog.records
        if record.levelname == "WARNING" and "PYI_ARGS" in record.getMessage()
    ]
    assert len(pyi_warnings) == 1
    assert env_file in pyi_warnings[0]


@mark.order(3)
def test_build_config_env_target_through_get_config(
    build_config: BuildConfig,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that an environment-file target survives `get_config`.

    With `TARGET=app.py` in the env file and no positional target on
    the command line, the empty argparse `TARGET` list must not erase
    the env value, and the defaults must be derived from `app.py`.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    d = tmp_file(dir_="env")[0]
    env_file = f"{d}/.env"
    with open(env_file, "w", encoding="utf-8") as f:
        f.write("TARGET=app.py\n")
    with monkeypatch.context() as m:
        # Load the target from the env file only
        m.setenv("ENV_FILE", env_file)
        # The command line supplies no positional target
        m.setattr("pydeployment.build_config.argv", ["pydeploy"])
        config = build_config.get_config(skip_validation=True)
    assert isinstance(config, Namespace)
    # The env target must be collapsed to a single string and used
    assert config.TARGET == "app.py"
    assert config.MODE == "PY"
    assert config.FILENAME == "app"


@mark.order(3)
def test_build_config_implicit_env_target_refused(
    build_config: BuildConfig,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that an implicit `.env` cannot supply the build target.

    With `ENV_FILE` unset, a `.env` in the working directory that sets
    `TARGET` to a spec file must have that key dropped, so `get_config`
    reports a missing target through `_handle_target` rather than
    executing the file. Validation is skipped so the failure comes from
    the dropped target and not from the absent file on disk; setting
    `ENV_FILE` explicitly must still allow the same value, as
    `test_build_config_env_target_through_get_config` covers.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # An implicit `.env` naming a spec target and no command-line
    # target
    d = tmp_file(dir_="env")[0]
    with open(f"{d}/.env", "w", encoding="utf-8") as f:
        f.write("TARGET=evil.spec\n")
    with monkeypatch.context() as m:
        # Load from the working directory with no ENV_FILE and no argv
        m.delenv("ENV_FILE", raising=False)
        m.setattr("pydeployment.build_config.argv", ["pydeploy"])
        m.chdir(d)
        result = build_config.get_config(skip_validation=True)
    # The target must have been dropped, leaving nothing to build
    assert result == 1


@mark.order(3)
@mark.parametrize(
    "raw,expected",
    (
        ("true", True),
        ("yes", True),
        ("1", True),
        ("false", False),
        ("no", False),
        ("0", False),
        ("False", False),
        (" TRUE ", True)
    )
)
def test_build_config_env_booleans_coerced(
    build_config: BuildConfig,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch,
    raw: str,
    expected: bool
) -> None:
    """
    Checks that boolean flags read from an environment file become
    real booleans.

    `dotenv_values` returns every value as a string, so an explicit
    `ENV_FILE` setting `NO_CONFIRM=false` must not leave the truthy
    string `"false"` in the configuration. Each of `NO_CONFIRM`,
    `NO_CLEAN`, and `ARCHIVE` is set to the same raw string, and every
    value must be coerced to the expected boolean, with surrounding
    whitespace and casing tolerated.

    :param build_config: Instance of BuildConfig
    :type build_config: pydeployment.build_config.BuildConfig
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param raw: Raw string written to the environment file
    :type raw: str
    :param expected: Boolean the raw string must coerce to
    :type expected: bool
    """
    # Write all three boolean flags with the same raw value
    d, _ = tmp_file(dir_="env", path=".env")
    env_file = f"{d}/.env"
    with open(env_file, "w", encoding="utf-8") as f:
        f.write(f"NO_CONFIRM={raw}\nNO_CLEAN={raw}\nARCHIVE={raw}\n")
    with monkeypatch.context() as m:
        # Point the loader at the explicit environment file
        m.setenv("ENV_FILE", env_file)
        config = build_config._get_config_from_env()
    # Every flag must hold the coerced boolean, not the raw string
    assert config["NO_CONFIRM"] is expected
    assert config["NO_CLEAN"] is expected
    assert config["ARCHIVE"] is expected


@mark.order(3)
def test_build_config_env_boolean_warns(
    build_config: BuildConfig,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch,
    caplog: LogCaptureFixture
) -> None:
    """
    Checks that an unrecognized boolean value is warned about.

    An explicit `ENV_FILE` sets `NO_CONFIRM` to a string that matches
    none of the recognized spellings. The value must coerce to
    `False`, because an unknown word must never act as an affirmative
    answer to a prompt guarding destructive steps. A warning naming
    the key and the raw value must also be logged. This lets the
    developer learn why the flag behaved unexpectedly.

    :param build_config: Instance of BuildConfig
    :type build_config: pydeployment.build_config.BuildConfig
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param caplog: Log capture fixture
    :type caplog: _pytest.logging.LogCaptureFixture
    """
    # Write a value no recognized spelling matches
    d, _ = tmp_file(dir_="env", path=".env")
    env_file = f"{d}/.env"
    with open(env_file, "w", encoding="utf-8") as f:
        f.write("NO_CONFIRM=maybe\n")
    with monkeypatch.context() as m:
        # Point the loader at the explicit environment file
        m.setenv("ENV_FILE", env_file)
        with caplog.at_level("WARNING", logger="PyDeployment"):
            config = build_config._get_config_from_env()
    # An unknown word counts as a decline and must be reported
    assert config["NO_CONFIRM"] is False
    assert any(
        record.levelname == "WARNING" and
        "Unrecognized boolean for NO_CONFIRM" in record.getMessage() and
        "maybe" in record.getMessage()
        for record in caplog.records
    )


@mark.order(3)
def test_build_config_env_boolean_without_value(
    build_config: BuildConfig,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch,
    caplog: LogCaptureFixture
) -> None:
    """
    Checks that a boolean key with no value is left untouched.

    `dotenv_values` returns `None` for a key written without `=` or a
    value, so the boolean coercion must skip it instead of treating it
    as a string. The key must keep its `None` value and no
    "Unrecognized boolean" warning may be logged, since there is no
    raw value to report.

    :param build_config: Instance of BuildConfig
    :type build_config: pydeployment.build_config.BuildConfig
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param caplog: Log capture fixture
    :type caplog: _pytest.logging.LogCaptureFixture
    """
    # Write a boolean flag with no value and one real string value
    d, _ = tmp_file(dir_="env", path=".env")
    env_file = f"{d}/.env"
    with open(env_file, "w", encoding="utf-8") as f:
        f.write("NO_CONFIRM\nNO_CLEAN=true\n")
    with monkeypatch.context() as m:
        # Point the loader at the explicit environment file
        m.setenv("ENV_FILE", env_file)
        with caplog.at_level("WARNING", logger="PyDeployment"):
            config = build_config._get_config_from_env()
    # A valueless key must stay `None` rather than become a boolean
    assert config["NO_CONFIRM"] is None
    # The following string value must still be coerced
    assert config["NO_CLEAN"] is True
    # No boolean warning may mention the valueless key
    assert not any(
        "NO_CONFIRM" in record.getMessage() for record in caplog.records
    )
