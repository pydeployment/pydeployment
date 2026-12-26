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
