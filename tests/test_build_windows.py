from argparse import Namespace
from collections.abc import Iterator
from os import mkdir
from os.path import abspath, basename, exists, join
from pathlib import Path
from platform import system
from subprocess import CalledProcessError

from pytest import mark, raises
from _pytest.monkeypatch import MonkeyPatch

from pydeployment.build import Build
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
    :type build_windows: pydeployment.build_windows.BuildWindows
    """
    assert exists(build_windows.config.ICON)
    assert exists(build_windows.config.NSIS)
    assert exists(build_windows.config.MAKENSIS)
    # The icon option and its value must be appended for script targets
    args = build_windows.config.PYI_ARGS
    index = args.index("-i") if "-i" in args else args.index("--icon")
    assert args[index + 1] == build_windows.config.ICON


@mark.order(7)
@windows
def test_build_windows_get_makensis(build_windows: BuildWindows) -> None:
    """
    Checks that the bundled `makensis.exe` exists.

    The path returned must exist in the installed package.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build_windows.BuildWindows
    """
    assert exists(build_windows._get_makensis())


@mark.order(7)
@windows
def test_build_windows_platform_prefix_override(config: Namespace) -> None:
    """
    Checks that Windows-prefixed options override generic ones.

    `WINDOWS_FILENAME` and `WINDOWS_APPNAME` are set on the
    configuration, and a new `BuildWindows` must copy them to `FILENAME`
    and `APPNAME` and derive the package name from the overridden
    filename.

    :param config: Test configuration
    :type config: argparse.Namespace
    """
    # Supply Windows-specific overrides
    config.WINDOWS_FILENAME = "windowsname"
    config.WINDOWS_APPNAME = "Windows App"
    build = BuildWindows(config)
    # The prefixed values must reach their generic names
    assert build.config.FILENAME == "windowsname"
    assert build.config.APPNAME == "Windows App"
    # The package name must be derived from the overridden filename
    assert build.package.startswith("windowsname-")


@mark.order(7)
@windows
def test_build_windows_keeps_configured_paths(config: Namespace) -> None:
    """
    Checks that user-supplied paths are not replaced by bundled
    defaults.

    With `ICON`, `NSIS` and `MAKENSIS` already configured, a new
    `BuildWindows` must keep those values instead of substituting the
    bundled icon, NSIS template and makensis binary.

    :param config: Test configuration
    :type config: argparse.Namespace
    """
    # Supply user-configured paths before the Windows defaults are applied
    config.ICON = "/custom/icon.ico"
    config.NSIS = "/custom/build.nsi"
    config.MAKENSIS = "/custom/makensis.exe"
    build = BuildWindows(config)
    # The configured values must survive construction unchanged
    assert build.config.ICON == "/custom/icon.ico"
    assert build.config.NSIS == "/custom/build.nsi"
    assert build.config.MAKENSIS == "/custom/makensis.exe"


@mark.order(7)
@windows
def test_build_windows_spec_mode_skips_icon(config: Namespace) -> None:
    """
    Checks that the bundled icon option is only added for script
    targets.

    With `MODE` set to `SPEC`, the target is a spec file that already
    names its icon, so `BuildWindows` must leave `PYI_ARGS` unchanged
    instead of appending the bundled icon.

    :param config: Test configuration
    :type config: argparse.Namespace
    """
    # A spec target must not receive the bundled icon option
    config.MODE = "SPEC"
    before = list(config.PYI_ARGS)
    build = BuildWindows(config)
    assert build.config.PYI_ARGS == before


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
    :type build_windows: pydeployment.build_windows.BuildWindows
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
def test_build_windows_make_app_from_appdir_license(
    build_windows: BuildWindows,
    tmp_file: TmpFile
) -> None:
    """
    Checks that a configured license file is staged for the installer.

    With `LICENSE` set, `_make_app_from_appdir` must copy the file to
    `build/LICENSE.txt` before running `makensis`, so the NSIS template
    can include it.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build_windows.BuildWindows
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    # Create build directory for this test
    mkdir("build")
    d, _ = tmp_file(dir_="test", path="test")
    # Supply a license file for the installer to pick up
    _, license_ = tmp_file(dir_="lic", path="LICENSE")
    build_windows.config.LICENSE = license_
    package = build_windows._make_app_from_appdir(d)
    assert exists(package)
    # The license must have been staged for the NSIS script
    assert exists(join("build", "LICENSE.txt"))


