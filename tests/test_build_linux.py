from argparse import Namespace
from collections.abc import Iterator
from os import listdir
from os.path import exists, join
from platform import system
from subprocess import CalledProcessError

from pytest import mark, raises
from _pytest.monkeypatch import MonkeyPatch

from pydeployment.build_linux import BuildLinux

from . import TmpFile

linux = mark.skipif(system() != "Linux", reason="System does not match.")


@mark.order(5)
@linux
def test_build_linux(build_linux: BuildLinux) -> None:
    """
    Checks that the Linux defaults were applied.

    The configured `ICON`, `APPIMAGETOOL`, and `RUNTIME_FILE` files must
    exist.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build_linux.BuildLinux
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
    :type build_linux: pydeployment.build_linux.BuildLinux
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
    :type build_linux: pydeployment.build_linux.BuildLinux
    """
    assert exists(build_linux._get_appimage_runtime())


@mark.order(5)
@linux
def test_build_linux_platform_prefix_override(config: Namespace) -> None:
    """
    Checks that Linux-prefixed options override generic ones.

    `LINUX_FILENAME` and `LINUX_APPNAME` are set on the configuration,
    and a new `BuildLinux` must copy them to `FILENAME` and `APPNAME`
    and derive the package name from the overridden filename.

    :param config: Test configuration
    :type config: argparse.Namespace
    """
    # Supply Linux-specific overrides
    config.LINUX_FILENAME = "linuxname"
    config.LINUX_APPNAME = "Linux App"
    build = BuildLinux(config)
    # The prefixed values must reach their generic names
    assert build.config.FILENAME == "linuxname"
    assert build.config.APPNAME == "Linux App"
    # The package name must be derived from the overridden filename
    assert build.package.startswith("linuxname-")


@mark.order(5)
@linux
def test_build_linux_keeps_configured_paths(config: Namespace) -> None:
    """
    Checks that user-supplied paths are not replaced by bundled
    defaults.

    With `ICON`, `APPIMAGETOOL` and `RUNTIME_FILE` already configured,
    a new `BuildLinux` must keep those values instead of substituting
    the bundled icon, appimagetool and runtime.

    :param config: Test configuration
    :type config: argparse.Namespace
    """
    # Supply user-configured paths before the Linux defaults are applied
    config.ICON = "/custom/icon.png"
    config.APPIMAGETOOL = "/custom/appimagetool"
    config.RUNTIME_FILE = "/custom/runtime"
    build = BuildLinux(config)
    # The configured values must survive construction unchanged
    assert build.config.ICON == "/custom/icon.png"
    assert build.config.APPIMAGETOOL == "/custom/appimagetool"
    assert build.config.RUNTIME_FILE == "/custom/runtime"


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
    :type build_linux: pydeployment.build_linux.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    d, p = tmp_file(path="tmp")
    build_linux.config.VERSION = "1.2.3"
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
    assert "Categories=Utility\n" in contents
    # The icon name is the basename of the configured icon without extension
    assert "Icon=default\n" in contents
    # A configured version must reach the AppImage-specific key
    assert "X-AppImage-Version=1.2.3\n" in contents


