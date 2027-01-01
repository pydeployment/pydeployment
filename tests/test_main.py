from argparse import Namespace
from collections.abc import Callable
from os import listdir
from os.path import exists
from subprocess import PIPE, run as sp_run
from sys import executable

from pytest import mark
from _pytest.monkeypatch import MonkeyPatch

from pydeployment.build import Build
from pydeployment.build_config import BuildConfig

from . import TmpFile


@mark.order(-1)
def test_main(
    main: Callable[[], int],
    mock_build_config: BuildConfig,
    monkeypatch: MonkeyPatch,
    config: Namespace
) -> None:
    """
    Checks that the entry point runs a platform build to completion.

    `BuildConfig.get_config` is replaced with a stub returning the test
    configuration, `CERT` is removed from that configuration so no
    signing is attempted, and `main()` must return `0`. The finished
    package must appear in `OUTDIR`, and `build` and `dist` must be
    removed afterward.

    :param main: Main function
    :type main: Callable[[], int]
    :param mock_build_config: BuildConfig class
    :type mock_build_config: pydeployment.build_config.BuildConfig
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param config: Test configuration
    :type config: argparse.Namespace
    """
    outputs_before = set(listdir(config.OUTDIR))
    with monkeypatch.context() as m:
        m.setattr(mock_build_config, "get_config", lambda _: config)
        m.delitem(config.__dict__, "CERT", raising=False)
        assert main() == 0
    # The finished package must be moved into the configured output directory
    assert set(listdir(config.OUTDIR)) != outputs_before
    # Build artifacts must be cleaned up after a successful run
    assert not exists("build")
    assert not exists("dist")


