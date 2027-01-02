from argparse import Namespace
from collections.abc import Iterator
from glob import glob
from os import environ, mkdir, symlink
from os.path import exists, islink, join
from platform import system
from shutil import rmtree
from subprocess import CalledProcessError

from pytest import mark, raises
from _pytest.monkeypatch import MonkeyPatch

from pydeployment.build_config import BuildConfig
from pydeployment.build_macos import BuildMacos

from . import TmpFile

macos = mark.skipif(system() != "Darwin", reason="System does not match.")


@mark.order(6)
@macos
def test_build_macos(build_macos: BuildMacos) -> None:
    """
    Checks that the macOS defaults were applied.

    The configured `ICON` and `ENTI` files must both exist.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build.BuildMacos
    """
    assert exists(build_macos.config.ICON)
    assert exists(build_macos.config.ENTI)
    assert "-i" in build_macos.config.PYI_ARGS
    assert build_macos.config.ICON in build_macos.config.PYI_ARGS
    if not build_macos.config.ARCHIVE:
        assert any(
            flag in build_macos.config.PYI_ARGS
            for flag in ("-w", "--windowed", "--noconsole")
        )


@mark.order(6)
@macos
def test_build_macos_platform_prefix_override(config: Namespace) -> None:
    """
    Checks that macOS-prefixed options override generic ones.

    `MACOS_FILENAME` and `MACOS_APPNAME` are set on the configuration,
    and a new `BuildMacos` must copy them to `FILENAME` and `APPNAME`
    and derive the package name from the overridden filename.

    :param config: Test configuration
    :type config: argparse.Namespace
    """
    # Supply macOS-specific overrides
    config.MACOS_FILENAME = "macname"
    config.MACOS_APPNAME = "Mac App"
    build = BuildMacos(config)
    # The prefixed values must reach their generic names
    assert build.config.FILENAME == "macname"
    assert build.config.APPNAME == "Mac App"
    # The package name must be derived from the overridden filename
    assert build.package.startswith("macname-")


@mark.order(6)
@macos
def test_build_macos_keeps_configured_paths(config: Namespace) -> None:
    """
    Checks that user-supplied paths are not replaced by bundled
    defaults.

    With `ICON` and `ENTI` already configured, a new `BuildMacos` must
    keep those values instead of substituting the bundled icon and
    entitlements file.

    :param config: Test configuration
    :type config: argparse.Namespace
    """
    # Supply user-configured paths before the macOS defaults are applied
    config.ICON = "/custom/icon.icns"
    config.ENTI = "/custom/entitlements.plist"
    build = BuildMacos(config)
    # The configured values must survive construction unchanged
    assert build.config.ICON == "/custom/icon.icns"
    assert build.config.ENTI == "/custom/entitlements.plist"


@mark.order(6)
@macos
def test_build_macos_archive_mode_args(config: Namespace) -> None:
    """
    Checks that archive mode omits the windowed option on macOS.

    With `ARCHIVE` set and a script target, a new `BuildMacos` must
    still add the icon option but must not add `-w`/`--windowed`/
    `--noconsole`, since the archive is not a windowed app bundle.

    :param config: Test configuration
    :type config: argparse.Namespace
    """
    # Enable archive mode and rebuild from the configuration
    config.ARCHIVE = True
    build = BuildMacos(config)
    args = build.config.PYI_ARGS
    # The icon option must still be injected for a script target
    assert "-i" in args or "--icon" in args
    # The windowed option must be omitted in archive mode
    assert not any(
        flag in args for flag in ("-w", "--windowed", "--noconsole")
    )


@mark.order(6)
@macos
def test_build_macos_spec_mode_args(config: Namespace) -> None:
    """
    Checks that spec mode adds no PyInstaller options on macOS.

    With `MODE` set to `SPEC`, a new `BuildMacos` must not add the
    icon or windowed options, since the spec file already supplies
    them.

    :param config: Test configuration
    :type config: argparse.Namespace
    """
    # Select spec mode and rebuild from the configuration
    config.MODE = "SPEC"
    build = BuildMacos(config)
    args = build.config.PYI_ARGS
    # No script-mode options may be injected for a spec target
    assert "-i" not in args and "--icon" not in args
    assert not any(
        flag in args for flag in ("-w", "--windowed", "--noconsole")
    )


