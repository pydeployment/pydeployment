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
    Fixture to change the current working directory to the test
    directory

    :param tmp_path: Temporary path
    :type tmp_path: pathlib.PosixPath
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    if exists(".env"):
        environ["ENV_FILE"] = abspath(".env")
    monkeypatch.chdir(tmp_path)


@fixture
def redact_cmd() -> Callable[[list], list[str]]:
    """
    Fixture for the redact command function

    :return: Redact command function
    :rtype: Callable[[list], list[str]]
    """
    return redact_command


@fixture
def run_cmd() -> Callable[[list], Iterator[str]]:
    """
    Fixture for the run command function

    :return: Run command function
    :rtype: Callable[[list], Iterator[str]]
    """
    return run_command


@fixture
def arg_parser() -> ArgParser:
    """
    Fixture for an instance of the ArgParser class

    :return: Instance of ArgParser with all possible options
    :rtype: pydeployment.arg_parser.ArgParser
    """
    parser = ArgParser()
    return parser


@fixture
def logger() -> Logger:
    """
    Fixture for the build logger

    :return: Build logger
    :rtype: logging.Logger
    """
    return logger_


@fixture
def tmp_file(tmp_path: PosixPath) -> TmpFile:
    """
    Fixture for a function to create a temporary directory and file

    :param tmp_path: Temporary path
    :type tmp_path: pathlib.PosixPath
    :return: Temporary file function
    :rtype: TmpFile
    """
    return TmpFile(tmp_path)


@fixture
def build_config() -> BuildConfig:
    """
    Fixture for an instance of the BuildConfig class

    :return: Instance of BuildConfig for the system OS
    :rtype: pydeployment.build_config.BuildConfig
    """
    return BuildConfig(system())


@fixture
def config(
        build_config: BuildConfig,
        tmp_file: TmpFile
    ) -> Namespace | int:
    """
    Fixture for a test build configuration

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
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
    cfg = build_config.get_config(skip_validation=True)
    for attr, val in vals:
        setattr(cfg, attr, val)
    return cfg


@fixture
def py() -> str:
    """
    Fixture for the string representation of the path to the python
    executable within a virtual environment

    :return: Relative path to python executable
    :rtype: str
    """
    return PYEXE


@fixture
def build(config: Namespace) -> Build:
    """
    Fixture for an instance of the Build class

    :param config: Test configuration
    :type config: argparse.Namespace
    :return: Instance of Build
    :rtype: pydeployment.build.Build
    """
    return Build(config)


@fixture
def build_linux(config: Namespace) -> BuildLinux:
    """
    Fixture for an instance of the BuildLinux class

    :param config: Test configuration
    :type config: argparse.Namespace
    :return: Instance of BuildLinux
    :rtype: pydeployment.build.BuildLinux
    """
    return BuildLinux(config)


@fixture
def build_macos(config: Namespace) -> BuildMacos:
    """
    Fixture for an instance of the BuildMacos class

    :param config: Test configuration
    :type config: argparse.Namespace
    :return: Instance of BuildMacos
    :rtype: pydeployment.build.BuildMacos
    """
    return BuildMacos(config)


@fixture
def build_windows(config: Namespace) -> BuildWindows:
    """
    Fixture for an instance of the BuildWindows class

    :param config: Test configuration
    :type config: argparse.Namespace
    :return: Instance of BuildWindows
    :rtype: pydeployment.build.BuildWindows
    """
    return BuildWindows(config)


@fixture
def mock_build_config() -> type[BuildConfig]:
    """
    Fixture for the BuildConfig class to be used for mocking the
    `get_config` method

    :return: BuildConfig class
    :rtype: pydeployment.build_config.BuildConfig
    """
    return BuildConfig


@fixture
def main() -> Callable[[], int]:
    """
    Fixture for the main function

    :return: Main function
    :rtype: Callable[[], int]
    """
    return main_
