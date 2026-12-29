from argparse import Namespace
from collections.abc import Callable, Iterator
from logging import Logger
from os import environ
from os.path import abspath, exists
from platform import system

from pytest import fixture
from _pytest.monkeypatch import MonkeyPatch

from pydeployment import PYEXE, redact_command, run_command
from pydeployment.arg_parser import ArgParser
from pydeployment.build import Build
from pydeployment.build_config import BuildConfig
from pydeployment.build_linux import BuildLinux
from pydeployment.build_macos import BuildMacos
from pydeployment.build_windows import BuildWindows
from pydeployment.logger import logger as logger_
from pydeployment.__main__ import main as main_

from . import *


@fixture(autouse=True)
def change_test_dir(tmp_path: PosixPath, monkeypatch: MonkeyPatch) -> None:
    """
    Autouse fixture that isolates every test.

    When a `.env` file exists in the repository, `ENV_FILE` is set to
    its absolute path so the env-file code still finds it, and the
    working directory is then changed to the test's `tmp_path`. This
    keeps `build` and `dist` directories and generated files local to
    each test.

    :param tmp_path: Temporary path
    :type tmp_path: pathlib.PosixPath
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    if exists(".env"):
        monkeypatch.setenv("ENV_FILE", abspath(".env"))
    else:
        monkeypatch.delenv("ENV_FILE", raising=False)
    monkeypatch.chdir(tmp_path)


@fixture
def redact_cmd() -> Callable[[list], list[str]]:
    """
    Provides the `redact_command` helper.

    Used by tests that check how command lines containing sensitive
    flags are masked.

    :return: Redact command function
    :rtype: Callable[[list], list[str]]
    """
    return redact_command


@fixture
def run_cmd() -> Callable[[list], Iterator[str]]:
    """
    Provides the module-level `run_command` helper.

    Used by tests that check command execution and output streaming.

    :return: Run command function
    :rtype: Callable[[list], Iterator[str]]
    """
    return run_command


@fixture
def arg_parser() -> ArgParser:
    """
    Provides an `ArgParser` with the arguments for every platform.

    The parser is created with `system=None`, so the Linux, macOS and
    Windows option groups are all registered and one parametrized test
    can cover every flag.

    :return: Instance of ArgParser with all possible options
    :rtype: pydeployment.arg_parser.ArgParser
    """
    parser = ArgParser()
    return parser


@fixture
def logger() -> Logger:
    """
    Provides the shared PyDeployment logger instance.

    Used by the logger test to assert the logger's name, handler,
    formatter and effective level.

    :return: Build logger
    :rtype: logging.Logger
    """
    return logger_


@fixture
def tmp_file(tmp_path: PosixPath) -> TmpFile:
    """
    Wraps the test's `tmp_path` in a `TmpFile` helper.

    Each test gets a callable that creates a fresh temporary directory
    and, optionally, a Python file inside it.

    :param tmp_path: Temporary path
    :type tmp_path: pathlib.PosixPath
    :return: Temporary file function
    :rtype: TmpFile
    """
    return TmpFile(tmp_path)


@fixture
def build_config() -> BuildConfig:
    """
    Provides a `BuildConfig` created for the operating system the tests
    run on.

    This makes the platform-specific option parsing behave the same way
    it does in real use.

    :return: Instance of BuildConfig for the system OS
    :rtype: pydeployment.build_config.BuildConfig
    """
    return BuildConfig(system())


@fixture
def config(
        build_config: BuildConfig,
        tmp_file: TmpFile,
        monkeypatch: MonkeyPatch
    ) -> Namespace | int:
    """
    Builds a configuration namespace for a throwaway project.

    A temporary directory containing `app.py` is created, the
    configuration is loaded with validation skipped, and the attributes
    the build classes read (`LOG`, `NO_CONFIRM`, `FILENAME`, `APPNAME`,
    `ID`, `OUTDIR` and `TARGET`) are then overridden with deterministic
    test values.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :return: Test configuration
    :rtype: argparse.Namespace | int
    """
    d, p = tmp_file(dir_="app", path="app.py")
    vals = (
        ("LOG", "INFO"),
        ("NO_CONFIRM", True),
        ("FILENAME", "tmp"),
        ("APPNAME", "tmp"),
        ("ID", "id.not.found.tmp"),
        ("OUTDIR", d),
        ("TARGET", p)
    )
    with monkeypatch.context() as m:
        # Neutralize pydeployment.build_config.argv
        m.setattr("pydeployment.build_config.argv", ["pydeploy", "tmp.py"])
        cfg = build_config.get_config(skip_validation=True)
    for attr, val in vals:
        setattr(cfg, attr, val)
    return cfg


@fixture
def py() -> str:
    """
    Provides `PYEXE`, the interpreter path relative to a virtual
    environment root.

    Tests that create an environment use it to locate the interpreter
    without hard-coding `bin/python` or `Scripts/python.exe`.

    :return: Relative path to python executable
    :rtype: str
    """
    return PYEXE


@fixture
def build(config: Namespace) -> Build:
    """
    Provides a `Build` instance constructed from the test
    configuration.

    Gives access to the shared build helpers without involving platform
    packaging.

    :param config: Test configuration
    :type config: argparse.Namespace
    :return: Instance of Build
    :rtype: pydeployment.build.Build
    """
    return Build(config)


@fixture
def build_linux(config: Namespace) -> BuildLinux:
    """
    Provides a `BuildLinux` instance constructed from the test
    configuration.

    The bundled Linux defaults (icon, appimagetool and runtime) are
    filled in during construction.

    :param config: Test configuration
    :type config: argparse.Namespace
    :return: Instance of BuildLinux
    :rtype: pydeployment.build.BuildLinux
    """
    return BuildLinux(config)


@fixture
def build_macos(config: Namespace) -> BuildMacos:
    """
    Provides a `BuildMacos` instance constructed from the test
    configuration.

    The bundled icon and entitlements defaults are applied during
    construction.

    :param config: Test configuration
    :type config: argparse.Namespace
    :return: Instance of BuildMacos
    :rtype: pydeployment.build.BuildMacos
    """
    return BuildMacos(config)


@fixture
def build_windows(config: Namespace) -> BuildWindows:
    """
    Provides a `BuildWindows` instance constructed from the test
    configuration.

    The bundled icon, NSIS template and `makensis` defaults are applied
    during construction.

    :param config: Test configuration
    :type config: argparse.Namespace
    :return: Instance of BuildWindows
    :rtype: pydeployment.build.BuildWindows
    """
    return BuildWindows(config)


@fixture
def mock_build_config() -> type[BuildConfig]:
    """
    Provides the `BuildConfig` class itself rather than an instance.

    Tests use it to monkeypatch `get_config` so a fixed configuration
    can be fed to the code under test.

    :return: BuildConfig class
    :rtype: pydeployment.build_config.BuildConfig
    """
    return BuildConfig


@fixture
def main() -> Callable[[], int]:
    """
    Provides the `main` entry point from `pydeployment.main`.

    Used by the end-to-end test, which invokes it in-process with a
    patched configuration.

    :return: Main function
    :rtype: Callable[[], int]
    """
    return main_
