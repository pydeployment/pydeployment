from glob import glob
from os import mkdir
from os.path import exists, join
from platform import system

from pytest import mark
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


@mark.order(6)
@macos
@mark.skipif(not exists(".env"), reason="Notarization info not found.")
def test_build_macos_notarize_app(
        build_macos: BuildMacos,
        build_config: BuildConfig,
        tmp_file: TmpFile
    ) -> None:
    """
    Checks notarization of a signed app bundle.

    Skipped unless a `.env` with notarization credentials is present.
    The test signs and builds the app, then requires `_notarize_app` to
    return `0`.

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
def test_build_macos_sub(
        tmp_file: TmpFile
    ) -> None:
    """
    Checks that `_sub` rewrites the value in a file.

    A temporary text file is read before and after
    `BuildMacos._sub("[...]", "'test'", path)`, and the contents must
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
            f.close()
        return c
    before = contents(path)
    BuildMacos._sub("[(]", "'test'", path)
    after = contents(path)
    assert before != after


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
