from argparse import Namespace
from collections.abc import Callable

from pytest import mark
from _pytest.monkeypatch import MonkeyPatch

from pydeployment.build_config import BuildConfig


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
    signing is attempted, and `main()` must return `0`.

    :param main: Main function
    :type main: Callable[[], int]
    :param mock_build_config: BuildConfig class
    :type mock_build_config: pydeployment.build_config.BuildConfig
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param config: Test configuration
    :type config: argparse.Namespace
    """
    with monkeypatch.context() as m:
        m.setattr(mock_build_config, "get_config", lambda _: config)
        m.delitem(config.__dict__, "CERT", raising=False)
        assert main() == 0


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
        ("Linux", "BuildLinux")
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