@mark.order(-1)
def test_main_invalid_config(
    main: Callable[[], int],
    mock_build_config: BuildConfig,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `main` returns configuration validation errors.

    When `get_config` returns an integer instead of a namespace,
    `main` must return that integer without constructing a build.

    :param main: Main function
    :type main: Callable[[], int]
    :param mock_build_config: BuildConfig class
    :type mock_build_config: pydeployment.build_config.BuildConfig
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    with monkeypatch.context() as m:
        # Simulate a failed validation in `BuildConfig.get_config`
        m.setattr(mock_build_config, "get_config", lambda _: 1)
        # The validation error code must be returned unchanged
        assert main() == 1


@mark.order(-1)
@mark.parametrize(
    "system,build_name",
    (
        ("Darwin", "BuildMacos"),
        ("Windows", "BuildWindows"),
        ("Linux", "BuildLinux"),
        ("SunOS", "BuildLinux")
    )
)
def test_main_dispatch(
    main: Callable[[], int],
    mock_build_config: BuildConfig,
    monkeypatch: MonkeyPatch,
    config: Namespace,
    system: str,
    build_name: str
) -> None:
    """
    Checks that `main` constructs the build class for the host system.

    `platform.system` is replaced with each supported system name and
    the matching build class is replaced with a stub whose `run`
    method returns `0`. `main` must return `0` after using that class.

    :param main: Main function
    :type main: Callable[[], int]
    :param mock_build_config: BuildConfig class
    :type mock_build_config: pydeployment.build_config.BuildConfig
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param config: Test configuration
    :type config: argparse.Namespace
    :param system: Simulated system name
    :type system: str
    :param build_name: Name of the build class to replace
    :type build_name: str
    """
    class FakeBuild:
        """
        Minimal build stub returning success.
        """
        def __init__(self, config_: Namespace) -> None:
            # Keep the configuration for symmetry with real classes
            self.config = config_
        def run(self) -> int:
            # Report a successful build
            return 0
    with monkeypatch.context() as m:
        # Simulate the host platform
        m.setattr("pydeployment.__main__.system", lambda: system)
        # Feed a fixed configuration to the entry point
        m.setattr(mock_build_config, "get_config", lambda _: config)
        # Replace the platform build class with the stub
        m.setattr(f"pydeployment.__main__.{build_name}", FakeBuild)
        assert main() == 0


@mark.order(-1)
def test_main_real_config_reaches_build(
    main: Callable[[], int],
    monkeypatch: MonkeyPatch,
    tmp_file: TmpFile
) -> None:
    """
    Checks that `main` passes a real configuration to the platform
    build.

    Unlike the other entry-point tests, `BuildConfig.get_config` is
    not stubbed: a temporary `app.py` is supplied on the command line,
    the host is simulated as Linux and `BuildLinux.run` is replaced
    with a stub recording the configuration it receives. The recorded
    namespace must be fully derived from the target and `main` must
    return the stub's code.

    :param main: Main function
    :type main: Callable[[], int]
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    # A real target the configuration validation can accept
    _, p = tmp_file(dir_="app", path="app.py")
    # Record the configuration handed to the build
    received = []
    def fake_run(self: Build) -> int:
        # Capture the configuration without building anything
        received.append(self.config)
        return 0
    with monkeypatch.context() as m:
        # No environment file may supply competing values
        m.delenv("ENV_FILE", raising=False)
        # A real command line naming an existing target
        m.setattr("pydeployment.build_config.argv", ["pydeploy", p])
        # Simulate the host platform
        m.setattr("pydeployment.__main__.system", lambda: "Linux")
        # Replace only the platform build's run step
        m.setattr(Build, "run", fake_run)
        assert main() == 0
    assert len(received) == 1
    config = received[0]
    # The defaults must have been derived from the real target
    assert config.MODE == "PY"
    assert config.FILENAME == "app"
    assert config.ID == "id.not.found.app"
    assert config.OUTDIR == "dist"
    assert config.TARGET == p
    assert config.PYI_ARGS == []


@mark.order(-1)
def test_main_run_failure_propagation(
    main: Callable[[], int],
    mock_build_config: BuildConfig,
    monkeypatch: MonkeyPatch,
    config: Namespace
) -> None:
    """
    Checks that `main` returns a build failure code unchanged.

    The host platform build class is replaced with a stub whose `run`
    method returns `2`; `main` must return `2` rather than converting it
    to a generic failure.

    :param main: Main function
    :type main: Callable[[], int]
    :param mock_build_config: BuildConfig class
    :type mock_build_config: pydeployment.build_config.BuildConfig
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param config: Test configuration
    :type config: argparse.Namespace
    """
    class FailingBuild:
        """
        Minimal build stub returning a failure code.
        """
        def __init__(self, config_: Namespace) -> None:
            # Keep the configuration for symmetry with real classes
            self.config = config_
        def run(self) -> int:
            # Report a failed build
            return 2
    with monkeypatch.context() as m:
        # Simulate the host platform
        m.setattr("pydeployment.__main__.system", lambda: "Linux")
        # Feed a fixed configuration to the entry point
        m.setattr(mock_build_config, "get_config", lambda _: config)
        # Replace the platform build class with the stub
        m.setattr("pydeployment.__main__.BuildLinux", FailingBuild)
        assert main() == 2


@mark.order(-1)
@mark.parametrize(
    "system,build_name",
    (
        ("Darwin", "BuildMacos"),
        ("Windows", "BuildWindows"),
        ("Linux", "BuildLinux")
    )
)
def test_main_propagates_build_failure(
    main: Callable[[], int],
    mock_build_config: BuildConfig,
    monkeypatch: MonkeyPatch,
    config: Namespace,
    system: str,
    build_name: str
) -> None:
    """
    Checks that `main` returns a failing build's return code.

    `BuildConfig.get_config` is replaced with a stub returning the
    test configuration and the build class for the simulated system
    is replaced with a stub whose `run` method returns `1`. `main`
    must return `1` unchanged so the failure reaches the process exit
    code behind the `pydeploy` command.

    :param main: Main function
    :type main: Callable[[], int]
    :param mock_build_config: BuildConfig class
    :type mock_build_config: pydeployment.build_config.BuildConfig
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param config: Test configuration
    :type config: argparse.Namespace
    :param system: Simulated system name
    :type system: str
    :param build_name: Name of the build class to replace
    :type build_name: str
    """
    class FailingBuild:
        """
        Minimal build stub returning a failure code.
        """
        def __init__(self, config_: Namespace) -> None:
            # Keep the configuration for symmetry with real classes
            self.config = config_
        def run(self) -> int:
            # Report a failed build
            return 1
    with monkeypatch.context() as m:
        # Feed the test configuration to the entry point
        m.setattr(mock_build_config, "get_config", lambda _: config)
        # Simulate the host system
        m.setattr("pydeployment.__main__.system", lambda: system)
        # Replace the platform build class with the stub
        m.setattr(f"pydeployment.__main__.{build_name}", FailingBuild)
        # The build's failure code must not be swallowed
        assert main() == 1


@mark.order(-1)
def test_main_module_entry_point() -> None:
    """
    Checks that the package runs as a module and exits cleanly.

    `python -m pydeployment --version` goes through the
    `if __name__ == "__main__"` guard in `pydeployment.__main__`, so the
    process must exit with code `0` and print the version banner. This is
    the only test that exercises the entry point in a separate
    interpreter; it relies on `pydeployment` being importable by the
    test interpreter, as the rest of the suite already assumes.
    """
    # Run the package as a module in a fresh interpreter
    result = sp_run(
        [executable, "-m", "pydeployment", "--version"],
        stdout=PIPE, stderr=PIPE, text=True
    )
    # The version action must exit cleanly
    assert result.returncode == 0
    # The version banner must be printed
    assert "PyDeployment" in result.stdout
