from os.path import exists, join
from platform import system

from pytest import mark

from pydeployment.build_linux import BuildLinux

from . import TmpFile

linux = mark.skipif(system() != "Linux", reason="System does not match.")


@mark.order(5)
@linux
def test_build_linux(build_linux: BuildLinux) -> None:
    """
    Checks that the Linux defaults were applied.

    The configured `ICON`, `APPIMAGETOOL, and `RUNTIME_FILE` files must
    exist.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build.BuildLinux
    """
    assert exists(build_linux.config.ICON)
    assert exists(build_linux.config.APPIMAGETOOL)
    assert exists(build_linux.config.RUNTIME_FILE)


@mark.order(5)
@linux
def test_build_linux_get_appimagetool(build_linux: BuildLinux) -> None:
    """
    Checks that the bundled appimagetool exists.

    The path returned for the current architecture must exist in the
    installed package.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build.BuildLinux
    """
    assert exists(build_linux._get_appimagetool())


@mark.order(5)
@linux
def test_build_linux_get_appimage_runtime(build_linux: BuildLinux) -> None:
    """
    Checks that the bundled AppImage runtime exists.

    The path returned for the current architecture must exist in the
    installed package.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build.BuildLinux
    """
    assert exists(build_linux._get_appimage_runtime())


@mark.order(5)
@linux
def test_build_linux_make_desktop_file(
    build_linux: BuildLinux,
    tmp_file: TmpFile
) -> None:
    """
    Checks that the desktop entry and its symbolic link are created.

    Running `_make_desktop_file` on a temporary app directory must
    write `<ID>.desktop` into `usr/share/applications` and create the
    link to it at the root of that directory.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    d, p = tmp_file(path="tmp")
    build_linux._make_desktop_file(d, p)
    path = join(d, "usr", "share", "applications")
    desktop_file = join(path, f"{build_linux.config.ID}.desktop")
    assert exists(desktop_file)
    # The link at the root of the app directory must exist as well
    assert exists(join(d, f"{build_linux.config.ID}.desktop"))
    # The entry must start with the section header
    with open(desktop_file, encoding="utf-8") as f:
        contents = f.read()
    assert contents.startswith("[Desktop Entry]\n")
    # Values supplied by the defaults and the configuration must be written
    assert "Type=Application\n" in contents
    assert f"Name={build_linux.config.APPNAME}\n" in contents
    assert f"Exec={p}\n" in contents
    # The icon name is the basename of the configured icon without extension
    assert "Icon=default\n" in contents


@mark.order(5)
@linux
def test_build_linux_add_appdata(
    build_linux: BuildLinux,
    tmp_file: TmpFile
) -> None:
    """
    Checks that the AppStream metadata file is copied into the app
    directory.

    After `_add_appdata` runs, the configured `APPDATA` file must be
    present in `usr/share/metainfo`.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    appdata = f"{build_linux.config.ID}.appdata.xml"
    d, p = tmp_file(path=appdata)
    build_linux.config.APPDATA = p
    build_linux._add_appdata(d)
    path = join(d, "usr", "share", "metainfo")
    assert exists(join(path, appdata))


@mark.order(5)
@linux
def test_build_linux_make_app_from_appdir(
    build_linux: BuildLinux,
    tmp_file: TmpFile
) -> None:
    """
    Checks that an app directory becomes an AppImage.

    The file at the returned package path must exist.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    d, _ = tmp_file(dir_="test", path="test")
    package = build_linux._make_app_from_appdir(d)
    assert exists(package)


@mark.order(5)
@linux
def test_build_linux_make_app(build_linux: BuildLinux) -> None:
    """
    Runs the AppImage build end to end.

    After the virtual environment is created, the package reported by
    `make_app` must exist.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build.BuildLinux
    """
    build_linux._set_up_venv()
    package = build_linux.make_app()
    assert exists(package)


@mark.order(5)
@linux
def test_build_linux_make_arc_from_appdir(
    build_linux: BuildLinux,
    tmp_file: TmpFile
) -> None:
    """
    Checks that an app directory becomes an archive.

    The `.tar.xz` file at the returned package path must exist.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    d, _ = tmp_file(dir_="test", path="test")
    package = build_linux._make_arc_from_appdir(d)
    assert exists(package)


@mark.order(5)
@linux
def test_build_linux_make_arc(build_linux: BuildLinux) -> None:
    """
    Runs the archive build end to end.

    After the virtual environment is created, the archive reported by
    `make_arc` must exist.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build.BuildLinux
    """
    build_linux._set_up_venv()
    package = build_linux.make_arc()
    assert exists(package)
