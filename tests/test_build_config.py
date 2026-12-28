from os import environ

from pytest import mark
from _pytest.monkeypatch import MonkeyPatch

from pydeployment.build_config import BuildConfig

from . import TmpFile


@mark.order(3)
def test_build_config(build_config: BuildConfig) -> None:
    """
    Checks that the constructor records the host operating system.

    `build_config.system` must be one of the systems PyDeployment
    supports.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    """
    assert build_config.system in ("Linux", "Darwin", "Windows")


@mark.order(3)
@mark.parametrize(
    "key,dict_,result",
    (
        ("key", {"key": True}, True),
        ("key", {"key": None}, False),
        ("key", {}, False)
    )
)
def test_build_config_is_set(
        key: str,
        dict_: dict[str, str | list[str]],
        result: bool
    ) -> None:
    """
    Checks `is_set` for present, empty and missing keys.

    It must return `True` only when the key exists in the dictionary
    with a truthy value, and `False` for a `None` value or a key that
    is not present.

    :param key: Key
    :type key: str
    :param dict_: Dictionary
    :type dict_: dict[str, str | list[str]]
    :param result: Expected result
    :type result: bool
    """
    assert BuildConfig._is_set(key, dict_) is result


@mark.order(3)
def test_build_config_get_config_from_env() -> None:
    """
    Checks that `_get_config_from_env` reads the environment file.

    When `ENV_FILE` is set the returned dictionary must not be empty,
    and when it is unset the result must be an empty dictionary.
    """
    config = BuildConfig._get_config_from_env()
    if "ENV_FILE" in environ.keys():
        assert config != {}
    else:
        assert config == {}


@mark.order(3)
def test_build_config_get_config_from_argv(build_config: BuildConfig) -> None:
    """
    Checks that `_get_config_from_argv` parses the current process
    arguments.

    Ignoring the target, the only non-empty value must be the default
    `LOG` level of `INFO`.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    """
    config = build_config._get_config_from_argv()
    config = {k: v for k, v in config.items() if v and k != "TARGET"}
    assert config == {"LOG": "INFO"}


@mark.order(3)
@mark.parametrize(
    "target,code",
    (
        ("tmp.py", 0),
        (None, 1)
    )
)
def test_build_config_validate_target(
        build_config: BuildConfig,
        tmp_file: TmpFile,
        target: str,
        code: int
    ) -> None:
    """
    Checks that `_validate_target` detects missing targets.

    It must return `0` when `TARGET` points to an existing temporary
    file and `1` when no target is configured.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param tmp_file: Temporary file function
    :type tmp_file: TmpFile
    :param target: Target filename
    :type target: str
    :param code: Return code
    :type code: int
    """
    if target:
        _, p = tmp_file(path=target)
        config = {"TARGET": [p]}
    else:
        config = {}
    assert build_config._validate_target(config) == code


@mark.order(3)
@mark.parametrize(
    "target,output",
    (
            (["a", "b", "c"], ("a", ["b", "c"])),
            (["a"], ("a", []))
    )
)
def test_build_config_handle_target(
        target: list[str],
        output: tuple[str, list[str]]
    ) -> None:
    """
    Checks that `_handle_target` splits the target from the PyInstaller
    arguments.

    `TARGET` must be reduced to its first element and the remaining
    elements must be prepended to `PYI_ARGS`, both for a single target
    and for several targets.

    :param target: List of targets
    :type target: list[str]
    :param output: Expected output
    :type output: tuple[str, list[str]]
    """
    input_cfg = {"TARGET": target, "PYI_ARGS": []}
    output_cfg = {"TARGET": output[0], "PYI_ARGS": output[1]}
    assert BuildConfig._handle_target(input_cfg) == 0
    assert input_cfg == output_cfg


@mark.order(3)
@mark.parametrize(
    "target,mode",
    (
        ("test.spec", "SPEC"),
        ("test.py", "PY")
    )
)
def test_build_config_handle_defaults(
        target: str,
        mode: str
    ) -> None:
    """
    Checks that `_handle_defaults` derives values from the target name.

    `MODE` must become `SPEC` for a `.spec` target and `PY` for a `.py`
    target, and `FILENAME`, `ID` and `OUTDIR` must be filled in from
    the target.

    :param target: Target filename
    :type target: str
    :param mode: Build mode
    :type mode: str
    """
    input_ = {"TARGET": target, "AUTHOR": target}
    output = {
        **input_, "MODE": mode, "FILENAME": "test", "ID": "id.not.found.test",
        "OUTDIR": "dist", "APPNAME": "test", "PUBLISHER": target
    }
    assert BuildConfig._handle_defaults(input_) == 0
    assert input_ == output


@mark.order(3)
@mark.parametrize(
    "attr,val,syst",
    (
        ("LOG", "INFO", None),
        ("NO_CONFIRM", False, None),
        ("NO_CLEAN", False, None),
        ("ARCHIVE", False, None),
        ("FILENAME", "", None),
        ("APPNAME", "", None),
        ("ID", "id.not.found.", None),
        ("VERSION", None, None),
        ("AUTHOR", None, None),
        ("PUBLISHER", None, None),
        ("DESCRIPTION", None, None),
        ("PYI_VERSION", None, None),
        ("ICON", None, None),
        ("LICENSE", None, None),
        ("OUTDIR", "dist", None),
        ("REQUIREMENTS", None, None),
        ("VENV", None, None),
        ("APPDATA", None, "Linux"),
        ("APPIMAGETOOL", None, "Linux"),
        ("ENTI", None, "Darwin"),
        ("CERT", None, "Darwin"),
        ("KEYC", None, "Darwin"),
        ("APID", None, "Darwin"),
        ("TMID", None, "Darwin"),
        ("PASS", None, "Darwin"),
        ("NSIS", None, "Windows"),
        ("MAKENSIS", None, "Windows"),
        ("PYI_ARGS", [], None),
        ("MODE", "PY", None)
    )
)
def test_build_config_get_config(
        build_config: BuildConfig,
        monkeypatch: MonkeyPatch,
        attr: str,
        val: str | bool | list,
        syst: str | None
    ) -> None:
    """
    Checks that `get_config` returns the expected value for each
    configuration attribute.

    For every option, including the platform-specific ones, the
    returned namespace must give `attr` the expected default or
    configured value for the given system, with the environment file
    and command line neutralized through `monkeypatch`.

    :param build_config: Instance of BuildConfig for the system OS
    :type build_config: pydeployment.build_config.BuildConfig
    :param monkeypatch: Monkeypatch fixture
    :type monkeypatch: _pytest.monkeypatch.MonkeyPatch
    :param attr: Attribute
    :type attr: str
    :param val: Attribute value
    :type val: str | bool | list
    :param syst: System OS
    :type syst: str | None
    """
    with monkeypatch.context() as m:
        m.delitem(environ, "ENV_FILE", raising=False)
        # Neutralize pydeployment.build_config.argv
        m.setattr("pydeployment.build_config.argv", ["pydeploy", "tmp.py"])
        ns = build_config.get_config(skip_validation=True)
        if not syst or build_config.system == syst:
            assert getattr(ns, attr) == val or val in getattr(ns, attr)