@mark.order(5)
@linux
def test_build_linux_make_desktop_file_keeps_configured_keys(
    build_linux: BuildLinux,
    tmp_file: TmpFile
) -> None:
    """
    Checks that `_make_desktop_file` does not overwrite configured
    desktop keys with its defaults.

    `Categories` is set on the configuration before the desktop file
    is written; the entry must contain the configured value and not
    the `Utility` default.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build_linux.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    d, p = tmp_file(path="tmp")
    # Supply a desktop key that has a default in `_make_desktop_file`
    build_linux.config.Categories = "Development"
    build_linux.config.Icon = "custom-icon"
    build_linux._make_desktop_file(d, p)
    path = join(d, "usr", "share", "applications")
    desktop_file = join(path, f"{build_linux.config.ID}.desktop")
    with open(desktop_file, encoding="utf-8") as f:
        contents = f.read()
    # The configured value must be written and the default must not
    assert "Categories=Development\n" in contents
    assert "Categories=Utility\n" not in contents
    # The configured icon must replace the derived default icon
    assert "Icon=custom-icon\n" in contents
    assert "Icon=default\n" not in contents


@mark.order(5)
@linux
@mark.parametrize("bad_id", ("", ".", "..", "sub/app", "../escape"))
def test_build_linux_make_desktop_file_invalid_id(
    build_linux: BuildLinux,
    tmp_file: TmpFile,
    bad_id: str
) -> None:
    """
    Checks that `_make_desktop_file` rejects an ID that is not a plain
    file name.

    `ID` names the desktop file, so an empty value, a directory
    reference or a value containing a path separator must return `1`
    and leave the applications directory empty.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build_linux.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param bad_id: Invalid application ID
    :type bad_id: str
    """
    d, p = tmp_file(path="tmp")
    build_linux.config.ID = bad_id
    assert build_linux._make_desktop_file(d, p) == 1
    path = join(d, "usr", "share", "applications")
    # No desktop file may be written for an invalid ID
    assert listdir(path) == []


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
    :type build_linux: pydeployment.build_linux.BuildLinux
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
    :type build_linux: pydeployment.build_linux.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    d, _ = tmp_file(dir_="test", path="test")
    package = build_linux._make_app_from_appdir(d)
    assert exists(package)
    # The renamed executable and icon link must remain in the app directory
    assert exists(join(d, "AppRun"))
    assert exists(join(d, ".DirIcon"))


@mark.order(5)
@linux
def test_build_linux_make_app_from_appdir_appdata(
    build_linux: BuildLinux,
    tmp_file: TmpFile
) -> None:
    """
    Checks that configured AppStream metadata reaches the AppImage.

    With `APPDATA` set, `_make_app_from_appdir` must call the appdata
    step so the metadata file ends up in `usr/share/metainfo` of the
    packaged app directory.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build_linux.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    d, _ = tmp_file(dir_="test", path="test")
    # Supply an AppStream metadata file for the AppImage
    name = f"{build_linux.config.ID}.appdata.xml"
    _, p = tmp_file(dir_="meta", path=name)
    build_linux.config.APPDATA = p
    package = build_linux._make_app_from_appdir(d)
    assert exists(package)
    # The metadata must have been copied into the app directory
    path = join(d, "usr", "share", "metainfo", name)
    assert exists(path)