@mark.order(6)
@macos
@mark.skipif(
    not environ.get("ENV_FILE") or not exists(environ["ENV_FILE"]),
    reason="Set ENV_FILE to a file holding notarization credentials."
)
def test_build_macos_notarize_app(
    build_macos: BuildMacos,
    build_config: BuildConfig,
    tmp_file: TmpFile
) -> None:
    """
    Checks notarization of a signed app bundle.

    Skipped unless an explicitly set ENV_FILE with notarization
    credentials is present. The test signs and builds the app, then
    requires `_notarize_app` to return `0`.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build.BuildMacos
    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    _, p = tmp_file(path="tmp.py")
    build_macos._set_up_venv()
    build_macos.validate_pyi_arg(
        ["--codesign-identity"], f"'{build_macos.config.CERT}'"
    )
    build_macos.validate_pyi_arg(
        ["--osx-entitlements-file"], f"'{build_macos.config.ENTI}'"
    )
    build_macos.run_pyinstaller(p)
    d = glob(join("dist", "*.app"))[0]
    assert build_macos._notarize_app(d) == 0


@mark.order(6)
@macos
def test_build_macos_notarize_app_without_credentials(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_notarize_app` fails when no credentials are set.

    With neither a keychain profile nor a complete Apple ID set
    configured, the method must return `1` after the zip step. The
    module-level command runner is stubbed so no macOS tooling is
    invoked.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A directory standing in for the .app bundle
    d, _ = tmp_file(dir_="test", path="test")
    # Record the commands the stub receives
    commands = []
    def fake_run(cmd: list[str], **kwargs: object) -> Iterator[str]:
        # Record the command without executing it
        commands.append(cmd)
        return iter(())
    with monkeypatch.context() as m:
        # Leave all notarization credentials unset
        for key in ("KEYC", "APID", "TMID", "PASS"):
            m.delitem(build_macos.config.__dict__, key, raising=False)
        # Skip the real ditto/notarytool/stapler calls
        m.setattr("pydeployment.build.run_command", fake_run)
        assert build_macos._notarize_app(d) == 1
    # Only the zip step may have run before the missing credentials fail
    assert len(commands) == 1
    assert commands[0][0] == "/usr/bin/ditto"


@mark.order(6)
@macos
def test_build_macos_notarize_app_keychain_profile(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_notarize_app` submits with the stored keychain profile.

    With `KEYC` set, the zipped bundle must be submitted with
    `--keychain-profile`, followed by the stapler step, and the method
    must return `0`. The module-level command runner is stubbed so no
    macOS tooling is invoked.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A directory standing in for the .app bundle
    d, _ = tmp_file(dir_="test", path="test")
    # Record the commands the stub receives
    commands = []
    def fake_run(cmd: list[str], **kwargs: object) -> Iterator[str]:
        # Record the command without executing it
        commands.append(cmd)
        return iter(())
    with monkeypatch.context() as m:
        # Configure a stored keychain profile
        m.setitem(build_macos.config.__dict__, "KEYC", "my-profile")
        # Skip the real ditto/notarytool/stapler calls
        m.setattr("pydeployment.build.run_command", fake_run)
        assert build_macos._notarize_app(d) == 0
    # The submit command must use the keychain profile
    assert any(
        "--keychain-profile" in cmd and "my-profile" in cmd
        for cmd in commands
    )
    # The stapler step must finish the notarization
    assert any("staple" in cmd for cmd in commands)


@mark.order(6)
@macos
def test_build_macos_notarize_app_apple_id(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_notarize_app` submits with the Apple ID credentials.

    With `APID`, `TMID`, and `PASS` set and no keychain profile, the
    zipped bundle must be submitted with `--apple-id`, `--team-id` and
    `--password`, followed by the stapler step, and the method must
    return `0`. The module-level command runner is stubbed so no macOS
    tooling is invoked.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A directory standing in for the .app bundle
    d, _ = tmp_file(dir_="test", path="test")
    # Record the commands the stub receives
    commands = []
    def fake_run(cmd: list[str], **kwargs: object) -> Iterator[str]:
        # Record the command without executing it
        commands.append(cmd)
        return iter(())
    with monkeypatch.context() as m:
        # Configure a complete Apple ID credential set
        m.delitem(build_macos.config.__dict__, "KEYC", raising=False)
        m.setitem(build_macos.config.__dict__, "APID", "me@example.com")
        m.setitem(build_macos.config.__dict__, "TMID", "TEAMID")
        m.setitem(build_macos.config.__dict__, "PASS", "app-pass")
        # Skip the real ditto/notarytool/stapler calls
        m.setattr("pydeployment.build.run_command", fake_run)
        assert build_macos._notarize_app(d) == 0
    # The submit command must use the Apple ID credential flags
    assert any(
        "--apple-id" in cmd and "--team-id" in cmd and "--password" in cmd
        for cmd in commands
    )
    # The stapler step must finish the notarization
    assert any("staple" in cmd for cmd in commands)


@mark.order(6)
@macos
def test_build_macos_notarize_app_prefers_keychain_profile(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_notarize_app` prefers the keychain profile when both
    credential sets are configured.

    With `KEYC` set alongside a complete Apple ID set, the submit
    command must use `--keychain-profile` and must not contain
    `--apple-id`, followed by the stapler step.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A directory standing in for the .app bundle
    d, _ = tmp_file(dir_="test", path="test")
    # Record the commands the stub receives
    commands = []
    def fake_run(cmd: list[str], **kwargs: object) -> Iterator[str]:
        # Record the command without executing it
        commands.append(cmd)
        return iter(())
    with monkeypatch.context() as m:
        # Configure both a keychain profile and the full Apple ID set
        m.setitem(build_macos.config.__dict__, "KEYC", "my-profile")
        m.setitem(build_macos.config.__dict__, "APID", "me@example.com")
        m.setitem(build_macos.config.__dict__, "TMID", "TEAMID")
        m.setitem(build_macos.config.__dict__, "PASS", "app-pass")
        # Skip the real ditto/notarytool/stapler calls
        m.setattr("pydeployment.build.run_command", fake_run)
        assert build_macos._notarize_app(d) == 0
    # The keychain profile must win over the Apple ID credentials
    assert any(
        "--keychain-profile" in cmd and "my-profile" in cmd
        for cmd in commands
    )
    assert not any("--apple-id" in cmd for cmd in commands)
    # The stapler step must finish the notarization
    assert any("staple" in cmd for cmd in commands)


@mark.order(6)
@macos
def test_build_macos_notarize_app_partial_apple_id(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_notarize_app` fails when the Apple ID set is
    incomplete.

    With `APID` and `TMID` set but `PASS` missing and no keychain
    profile, the method must return `1` after the zip step and must
    not reach the submit or stapler steps.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A directory standing in for the .app bundle
    d, _ = tmp_file(dir_="test", path="test")
    # Record the commands the stub receives
    commands = []
    def fake_run(cmd: list[str], **kwargs: object) -> Iterator[str]:
        # Record the command without executing it
        commands.append(cmd)
        return iter(())
    with monkeypatch.context() as m:
        # Configure two of the three Apple ID credentials and no profile
        m.delitem(build_macos.config.__dict__, "KEYC", raising=False)
        m.delitem(build_macos.config.__dict__, "PASS", raising=False)
        m.setitem(build_macos.config.__dict__, "APID", "me@example.com")
        m.setitem(build_macos.config.__dict__, "TMID", "TEAMID")
        # Skip the real ditto/notarytool/stapler calls
        m.setattr("pydeployment.build.run_command", fake_run)
        assert build_macos._notarize_app(d) == 1
    # Only the zip step may have run before the incomplete set fails
    assert len(commands) == 1
    assert commands[0][0] == "/usr/bin/ditto"


@mark.order(6)
@macos
def test_build_macos_notarize_app_failure(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that a failing notarytool submission is not reported as
    notarized.

    The command runner is replaced with a stub that lets the `ditto`
    zip step succeed and then raises `CalledProcessError` on the
    submit call, as the module-level `run_command` does when
    `notarytool` exits non-zero. `_notarize_app` must propagate that
    error and must not run the stapler step.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A directory standing in for the .app bundle
    d, _ = tmp_file(dir_="test", path="test")
    # Record the commands the stub receives
    commands = []
    def fake_run(
        cmd: list[str],
        method: object = None,
        **kwargs: object
    ) -> str:
        # Fail the submit step while allowing the zip step
        commands.append(cmd)
        if "notarytool" in cmd:
            raise CalledProcessError(1, cmd)
        return ""
    with monkeypatch.context() as m:
        # Configure a stored keychain profile so submission is attempted
        m.setitem(build_macos.config.__dict__, "KEYC", "my-profile")
        # Skip the real ditto/notarytool/stapler calls
        m.setattr("pydeployment.build.run_command", fake_run)
        with raises(CalledProcessError):
            build_macos._notarize_app(d)
    # The submission must have been attempted, but stapling must not run
    assert any("notarytool" in cmd for cmd in commands)
    assert not any("stapler" in cmd for cmd in commands)


@mark.order(6)
@macos
def test_build_macos_build_dmg(
    build_macos: BuildMacos,
    tmp_file: TmpFile
) -> None:
    """
    Checks that a disk image is produced.

    With the `build` directory created, the DMG returned by
    `_build_dmg` for a temporary directory must exist.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    # Create build directory for this test
    mkdir("build")
    d, _ = tmp_file(dir_="test", path="test")
    dmg = build_macos._build_dmg(d)
    assert exists(dmg)