@mark.order(7)
@windows
def test_build_windows_make_app_from_appdir_without_license(
    build_windows: BuildWindows,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks the NSIS inputs when no license file is configured.

    With `LICENSE` unset, the `LICENSE` info file must record `None`
    and no `LICENSE.txt` may be staged in `build`; the stubbed
    `makensis` still produces and returns the installer.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build_windows.BuildWindows
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The `build` directory receives the NSIS inputs and outputs
    tmp_file(dir_="build")
    # An app directory for the installer inputs
    d, _ = tmp_file(dir_="test", path="test")
    def fake_run(
        cmd: list[str],
        method: object = None,
        **kwargs: object
    ) -> str:
        # Stand in for makensis by producing the installer
        (Path("build") / "setup.exe").write_text("", encoding="utf-8")
        return ""
    with monkeypatch.context() as m:
        # Make sure no license file is configured
        m.delitem(build_windows.config.__dict__, "LICENSE", raising=False)
        # Skip the real makensis run
        m.setattr("pydeployment.build.run_command", fake_run)
        package = build_windows._make_app_from_appdir(d)
    # The missing license must be recorded as None, not as a filename
    assert (Path("build") / "LICENSE").read_text(encoding="utf-8") == "None"
    # No license file may have been staged for the template
    assert not exists(join("build", "LICENSE.txt"))
    # The installer must still be moved to the working directory
    assert package == "setup.exe"
    assert exists(package)


@mark.order(7)
@windows
def test_build_windows_make_app_from_appdir_build_info(
    build_windows: BuildWindows,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks the NSIS build-info files written before `makensis` runs.

    `makensis` is stubbed and the stub writes a fake installer into
    `build`. The files `APPDIR`, `FILENAME`, `ICON`, `LICENSE`,
    `INSTALLSIZE`, and `ARCH` must contain values taken from the
    configuration and the app directory, and the returned filename must
    be the moved installer.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build_windows.BuildWindows
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The `build` directory receives the NSIS inputs and outputs
    tmp_file(dir_="build")
    # An app directory and a license file for the installer inputs
    d, _ = tmp_file(dir_="test", path="test")
    _, license_ = tmp_file(dir_="lic", path="LICENSE")
    def fake_run(
        cmd: list[str],
        method: object = None,
        **kwargs: object
    ) -> str:
        # Stand in for makensis by producing the installer
        (Path("build") / "setup.exe").write_text("", encoding="utf-8")
        return ""
    with monkeypatch.context() as m:
        # Supply a license file so the LICENSE info file is non-None
        m.setitem(build_windows.config.__dict__, "LICENSE", license_)
        # Supply metadata so every remaining info file is non-empty
        m.setitem(build_windows.config.__dict__, "VERSION", "1.2.3")
        m.setitem(build_windows.config.__dict__, "AUTHOR", "Author")
        m.setitem(build_windows.config.__dict__, "PUBLISHER", "Publisher")
        m.setitem(build_windows.config.__dict__, "DESCRIPTION", "Description")
        # Skip the real makensis run
        m.setattr("pydeployment.build.run_command", fake_run)
        package = build_windows._make_app_from_appdir(d)
    # The generated info files must describe the bundle
    assert (Path("build") / "APPDIR").read_text(encoding="utf-8") == abspath(d)
    assert (Path("build") / "FILENAME").read_text(encoding="utf-8") == (
        build_windows.config.FILENAME
    )
    assert (Path("build") / "ICON").read_text(encoding="utf-8") == (
        basename(build_windows.config.ICON)
    )
    assert (Path("build") / "LICENSE").read_text(encoding="utf-8") == (
        "LICENSE.txt"
    )
    assert (Path("build") / "ARCH").read_text(encoding="utf-8") == (
        build_windows.arch
    )
    # The remaining metadata files must carry the configured values
    assert (Path("build") / "APPNAME").read_text(encoding="utf-8") == (
        build_windows.config.APPNAME
    )
    assert (Path("build") / "VERSION").read_text(encoding="utf-8") == "1.2.3"
    assert (Path("build") / "AUTHOR").read_text(encoding="utf-8") == "Author"
    assert (Path("build") / "PUBLISHER").read_text(
        encoding="utf-8"
    ) == "Publisher"
    assert (Path("build") / "DESCRIPTION").read_text(
        encoding="utf-8"
    ) == "Description"
    assert (Path("build") / "INSTALLSIZE").read_text(encoding="utf-8") == (
        str(Build.calc_dir_size(d))
    )
    # The installer must be moved to the working directory under its name
    assert package == "setup.exe"
    assert exists(package)


@mark.order(7)
@windows
def test_build_windows_make_app_from_appdir_makensis_failure(
    build_windows: BuildWindows,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that a failing makensis run is not reported as an installer.

    The command runner is replaced with a stub raising
    `CalledProcessError`; `_make_app_from_appdir` must propagate the
    error instead of returning an installer filename.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build_windows.BuildWindows
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The `build` directory receives the NSIS inputs
    tmp_file(dir_="build")
    d, _ = tmp_file(dir_="test", path="test")
    def fail_run(
        cmd: list[str],
        method: object = None,
        **kwargs: object
    ) -> str:
        # Stand in for a non-zero makensis exit
        raise CalledProcessError(1, cmd)
    with monkeypatch.context() as m:
        # Skip the real makensis run with a failing stub
        m.setattr("pydeployment.build.run_command", fail_run)
        with raises(CalledProcessError):
            build_windows._make_app_from_appdir(d)


@mark.order(7)
@windows
def test_build_windows_make_app_from_appdir_no_installer(
    build_windows: BuildWindows,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_make_app_from_appdir` reports a missing installer.

    The command runner is stubbed to succeed without writing an `.exe`
    into `build`, as `makensis` would do if it failed to emit the
    installer; the method must return `1` through the `IndexError`
    branch instead of raising.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build_windows.BuildWindows
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The `build` directory receives the NSIS inputs and would hold the installer
    tmp_file(dir_="build")
    # An app directory for the installer inputs
    d, _ = tmp_file(dir_="test", path="test")
    def fake_run(
        cmd: list[str],
        method: object = None,
        **kwargs: object
    ) -> str:
        # Stand in for makensis that produces no installer
        return ""
    with monkeypatch.context() as m:
        # Make sure no license file is configured
        m.delitem(build_windows.config.__dict__, "LICENSE", raising=False)
        # Skip the real makensis run
        m.setattr("pydeployment.build.run_command", fake_run)
        assert build_windows._make_app_from_appdir(d) == 1


@mark.order(7)
@windows
def test_build_windows_make_app_from_appdir_invalid_value(
    build_windows: BuildWindows,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that a control character in a build value aborts packaging.

    NSIS value files are written one per line, so an embedded newline
    would inject an extra directive; with `DESCRIPTION` containing a
    newline, `_make_app_from_appdir` must return `1`, must not run
    `makensis` and must not write the offending info file.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build_windows.BuildWindows
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The `build` directory receives the NSIS inputs
    tmp_file(dir_="build")
    # An app directory for the installer inputs
    d, _ = tmp_file(dir_="test", path="test")
    # Record whether makensis was reached
    calls = []
    def fake_run(
        cmd: list[str],
        method: object = None,
        **kwargs: object
    ) -> str:
        # Record the run without executing makensis
        calls.append(cmd)
        return ""
    with monkeypatch.context() as m:
        # A newline in a value would start a new NSIS directive
        m.setitem(build_windows.config.__dict__, "DESCRIPTION", "a\nb")
        # Skip the real makensis run
        m.setattr("pydeployment.build.run_command", fake_run)
        assert build_windows._make_app_from_appdir(d) == 1
    # The offending value must stop packaging before makensis runs
    assert not calls
    assert not exists(join("build", "DESCRIPTION"))


@mark.order(7)
@windows
def test_build_windows_make_app_from_appdir_symlink_refused(
    build_windows: BuildWindows,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_make_app_from_appdir` refuses to write through a
    symlink in `build`.

    A `build` tree left over from an earlier `--no-clean` run may
    contain symlinks, so a value file that is a link must stop
    packaging: `_make_app_from_appdir` must return `1` before copying
    the template or writing any info file, and must not run
    `makensis`. `islink` is stubbed so the guard is exercised without
    needing symlink privileges on Windows.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build_windows.BuildWindows
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The `build` directory receives the NSIS inputs
    tmp_file(dir_="build")
    # An app directory for the installer inputs
    d, _ = tmp_file(dir_="test", path="test")
    # Record whether makensis was reached
    calls = []
    def fake_run(
        cmd: list[str],
        method: object = None,
        **kwargs: object
    ) -> str:
        # Record the run without executing makensis
        calls.append(cmd)
        return ""
    with monkeypatch.context() as m:
        # Pretend one of the NSIS value files is a symlink
        m.setattr(
            "pydeployment.build_windows.islink",
            lambda path: path == join("build", "APPDIR")
        )
        # Skip the real makensis run
        m.setattr("pydeployment.build.run_command", fake_run)
        assert build_windows._make_app_from_appdir(d) == 1
    # No command may run and no build input may be written
    assert not calls
    assert not exists(join("build", "build.nsi"))
    assert not exists(join("build", "APPDIR"))


@mark.order(7)
@windows
def test_build_windows_make_app(build_windows: BuildWindows) -> None:
    """
    Runs the installer build end to end.

    After the virtual environment is created, the package reported by
    `make_app` must exist.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build_windows.BuildWindows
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
    :type build_windows: pydeployment.build_windows.BuildWindows
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    d, _ = tmp_file(dir_="test", path="test")
    package = build_windows._make_arc_from_appdir(d)
    assert exists(package)


@mark.order(7)
@windows
def test_build_windows_make_app_onefile_error(
    build_windows: BuildWindows,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `make_app` rejects a one-file PyInstaller bundle.

    A plain file is placed in `dist` while PyInstaller is stubbed by
    replacing the module-level command runner, so `make_app` must detect
    that no application directory was produced and return `1`.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build_windows.BuildWindows
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A one-file executable stands in for a broken bundle layout
    tmp_file(dir_="dist", path="app.exe")
    def fake_run(cmd: list[str], **kwargs: object) -> Iterator[str]:
        # Skip the real PyInstaller run by yielding no output
        return iter(())
    with monkeypatch.context() as m:
        # Use a spec target so no generated spec file needs moving
        m.setitem(build_windows.config.__dict__, "MODE", "SPEC")
        # Skip the real PyInstaller run
        m.setattr("pydeployment.build.run_command", fake_run)
        assert build_windows.make_app() == 1


@mark.order(7)
@windows
def test_build_windows_make_app_empty_dist(
    build_windows: BuildWindows,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `make_app` rejects an empty `dist` directory.

    When PyInstaller leaves `dist` empty, the `glob` lookup finds
    nothing to package and `make_app` must return `1` through the
    `IndexError` branch. The command runner is stubbed and a spec target
    is used so no generated spec file needs moving.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build_windows.BuildWindows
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
        m.setitem(build_windows.config.__dict__, "MODE", "SPEC")
        # Skip the real PyInstaller run
        m.setattr("pydeployment.build.run_command", fake_run)
        assert build_windows.make_app() == 1


@mark.order(7)
@windows
def test_build_windows_make_app_pyinstaller_failure(
    build_windows: BuildWindows,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `make_app` stops when `run_pyinstaller` fails.

    A file is placed in `dist` while `run_pyinstaller` is stubbed to
    return `1`, as it does when the target is refused or the `build`
    directory is a symlink; `make_app` must return `1` without
    packaging the pre-existing `dist` contents.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build_windows.BuildWindows
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A pre-existing dist directory must not be packaged
    tmp_file(dir_="dist", path="app.exe")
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
            build_windows,
            "_make_app_from_appdir",
            lambda appdir: calls.append(appdir) or "setup.exe"
        )
        assert build_windows.make_app() == 1
    # Packaging must not run after PyInstaller was skipped
    assert not calls


@mark.order(7)
@windows
def test_build_windows_make_arc_from_appdir_license(
    build_windows: BuildWindows,
    tmp_file: TmpFile
) -> None:
    """
    Checks that a configured license file is copied into the `.zip`
    archive.

    With `LICENSE` set, `_make_arc_from_appdir` must copy the file into
    the application directory before archiving.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build_windows.BuildWindows
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    d, _ = tmp_file(dir_="test", path="test")
    # Supply a license file for the archive to pick up
    _, license_ = tmp_file(dir_="lic", path="LICENSE")
    build_windows.config.LICENSE = license_
    package = build_windows._make_arc_from_appdir(d)
    assert exists(package)
    assert exists(join(d, "LICENSE"))


@mark.order(7)
@windows
def test_build_windows_make_arc(build_windows: BuildWindows) -> None:
    """
    Runs the archive build end to end.

    After the virtual environment is created, the archive reported by
    `make_arc` must exist.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build_windows.BuildWindows
    """
    build_windows._set_up_venv()
    package = build_windows.make_arc()
    assert exists(package)


@mark.order(7)
@windows
def test_build_windows_make_arc_pyinstaller_failure(
    build_windows: BuildWindows,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `make_arc` stops when `run_pyinstaller` fails.

    A file is placed in `dist` while `run_pyinstaller` is stubbed to
    return `1`; `make_arc` must return `1` without archiving the
    pre-existing `dist` contents.

    :param build_windows: Instance of BuildWindows
    :type build_windows: pydeployment.build_windows.BuildWindows
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A pre-existing dist directory must not be packaged
    tmp_file(dir_="dist", path="app.exe")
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
            build_windows,
            "_make_arc_from_appdir",
            lambda appdir: calls.append(appdir) or "setup.zip"
        )
        assert build_windows.make_arc() == 1
    # Packaging must not run after PyInstaller was skipped
    assert not calls