@mark.order(5)
@linux
def test_build_linux_make_app_from_appdir_command(
    build_linux: BuildLinux,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks the appimagetool command and environment built for the
    AppImage.

    With `LOG` set to `DEBUG` and a custom `RUNTIME_FILE`, the recorded
    command must pass `-v` and `--runtime-file`, the environment must
    request extraction-and-run and name the app, and the returned
    package filename must follow the derived package name.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build_linux.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # An app directory whose executable matches its basename
    d, _ = tmp_file(dir_="test", path="test")
    # A custom runtime file to pass through to appimagetool
    _, runtime = tmp_file(dir_="rt", path="runtime")
    # Record the command and environment handed to the stub
    calls = []
    def fake_run(
        cmd_: list[str],
        method: object = None,
        **kw: object
    ) -> str:
        # Capture the arguments without running appimagetool
        calls.append((cmd_, kw))
        return ""
    with monkeypatch.context() as m:
        # Use verbose mode and the custom runtime file
        m.setitem(build_linux.config.__dict__, "LOG", "DEBUG")
        m.setitem(build_linux.config.__dict__, "RUNTIME_FILE", runtime)
        # Skip the real appimagetool run
        m.setattr("pydeployment.build.run_command", fake_run)
        package = build_linux._make_app_from_appdir(d)
    cmd, kwargs = calls[0]
    # The returned filename must follow the package naming scheme
    assert package == f"{build_linux.package}.AppImage"
    # The command must carry the tool flags and the app directory
    assert "--no-check-permissions" in cmd
    assert "-v" in cmd
    assert cmd[cmd.index("--runtime-file") + 1] == runtime
    assert cmd[-1] == d
    # The environment must request extraction-and-run and name the app
    env = kwargs["env"]
    assert env["APPIMAGE_EXTRACT_AND_RUN"] == "1"
    assert env["ARCH"] == build_linux.arch
    assert env["APPIMAGETOOL_APP_NAME"] == build_linux.package.removesuffix(
        f"-{build_linux.arch}"
    )


@mark.order(5)
@linux
def test_build_linux_make_app_from_appdir_default_command(
    build_linux: BuildLinux,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks the appimagetool command without verbose mode or a runtime.

    With `LOG` at `INFO` and `RUNTIME_FILE` cleared, the recorded
    command must omit `-v` and `--runtime-file`, keep the tool flags
    and still name the app directory last.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build_linux.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # An app directory whose executable matches its basename
    d, _ = tmp_file(dir_="test", path="test")
    # Record the command handed to the stub
    calls = []
    def fake_run(
        cmd_: list[str],
        method: object = None,
        **kw: object
    ) -> str:
        # Capture the arguments without running appimagetool
        calls.append(cmd_)
        return ""
    with monkeypatch.context() as m:
        # Non-debug logging and no configured runtime file
        m.setitem(build_linux.config.__dict__, "LOG", "INFO")
        m.setitem(build_linux.config.__dict__, "RUNTIME_FILE", None)
        # Skip the real appimagetool run
        m.setattr("pydeployment.build.run_command", fake_run)
        package = build_linux._make_app_from_appdir(d)
    cmd = calls[0]
    # The returned filename must follow the package naming scheme
    assert package == f"{build_linux.package}.AppImage"
    # The optional flags must be absent
    assert "-v" not in cmd
    assert "--runtime-file" not in cmd
    # The tool flags and the app directory must still be passed
    assert "--no-check-permissions" in cmd
    assert cmd[-1] == d


@mark.order(5)
@linux
def test_build_linux_make_app_from_appdir_failure(
    build_linux: BuildLinux,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that a failing appimagetool run is not reported as a package.

    The command runner is replaced with a stub raising
    `CalledProcessError`; `_make_app_from_appdir` must propagate the
    error instead of returning the expected package filename.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build_linux.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # An app directory whose executable matches its basename
    d, _ = tmp_file(dir_="test", path="test")
    def fail_run(
        cmd: list[str],
        method: object = None,
        **kwargs: object
    ) -> str:
        # Stand in for a non-zero appimagetool exit
        raise CalledProcessError(1, cmd)
    with monkeypatch.context() as m:
        # Skip the real appimagetool run with a failing stub
        m.setattr("pydeployment.build.run_command", fail_run)
        with raises(CalledProcessError):
            build_linux._make_app_from_appdir(d)


@mark.order(5)
@linux
def test_build_linux_make_app_from_appdir_invalid_desktop_key(
    build_linux: BuildLinux,
    tmp_file: TmpFile
) -> None:
    """
    Checks that an invalid desktop key aborts AppImage packaging.

    A desktop value containing a newline would start a new key in the
    `.desktop` entry, so `_make_desktop_file` must return `1`; when
    `_make_app_from_appdir` receives that code it must stop before
    copying the icon or running appimagetool and return the error code.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build_linux.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    # An app directory whose executable matches its basename
    d, _ = tmp_file(dir_="test", path="test")
    # A desktop value containing a newline must be rejected
    build_linux.config.Categories = "Utility\nExec=evil"
    assert build_linux._make_app_from_appdir(d) == 1
    # The invalid value must not have been written into the entry
    desktop_file = join(
        d, "usr", "share", "applications", f"{build_linux.config.ID}.desktop"
    )
    with open(desktop_file, encoding="utf-8") as f:
        contents = f.read()
    assert "Exec=evil" not in contents
    # Packaging must stop before the icon link is created
    assert not exists(join(d, ".DirIcon"))


@mark.order(5)
@linux
def test_build_linux_make_app(build_linux: BuildLinux) -> None:
    """
    Runs the AppImage build end to end.

    After the virtual environment is created, the package reported by
    `make_app` must exist.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build_linux.BuildLinux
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
    :type build_linux: pydeployment.build_linux.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    d, _ = tmp_file(dir_="test", path="test")
    package = build_linux._make_arc_from_appdir(d)
    assert exists(package)


@mark.order(5)
@linux
def test_build_linux_make_app_onefile_error(
    build_linux: BuildLinux,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `make_app` rejects a one-file PyInstaller bundle.

    A plain file is placed in `dist` while PyInstaller is stubbed by
    replacing the module-level command runner, so `make_app` must detect
    that no application directory was produced and return `1`.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build_linux.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A one-file executable stands in for a broken bundle layout
    tmp_file(dir_="dist", path="app")
    def fake_run(cmd: list[str], **kwargs: object) -> Iterator[str]:
        # Skip the real PyInstaller run by yielding no output
        return iter(())
    with monkeypatch.context() as m:
        # Use a spec target so no generated spec file needs moving
        m.setitem(build_linux.config.__dict__, "MODE", "SPEC")
        # Skip the real PyInstaller run
        m.setattr("pydeployment.build.run_command", fake_run)
        assert build_linux.make_app() == 1


@mark.order(5)
@linux
def test_build_linux_make_app_empty_dist(
    build_linux: BuildLinux,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `make_app` rejects an empty `dist` directory.

    When PyInstaller leaves `dist` empty, the `glob` lookup finds
    nothing to package and `make_app` must return `1` through the
    `IndexError` branch. The command runner is stubbed and a spec target
    is used so no generated spec file needs moving.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build_linux.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # An empty dist directory stands in for a PyInstaller run that
    # produced nothing
    tmp_file(dir_="dist")
    def fake_run(cmd: list[str], **kwargs: object) -> Iterator[str]:
        # Skip the real PyInstaller run by yielding no output
        return iter(())
    with monkeypatch.context() as m:
        # Use a spec target so no generated spec file needs moving
        m.setitem(build_linux.config.__dict__, "MODE", "SPEC")
        # Skip the real PyInstaller run
        m.setattr("pydeployment.build.run_command", fake_run)
        assert build_linux.make_app() == 1


@mark.order(5)
@linux
def test_build_linux_make_app_pyinstaller_failure(
    build_linux: BuildLinux,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `make_app` stops when `run_pyinstaller` fails.

    A file is placed in `dist` while `run_pyinstaller` is stubbed to
    return `1`, as it does when the target is refused or the `build`
    directory is a symlink; `make_app` must return `1` without
    packaging the pre-existing `dist` contents.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build_linux.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A pre-existing dist directory must not be packaged
    tmp_file(dir_="dist", path="app")
    # Record any packaging attempt
    calls = []
    with monkeypatch.context() as m:
        # Stand in for a PyInstaller run that was never started
        m.setattr(
            "pydeployment.build.Build.run_pyinstaller",
            lambda self, target: 1
        )
        # Record packaging in case the failure is swallowed
        m.setattr(
            build_linux,
            "_make_app_from_appdir",
            lambda appdir: calls.append(appdir) or "app.AppImage"
        )
        assert build_linux.make_app() == 1
    # Packaging must not run after PyInstaller was skipped
    assert not calls


@mark.order(5)
@linux
def test_build_linux_make_arc_from_appdir_license(
    build_linux: BuildLinux,
    tmp_file: TmpFile
) -> None:
    """
    Checks that a configured license file is copied into the archive.

    With `LICENSE` set, `_make_arc_from_appdir` must copy the file into
    the application directory before archiving.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build_linux.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    d, _ = tmp_file(dir_="test", path="test")
    # Supply a license file for the archive to pick up
    _, license_ = tmp_file(dir_="lic", path="LICENSE")
    build_linux.config.LICENSE = license_
    package = build_linux._make_arc_from_appdir(d)
    assert exists(package)
    assert exists(join(d, "LICENSE"))


@mark.order(5)
@linux
def test_build_linux_make_arc(build_linux: BuildLinux) -> None:
    """
    Runs the archive build end to end.

    After the virtual environment is created, the archive reported by
    `make_arc` must exist.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build_linux.BuildLinux
    """
    build_linux._set_up_venv()
    package = build_linux.make_arc()
    assert exists(package)


@mark.order(5)
@linux
def test_build_linux_make_arc_pyinstaller_failure(
    build_linux: BuildLinux,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `make_arc` stops when `run_pyinstaller` fails.

    A file is placed in `dist` while `run_pyinstaller` is stubbed to
    return `1`; `make_arc` must return `1` without archiving the
    pre-existing `dist` contents.

    :param build_linux: Instance of BuildLinux
    :type build_linux: pydeployment.build_linux.BuildLinux
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A pre-existing dist directory must not be packaged
    tmp_file(dir_="dist", path="app")
    # Record any packaging attempt
    calls = []
    with monkeypatch.context() as m:
        # Stand in for a PyInstaller run that was never started
        m.setattr(
            "pydeployment.build.Build.run_pyinstaller",
            lambda self, target: 1
        )
        # Record packaging in case the failure is swallowed
        m.setattr(
            build_linux,
            "_make_arc_from_appdir",
            lambda appdir: calls.append(appdir) or "app.tar.xz"
        )
        assert build_linux.make_arc() == 1
    # Packaging must not run after PyInstaller was skipped
    assert not calls
