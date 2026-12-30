from os import mkdir
from os.path import exists
from platform import system

from pytest import mark

from pydeployment.build_windows import BuildWindows

from . import TmpFile

windows = mark.skipif(system() != "Windows", reason="System does not match.")


@mark.order(7)
@windows
def test_build_windows(build_windows: BuildWindows) -> None:
    """
    Checks that the Windows defaults were applied.

    The configured `ICON`, `NSIS`, and `MAKENSIS` files must exist.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build.BuildWindows
    """
    assert exists(build_windows.config.ICON)
    assert exists(build_windows.config.NSIS)
    assert exists(build_windows.config.MAKENSIS)


@mark.order(7)
@windows
def test_build_windows_get_makensis(build_windows: BuildWindows) -> None:
    """
    Checks that the bundled `makensis.exe` exists.

    The path returned must exist in the installed package.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build.BuildWindows
    """
    assert exists(build_windows._get_makensis())


@mark.order(7)
@windows
def test_build_windows_make_app_from_appdir(
    build_windows: BuildWindows,
    tmp_file: TmpFile
) -> None:
    """
    Checks that an app directory becomes an installer.

    With the `build` directory created, the installer returned by the
    method must exist.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build.BuildWindows
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    # Create build directory for this test
    mkdir("build")
    d, _ = tmp_file(dir_="test", path="test")
    package = build_windows._make_app_from_appdir(d)
    assert exists(package)


@mark.order(7)
@windows
def test_build_windows_make_app(build_windows: BuildWindows) -> None:
    """
    Runs the installer build end to end.

    After the virtual environment is created, the package reported by
    `make_app` must exist.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build.BuildWindows
    """
    build_windows._set_up_venv()
    package = build_windows.make_app()
    assert exists(package)


@mark.order(7)
@windows
def test_build_windows_make_arc_from_appdir(
    build_windows: BuildWindows,
    tmp_file: TmpFile
) -> None:
    """
    Checks that an app directory becomes a `.zip` archive.

    The archive at the returned package path must exist.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build.BuildWindows
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    d, _ = tmp_file(dir_="test", path="test")
    package = build_windows._make_arc_from_appdir(d)
    assert exists(package)


@mark.order(7)
@windows
def test_build_windows_make_arc(build_windows: BuildWindows) -> None:
    """
    Runs the archive build end to end.

    After the virtual environment is created, the archive reported by
    `make_arc` must exist.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build.BuildWindows
    """
    build_windows._set_up_venv()
    package = build_windows.make_arc()
    assert exists(package)