@mark.order(6)
@macos
def test_build_macos_build_dmg_failure(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that a failing hdiutil run is not reported as a disk image.

    The command runner is replaced with a stub raising
    `CalledProcessError`, as the module-level `run_command` does when
    `hdiutil create` exits non-zero; `_build_dmg` must propagate the
    error instead of returning the expected package filename.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The DMG is staged in the `build` directory
    mkdir("build")
    d, _ = tmp_file(dir_="test", path="test")
    def fail_run(
        cmd: list[str],
        method: object = None,
        **kwargs: object
    ) -> str:
        # Stand in for a non-zero hdiutil exit
        raise CalledProcessError(1, cmd)
    with monkeypatch.context() as m:
        # Skip the real hdiutil run with a failing stub
        m.setattr("pydeployment.build.run_command", fail_run)
        with raises(CalledProcessError):
            build_macos._build_dmg(d)


@mark.order(6)
@macos
def test_build_macos_build_dmg_detach_already_unmounted(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_build_dmg` stops retrying when the volume is already
    detached.

    `hdiutil detach` is made to raise `CalledProcessError` after the
    mounted directory has disappeared, as when the volume was ejected
    but the command still exited non-zero. The method must accept the
    successful ejection, skip the force detach, and still convert the
    image.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The DMG is staged in the `build` directory
    mkdir("build")
    # An app directory and the directory standing in for the mount point
    d, _ = tmp_file(dir_="test", path="test")
    dmgdir = tmp_file(dir_="vol")[0]
    # Record every command handed to the stub
    commands = []
    def fake_run(cmd: list[str], **kwargs: object) -> Iterator[str]:
        # Stand in for hdiutil and SetFile without running them
        commands.append(cmd)
        if cmd[:2] == ["/usr/bin/hdiutil", "attach"]:
            # Report the mount point after a tab, as hdiutil does
            return iter([f"\t{dmgdir}\n"])
        if cmd[:2] == ["/usr/bin/hdiutil", "detach"]:
            # Simulate a volume that is already gone despite the error
            rmtree(dmgdir, ignore_errors=True)
            raise CalledProcessError(1, cmd)
        return iter(())
    # Record any back-off delay that is requested
    delays = []
    with monkeypatch.context() as m:
        # Avoid real waiting when detaching
        m.setattr("pydeployment.build_macos.sleep", delays.append)
        # Skip the real hdiutil and SetFile runs
        m.setattr("pydeployment.build.run_command", fake_run)
        package = build_macos._build_dmg(d)
    # The image must still be converted after the already-gone volume
    assert package == f"{build_macos.package}.dmg"
    detaches = [cmd for cmd in commands if "detach" in cmd]
    # Only the plain detach may be attempted; no force detach or sleep
    assert len(detaches) == 1
    assert "-force" not in detaches[0]
    assert not delays


@mark.order(6)
@macos
def test_build_macos_build_dmg_detach_retries(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_build_dmg` retries a busy detach and falls back to a
    forced detach.

    The three `hdiutil detach` calls raise `CalledProcessError` while
    the mounted directory remains, so the method must wait with a
    linear back-off, issue a `-force` detach on the last attempt, then
    leave the loop and convert the image.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The DMG is staged in the `build` directory
    mkdir("build")
    # An app directory and the directory standing in for the mount point
    d, _ = tmp_file(dir_="test", path="test")
    dmgdir = tmp_file(dir_="vol")[0]
    # Record every command handed to the stub
    commands = []
    def fake_run(cmd: list[str], **kwargs: object) -> Iterator[str]:
        # Stand in for hdiutil and SetFile without running them
        commands.append(cmd)
        if cmd[:2] == ["/usr/bin/hdiutil", "attach"]:
            # Report the mount point after a tab, as hdiutil does
            return iter([f"\t{dmgdir}\n"])
        if cmd[:2] == ["/usr/bin/hdiutil", "detach"] and "-force" not in cmd:
            # Simulate a volume that stays busy for every normal try
            raise CalledProcessError(1, cmd)
        return iter(())
    # Record the back-off delays that are requested
    delays = []
    with monkeypatch.context() as m:
        # Avoid real waiting when detaching
        m.setattr("pydeployment.build_macos.sleep", delays.append)
        # Skip the real hdiutil and SetFile runs
        m.setattr("pydeployment.build.run_command", fake_run)
        package = build_macos._build_dmg(d)
    # The image must be converted after the forced detach
    assert package == f"{build_macos.package}.dmg"
    detaches = [cmd for cmd in commands if "detach" in cmd]
    # Three normal attempts plus one forced detach must have run
    assert len(detaches) == 4
    assert "-force" in detaches[-1]
    # The back-off must be linear: 3 s, then 6 s
    assert delays == [3, 6]


@mark.order(6)
@macos
def test_build_macos_make_app_from_appdir(
    build_macos: BuildMacos,
    monkeypatch: MonkeyPatch,
    tmp_file: TmpFile
) -> None:
    """
    Checks that an app directory becomes a DMG.

    `CERT` is deleted inside the monkeypatch context to skip
    notarization, and the DMG at the returned path must then exist.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build.BuildMacos
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    with monkeypatch.context() as m:
        # Delete `CERT` attribute to skip notarization step
        m.delitem(build_macos.config.__dict__, "CERT", raising=False)
        # Create build directory for this test
        mkdir("build")
        d, _ = tmp_file(dir_="test", path="test")
        package = build_macos._make_app_from_appdir(d)
        assert exists(package)


@mark.order(6)
@macos
def test_build_macos_make_app_from_appdir_notarizes(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_make_app_from_appdir` notarizes before building the
    DMG when signing credentials are complete.

    With `CERT` and `KEYC` set, the stubbed notarization step must run
    before the stubbed DMG step and the DMG name must be returned.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A directory standing in for the .app bundle
    d, _ = tmp_file(dir_="test", path="test")
    # Record the orchestration steps in order
    calls = []
    with monkeypatch.context() as m:
        # Provide a certificate and a stored keychain profile
        m.setitem(build_macos.config.__dict__, "CERT", "Developer ID")
        m.setitem(build_macos.config.__dict__, "KEYC", "my-profile")
        # Stub the notarization and disk-image steps
        m.setattr(
            build_macos,
            "_notarize_app",
            lambda appdir: calls.append("notarize") or 0
        )
        m.setattr(
            build_macos,
            "_build_dmg",
            lambda appdir: calls.append("dmg") or "app.dmg"
        )
        assert build_macos._make_app_from_appdir(d) == "app.dmg"
    # Notarization must finish before the DMG is produced
    assert calls == ["notarize", "dmg"]


@mark.order(6)
@macos
def test_build_macos_make_app_from_appdir_notarizes_apple_id(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_make_app_from_appdir` notarizes with Apple ID
    credentials when no keychain profile is configured.

    With `CERT`, `APID`, `TMID`, and `PASS` set and `KEYC` absent, the
    Apple-ID branch of the notarization guard must trigger, so the
    stubbed notarization step runs before the stubbed DMG step and the
    DMG name is returned.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A directory standing in for the .app bundle
    d, _ = tmp_file(dir_="test", path="test")
    # Record the orchestration steps in order
    calls = []
    with monkeypatch.context() as m:
        # Provide a certificate and a complete Apple ID credential set
        m.setitem(build_macos.config.__dict__, "CERT", "Developer ID")
        m.delitem(build_macos.config.__dict__, "KEYC", raising=False)
        m.setitem(build_macos.config.__dict__, "APID", "me@example.com")
        m.setitem(build_macos.config.__dict__, "TMID", "TEAMID")
        m.setitem(build_macos.config.__dict__, "PASS", "app-pass")
        # Stub the notarization and disk-image steps
        m.setattr(
            build_macos,
            "_notarize_app",
            lambda appdir: calls.append("notarize") or 0
        )
        m.setattr(
            build_macos,
            "_build_dmg",
            lambda appdir: calls.append("dmg") or "app.dmg"
        )
        assert build_macos._make_app_from_appdir(d) == "app.dmg"
    # Notarization must finish before the DMG is produced
    assert calls == ["notarize", "dmg"]


@mark.order(6)
@macos
def test_build_macos_make_app_from_appdir_cert_without_credentials(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `_make_app_from_appdir` skips notarization when the
    notarization credentials are incomplete.

    With `CERT` set but neither a keychain profile nor a complete Apple
    ID set, the stubbed notarization step must not run and only the
    DMG step must be called.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A directory standing in for the .app bundle
    d, _ = tmp_file(dir_="test", path="test")
    # Record the orchestration steps that run
    calls = []
    with monkeypatch.context() as m:
        # A certificate alone is not enough to notarize
        m.setitem(build_macos.config.__dict__, "CERT", "Developer ID")
        for key in ("KEYC", "APID", "TMID", "PASS"):
            m.delitem(build_macos.config.__dict__, key, raising=False)
        # Stub the notarization and disk-image steps
        m.setattr(
            build_macos,
            "_notarize_app",
            lambda appdir: calls.append("notarize") or 0
        )
        m.setattr(
            build_macos,
            "_build_dmg",
            lambda appdir: calls.append("dmg") or "app.dmg"
        )
        assert build_macos._make_app_from_appdir(d) == "app.dmg"
    # Notarization must be skipped and only the DMG produced
    assert calls == ["dmg"]


@mark.order(6)
@macos
def test_build_macos_make_app_from_appdir_notarize_failure(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks how `_make_app_from_appdir` reacts to a failed notarization.

    With `CERT` and `KEYC` set and `_notarize_app` stubbed to return
    `1`, `_make_app_from_appdir` must return `1` and must not reach
    the DMG step.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A directory standing in for the .app bundle
    d, _ = tmp_file(dir_="test", path="test")
    # Record the orchestration steps in order
    calls = []
    with monkeypatch.context() as m:
        # Provide a certificate and a stored keychain profile
        m.setitem(build_macos.config.__dict__, "CERT", "Developer ID")
        m.setitem(build_macos.config.__dict__, "KEYC", "my-profile")
        # Stub notarization to fail and record the DMG step
        m.setattr(
            build_macos,
            "_notarize_app",
            lambda appdir: calls.append("notarize") or 1
        )
        m.setattr(
            build_macos,
            "_build_dmg",
            lambda appdir: calls.append("dmg") or "app.dmg"
        )
        assert build_macos._make_app_from_appdir(d) == 1
    # A failed notarization must stop the build before the DMG step
    assert calls == ["notarize"]


@mark.order(6)
@macos
def test_build_macos_sub(tmp_file: TmpFile) -> None:
    """
    Checks that `_sub` rewrites the value in a file.

    A temporary text file is read before and after
    `BuildMacos._sub("[...]", "test", path)`, and the contents must
    differ. The nested `contents` helper reads a file's text.

    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    _, path = tmp_file(path="test.txt")
    def contents(p: str) -> str:
        """
        Given a filename, return the contents of the file as a string

        :param p: Filename
        :type p: str
        :return: Contents
        :rtype: str
        """
        with open(p, "r") as f:
            c = f.read()
        return c
    before = contents(path)
    BuildMacos._sub("[(]", "test", path)
    after = contents(path)
    assert before != after


@mark.order(6)
@macos
def test_build_macos_sub_stops_at_value_end(tmp_file: TmpFile) -> None:
    """
    Checks that `_sub` stops rewriting at the end of the value.

    When two assignments share one line, as in a hand-edited spec
    file, rewriting `version=` must replace only its own value and
    leave `bundle_identifier=` intact.

    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    _, path = tmp_file(path="spec.txt")
    # Two assignments on a single line
    with open(path, "w", encoding="utf-8") as f:
        f.write("BUNDLE(exe, version=None, bundle_identifier=None)\n")
    BuildMacos._sub("version=", "1.2.3", path)
    with open(path, encoding="utf-8") as f:
        contents = f.read()
    # Only the version value may have been replaced
    assert contents == (
        "BUNDLE(exe, version='1.2.3', bundle_identifier=None)\n"
    )


@mark.order(6)
@macos
def test_build_macos_sub_skips_unchanged_file(tmp_file: TmpFile) -> None:
    """
    Checks that `_sub` leaves a file untouched when the value already
    matches.

    The file already carries `version='1.2.3'`; substituting the same
    value must return `0` and leave the contents unchanged.

    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    _, path = tmp_file(path="spec.txt")
    # A spec whose version already equals the replacement value
    with open(path, "w", encoding="utf-8") as f:
        f.write("BUNDLE(exe, version='1.2.3')\n")
    # The same raw value must produce the identical spec text, so the
    # file is not rewritten
    assert BuildMacos._sub("version=", "1.2.3", path) == 0
    with open(path, encoding="utf-8") as f:
        contents = f.read()
    # The contents must be exactly what was written
    assert contents == "BUNDLE(exe, version='1.2.3')\n"


@mark.order(6)
@macos
def test_build_macos_make_app_spec_mode(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks the spec-mode branch of `make_app`.

    With `MODE` set to `SPEC`, `make_app` must copy the target spec,
    rewrite its values, run PyInstaller on the copy and package the
    resulting `.app`. The command runner and the packaging step are
    stubbed so the spec rewrite can be verified without a real build.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Create the spec target with values `_sub` can rewrite
    _, spec = tmp_file(dir_="src", path="app.spec")
    with open(spec, "w", encoding="utf-8") as f:
        f.write("BUNDLE(exe, version=None, bundle_identifier=None)\n")
    # Directories the build and packaging steps rely on
    mkdir("build")
    mkdir("dist")
    mkdir(join("dist", "App.app"))
    # Record PyInstaller commands and the packaged app directory
    commands = []
    packaged = []
    def fake_run(cmd: list[str], **kwargs: object) -> Iterator[str]:
        # Record the command without executing it
        commands.append(cmd)
        return iter(())
    def fake_package(appdir: str) -> str:
        # Record the app directory and report a DMG name
        packaged.append(appdir)
        return "app.dmg"
    with monkeypatch.context() as m:
        # Select spec mode against the temporary spec file
        m.setitem(build_macos.config.__dict__, "MODE", "SPEC")
        m.setitem(build_macos.config.__dict__, "TARGET", spec)
        m.setitem(build_macos.config.__dict__, "ID", "com.example.app")
        m.setitem(build_macos.config.__dict__, "VERSION", "1.2.3")
        # Skip the real PyInstaller run and the DMG/notarization step
        m.setattr("pydeployment.build.run_command", fake_run)
        m.setattr(build_macos, "_make_app_from_appdir", fake_package)
        assert build_macos.make_app() == "app.dmg"
    # PyInstaller must have been handed the rewritten `~.spec` copy
    assert len(commands) == 1
    assert any(arg.endswith("~.spec") for arg in commands[0])
    # The rewritten copy must have been moved into `build`
    assert exists(join("build", "app~.spec"))
    # The rewritten copy must carry the configured values
    with open(join("build", "app~.spec"), encoding="utf-8") as f:
        contents = f.read()
    assert "version='1.2.3'" in contents
    assert "bundle_identifier='com.example.app'" in contents
    # The .app directory from `dist` must have been packaged
    assert packaged == [join("dist", "App.app")]


@mark.order(6)
@macos
def test_build_macos_make_app_spec_mode_codesign(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that spec-mode `make_app` rewrites the signing values.

    With `MODE` set to `SPEC` and `CERT` configured, the copied spec
    file must receive the certificate in `codesign_identity` and the
    entitlements path in `entitlements_file`, alongside the version and
    bundle identifier.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Create the spec target with all values `_sub` can rewrite
    _, spec = tmp_file(dir_="src", path="app.spec")
    with open(spec, "w", encoding="utf-8") as f:
        f.write(
            "BUNDLE(\n    exe,\n    version=None,\n"
            "    codesign_identity=None,\n    entitlements_file=None,\n"
            "    bundle_identifier=None,\n)\n"
        )
    # Directories the build and packaging steps rely on
    mkdir("build")
    mkdir("dist")
    mkdir(join("dist", "App.app"))
    # Record PyInstaller commands and the packaged app directory
    commands = []
    packaged = []
    def fake_run(cmd: list[str], **kwargs: object) -> Iterator[str]:
        # Record the command without executing it
        commands.append(cmd)
        return iter(())
    def fake_package(appdir: str) -> str:
        # Record the app directory and report a DMG name
        packaged.append(appdir)
        return "app.dmg"
    with monkeypatch.context() as m:
        # Select spec mode against the temporary spec file
        m.setitem(build_macos.config.__dict__, "MODE", "SPEC")
        m.setitem(build_macos.config.__dict__, "TARGET", spec)
        m.setitem(build_macos.config.__dict__, "ID", "com.example.app")
        m.setitem(build_macos.config.__dict__, "VERSION", "1.2.3")
        m.setitem(build_macos.config.__dict__, "CERT", "Developer ID")
        m.setitem(build_macos.config.__dict__, "ENTI", "/path/entitlements.plist")
        # Skip the real PyInstaller run and the DMG/notarization step
        m.setattr("pydeployment.build.run_command", fake_run)
        m.setattr(build_macos, "_make_app_from_appdir", fake_package)
        assert build_macos.make_app() == "app.dmg"
    # PyInstaller must have been handed the rewritten `~.spec` copy
    assert len(commands) == 1
    assert any(arg.endswith("~.spec") for arg in commands[0])
    # The rewritten copy must carry the signing and identity values
    with open(join("build", "app~.spec"), encoding="utf-8") as f:
        contents = f.read()
    assert "version='1.2.3'" in contents
    assert "codesign_identity='Developer ID'" in contents
    assert "entitlements_file='/path/entitlements.plist'" in contents
    assert "bundle_identifier='com.example.app'" in contents
    # The .app directory from `dist` must have been packaged
    assert packaged == [join("dist", "App.app")]


@mark.order(6)
@macos
def test_build_macos_make_app_spec_mode_symlink_refused(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that spec-mode `make_app` refuses a symlinked spec copy.

    When a symlink already sits at the rewritten `<name>~.spec` path,
    `make_app` must return `1` before copying, so the original spec
    cannot be overwritten through the link, and PyInstaller must not
    run. The link must still point at the spec and the spec contents
    must be unchanged afterward.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Create the spec target and a pre-existing symlink at the copy path
    src, spec = tmp_file(dir_="src", path="app.spec")
    with open(spec, "w", encoding="utf-8") as f:
        f.write("BUNDLE(exe, version=None)\n")
    build_spec = join(src, "app~.spec")
    symlink(spec, build_spec)
    # Record PyInstaller commands the stub receives
    commands = []
    def fake_run(cmd: list[str], **kwargs: object) -> Iterator[str]:
        # Record the command without executing it
        commands.append(cmd)
        return iter(())
    with monkeypatch.context() as m:
        # Select spec mode against the temporary spec file
        m.setitem(build_macos.config.__dict__, "MODE", "SPEC")
        m.setitem(build_macos.config.__dict__, "TARGET", spec)
        # Skip the real PyInstaller run
        m.setattr("pydeployment.build.run_command", fake_run)
        assert build_macos.make_app() == 1
    # PyInstaller must not have been reached
    assert not commands
    # The link must still point at the spec, whose contents are untouched
    assert islink(build_spec)
    with open(spec, encoding="utf-8") as f:
        assert f.read() == "BUNDLE(exe, version=None)\n"


@mark.order(6)
@macos
def test_build_macos_make_app_spec_mode_symlinked_build(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that spec-mode `make_app` refuses a symlinked `build`
    directory.

    A real directory outside the build tree is linked to as `build`
    and the spec target has values `_sub` can rewrite. After
    PyInstaller runs on the rewritten copy, `make_app` must return `1`
    and leave the copy beside the source instead of moving it through
    the link.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A real directory outside the build tree that `build` links to
    target = tmp_file(dir_="real", path="artifact.txt")[0]
    symlink(target, "build")
    # Create the spec target with values `_sub` can rewrite
    src, spec = tmp_file(dir_="src", path="app.spec")
    with open(spec, "w", encoding="utf-8") as f:
        f.write("BUNDLE(exe, version=None, bundle_identifier=None)\n")
    # Record PyInstaller commands the stub receives
    commands = []
    def fake_run(cmd: list[str], **kwargs: object) -> Iterator[str]:
        # Record the command without executing it
        commands.append(cmd)
        return iter(())
    with monkeypatch.context() as m:
        # Select spec mode against the temporary spec file
        m.setitem(build_macos.config.__dict__, "MODE", "SPEC")
        m.setitem(build_macos.config.__dict__, "TARGET", spec)
        m.setitem(build_macos.config.__dict__, "ID", "com.example.app")
        m.setitem(build_macos.config.__dict__, "VERSION", "1.2.3")
        # Skip the real PyInstaller run
        m.setattr("pydeployment.build.run_command", fake_run)
        assert build_macos.make_app() == 1
    # PyInstaller must have been handed the rewritten `~.spec` copy
    assert len(commands) == 1
    # The rewritten copy must stay beside the source and never reach
    # the link target
    assert exists(join(src, "app~.spec"))
    assert not exists(join(target, "app~.spec"))


@mark.order(6)
@macos
def test_build_macos_make_app_pyinstaller_failure(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that spec-mode `make_app` stops when `run_pyinstaller` fails.

    With `MODE` set to `SPEC` and `run_pyinstaller` stubbed to return
    `1`, `make_app` must return `1` and leave the rewritten `~.spec`
    copy beside the source instead of moving it into `build` or
    packaging the pre-existing `dist` contents.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The `build` directory would receive the rewritten spec
    mkdir("build")
    # A pre-existing dist directory must not be packaged
    mkdir("dist")
    mkdir(join("dist", "App.app"))
    # Create the spec target with values `_sub` can rewrite
    src, spec = tmp_file(dir_="src", path="app.spec")
    with open(spec, "w", encoding="utf-8") as f:
        f.write("BUNDLE(exe, version=None, bundle_identifier=None)\n")
    # Record any packaging attempt
    calls = []
    with monkeypatch.context() as m:
        # Select spec mode against the temporary spec file
        m.setitem(build_macos.config.__dict__, "MODE", "SPEC")
        m.setitem(build_macos.config.__dict__, "TARGET", spec)
        m.setitem(build_macos.config.__dict__, "ID", "com.example.app")
        m.setitem(build_macos.config.__dict__, "VERSION", "1.2.3")
        # Stand in for a PyInstaller run that was never started
        m.setattr(
            "pydeployment.build.Build.run_pyinstaller",
            lambda self, target: 1
        )
        # Record packaging in case the failure is swallowed
        m.setattr(
            build_macos,
            "_make_app_from_appdir",
            lambda appdir: calls.append(appdir) or "app.dmg"
        )
        assert build_macos.make_app() == 1
    # Packaging must not run after PyInstaller was skipped
    assert not calls
    # The rewritten copy must stay beside the source and never reach `build`
    assert exists(join(src, "app~.spec"))
    assert not exists(join("build", "app~.spec"))


@mark.order(6)
@macos
def test_build_macos_make_app_onefile_error(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `make_app` rejects a one-file PyInstaller bundle.

    A plain file is placed in `dist` while PyInstaller is stubbed by
    replacing the module-level command runner, so `make_app` must detect
    that no `.app` directory was produced and return `1`.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # The `build` directory receives the copied spec file
    mkdir("build")
    # A one-file file stands in for a broken bundle layout
    tmp_file(dir_="dist", path="app")
    # A spec target avoids depending on a Python target's generated spec
    _, spec = tmp_file(dir_="src", path="app.spec")
    def fake_run(cmd: list[str], **kwargs: object) -> Iterator[str]:
        # Skip the real PyInstaller run by yielding no output
        return iter(())
    with monkeypatch.context() as m:
        # Use a spec target so the spec-copy branch is exercised
        m.setitem(build_macos.config.__dict__, "MODE", "SPEC")
        m.setitem(build_macos.config.__dict__, "TARGET", spec)
        # Skip the real PyInstaller run
        m.setattr("pydeployment.build.run_command", fake_run)
        assert build_macos.make_app() == 1


@mark.order(6)
@macos
def test_build_macos_make_app_py_mode_adds_signing_args(
    build_macos: BuildMacos,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that script-mode `make_app` injects signing options.

    With `MODE` set to `PY` and `CERT` configured, `make_app` must add
    `--codesign-identity`, `--osx-entitlements-file`, and
    `--osx-bundle-identifier` to `PYI_ARGS` before packaging.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # Create the app bundle that packaging would consume
    mkdir("dist")
    mkdir(join("dist", "App.app"))
    with monkeypatch.context() as m:
        # Configure a certificate and bundle identifier
        m.setitem(build_macos.config.__dict__, "MODE", "PY")
        m.setitem(build_macos.config.__dict__, "CERT", "Developer ID")
        m.setitem(build_macos.config.__dict__, "ID", "com.example.app")
        # Skip the real PyInstaller run and the DMG/notarization step
        m.setattr(
            "pydeployment.build.Build.run_pyinstaller",
            lambda self, target: 0
        )
        m.setattr(
            build_macos,
            "_make_app_from_appdir",
            lambda appdir: "app.dmg"
        )
        assert build_macos.make_app() == "app.dmg"
        # The signing, entitlements and identifier arguments must be present
        args = build_macos.config.PYI_ARGS
        assert "--codesign-identity" in args
        assert build_macos.config.CERT in args
        assert "--osx-entitlements-file" in args
        assert build_macos.config.ENTI in args
        assert "--osx-bundle-identifier" in args
        assert "com.example.app" in args


@mark.order(6)
@macos
def test_build_macos_make_app_py_mode_pyinstaller_failure(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that script-mode `make_app` stops when `run_pyinstaller`
    fails.

    With `MODE` set to `PY` and `run_pyinstaller` stubbed to return
    `1`, `make_app` must return `1` without packaging the pre-existing
    `.app` directory in `dist`.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    """
    # A pre-existing app bundle in dist must not be packaged
    mkdir("dist")
    mkdir(join("dist", "App.app"))
    # Record any packaging attempt
    calls = []
    with monkeypatch.context() as m:
        # Select script mode and skip the signing options
        m.setitem(build_macos.config.__dict__, "MODE", "PY")
        # Stand in for a PyInstaller run that was never started
        m.setattr(
            "pydeployment.build.Build.run_pyinstaller",
            lambda self, target: 1
        )
        # Record packaging in case the failure is swallowed
        m.setattr(
            build_macos,
            "_make_app_from_appdir",
            lambda appdir: calls.append(appdir) or "app.dmg"
        )
        assert build_macos.make_app() == 1
    # Packaging must not run after PyInstaller was skipped
    assert not calls


@mark.order(6)
@macos
def test_build_macos_make_app(build_macos: BuildMacos) -> None:
    """
    Runs the DMG build end to end.

    After the virtual environment is created, the package reported by
    `make_app` must exist.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build.BuildMacos
    """
    build_macos._set_up_venv()
    package = build_macos.make_app()
    assert exists(package)


@mark.order(6)
@macos
def test_build_macos_make_arc_from_appdir(
    build_macos: BuildMacos,
    tmp_file: TmpFile
) -> None:
    """
    Checks that an app directory becomes an archive.

    The `.tar.xz` file at the returned package path must exist.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    d, _ = tmp_file(dir_="test", path="test")
    package = build_macos._make_arc_from_appdir(d)
    assert exists(package)


@mark.order(6)
@macos
def test_build_macos_make_arc_from_appdir_license(
    build_macos: BuildMacos,
    tmp_file: TmpFile
) -> None:
    """
    Checks that a configured license file is copied into the archive.

    With `LICENSE` set, `_make_arc_from_appdir` must copy the file into
    the application directory before archiving.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    """
    d, _ = tmp_file(dir_="test", path="test")
    # Supply a license file for the archive to pick up
    _, license_ = tmp_file(dir_="lic", path="LICENSE")
    build_macos.config.LICENSE = license_
    package = build_macos._make_arc_from_appdir(d)
    assert exists(package)
    assert exists(join(d, "LICENSE"))


@mark.order(6)
@macos
def test_build_macos_make_arc(build_macos: BuildMacos) -> None:
    """
    Runs the archive build end to end.

    After the virtual environment is created, the archive reported by
    `make_arc` must exist.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build.BuildMacos
    """
    build_macos._set_up_venv()
    package = build_macos.make_arc()
    assert exists(package)


@mark.order(6)
@macos
def test_build_macos_make_arc_pyinstaller_failure(
    build_macos: BuildMacos,
    tmp_file: TmpFile,
    monkeypatch: MonkeyPatch
) -> None:
    """
    Checks that `make_arc` stops when `run_pyinstaller` fails.

    A file is placed in `dist` while `run_pyinstaller` is stubbed to
    return `1`; `make_arc` must return `1` without archiving the
    pre-existing `dist` contents.

    :param build_macos: Instance of BuildMacos
    :type build_macos: pydeployment.build_macos.BuildMacos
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
            build_macos,
            "_make_arc_from_appdir",
            lambda appdir: calls.append(appdir) or "app.tar.xz"
        )
        assert build_macos.make_arc() == 1
    # Packaging must not run after PyInstaller was skipped
    assert not calls
