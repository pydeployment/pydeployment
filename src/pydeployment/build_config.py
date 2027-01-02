from argparse import ArgumentError, Namespace
from os import environ
from os.path import basename, exists, isfile
from sys import argv

from dotenv import dotenv_values

from .arg_parser import ArgParser
from .logger import logger

# Values executed, or that become part of what the produced package
# executes. `RUNTIME_FILE` is not run during the build but becomes the
# runtime header of the finished `.AppImage`; `NSIS` is a script that
# decides what the installer executes; `REQUIREMENTS` can name URLs and
# VCS sources, so pip runs code from it; `TARGET` is executed as Python
# by PyInstaller when it is a `.spec` file
_IMPLICIT_ENV_EXEC_KEYS = (
    "VENV", "APPIMAGETOOL", "MAKENSIS", "NSIS", "REQUIREMENTS",
    "RUNTIME_FILE", "Exec", "TryExec", "TARGET"
)
# Dropped from an implicit `.env` for reasons other than running a
# binary: `ENTI` is an entitlements plist handed to `codesign`, so it
# grants the signed bundle capabilities the user never asked for; `ID`
# names the desktop file and the bundle identifier; `OUTDIR` chooses
# where the finished package is written; `NO_CONFIRM` suppresses the
# prompts guarding the destructive steps; `LOG` is dropped as well:
# `WARNING` or `ERROR` makes `Build.run` skip the "Confirm build"
# prompt, the same guard `NO_CONFIRM` protects; `ICON`, `LICENSE` and
# `APPDATA` are plain data copied into the package and stay allowed
_IMPLICIT_ENV_CONTROL_KEYS = (
    "ENTI", "ID", "LOG", "NO_CONFIRM", "OUTDIR"
)


class BuildConfig:
    """
    Collects the complete build configuration for a single run.

    Values are read from the environment file and from the command
    line, merged so that explicit command-line values take precedence,
    checked so that every requested target file exists, and split into
    the target and trailing PyInstaller arguments. Then, the values are
    completed with derived defaults such as `MODE`, `FILENAME`, `ID`,
    and `OUTDIR`. `system` is remembered so that `ArgParser` only
    registers the options valid on that platform.

    :param system: Name of system OS (`Linux`, `Darwin`, or `Windows`)
    :type system: str
    """
    def __init__(self, system: str) -> None:
        """
        Stores the shared package logger and the operating-system name
        reported by `platform.system`.

        The system name is later handed to `ArgParser` from
        `_get_config_from_argv`, so only the command-line options that
        make sense on the current platform are accepted.

        :param system: Name of system OS (`Linux`, `Darwin`, or
            `Windows`)
        :type system: str
        """
        self.logger = logger
        self.system = system

    @staticmethod
    def _is_set(key: str, dict_: dict) -> bool:
        """
        Check if a key `key` in the dictionary `dict_` exists and is
        not empty.

        :param key: Key to check
        :type key: str
        :param dict_: Dictionary in which to check the key
        :type dict_: dict
        :return: True if a value in the dictionary exists and is not
            empty
        :rtype: bool
        """
        return not (key not in dict_.keys() or not dict_[key])

    def _get_config_from_env(self) -> dict:
        """
        Loads variables from the environment file using
        `dotenv_values`.

        The file read is the path in the `ENV_FILE` environment
        variable when that variable is set, otherwise `.env` in the
        current working directory. Any `PYI_ARGS` entry is dropped,
        because PyInstaller arguments are not supported in the env file
        (the string would have to be parsed into a list). A string
        `TARGET` value is wrapped in a one-element list so the rest of
        the configuration code can always treat targets as a sequence.

        When `ENV_FILE` is unset, keys that run code or otherwise steer
        the build are also dropped from the implicit `.env` and a
        warning is logged for each. That way, an untrusted file cannot
        point the build at arbitrary binaries or hand PyInstaller its
        own target. The dropped keys are the entries of
        `_IMPLICIT_ENV_EXEC_KEYS` and `_IMPLICIT_ENV_CONTROL_KEYS`.

        :return: Filtered variables from the environment file; an empty
            dictionary when the file is missing, empty, or fully
            filtered
        :rtype: dict
        """
        if BuildConfig._is_set("ENV_FILE", dict(environ)):
            env_file = environ["ENV_FILE"]
        else:
            env_file = ".env"
        config: dict = dotenv_values(env_file)
        explicit = BuildConfig._is_set("ENV_FILE", dict(environ))
        unsafe = set(
            _IMPLICIT_ENV_EXEC_KEYS + _IMPLICIT_ENV_CONTROL_KEYS
        )
        # Boolean flags whose environment-file values must be real booleans
        booleans = ("NO_CONFIRM", "NO_CLEAN", "ARCHIVE")
        # A single pass over the keys: `PYI_ARGS` is never accepted from
        # an environment file (the platform override would turn the list
        # into a plain string), the code-steering keys are only accepted
        # from an explicit ENV_FILE, and boolean flags are coerced. All
        # three checks match the platform-prefixed forms
        # (LINUX_NO_CONFIRM, ...) via `base`
        for key in list(config):
            parts = key.split("_", 1)
            base = parts[1] if parts[0] in (
                "LINUX", "MACOS", "WINDOWS"
            ) else key
            if base == "PYI_ARGS":
                self.logger.warning(
                    f"Ignoring {key} from environment file '{env_file}'; "
                    "pass PyInstaller arguments on the command line "
                    "after '--'"
                )
                config.pop(key)
            elif base in unsafe and not explicit:
                self.logger.warning(
                    f"Ignoring {key} from implicit environment file "
                    f"'{env_file}'; set ENV_FILE explicitly or pass "
                    "this option on the command line"
                )
                config.pop(key)
            elif base in booleans:
                # `dotenv_values` returns every value as a string, so
                # "False", "0" or "no" would all be truthy in
                # `Build.run` and silently skip the confirmation
                # prompts or invert NO_CLEAN/ARCHIVE. Coerce here,
                # before the argv merge, so the rest of the code always
                # sees real booleans; prefixed keys are coerced too
                # because `override_platform_vars` later copies them
                # onto the generic names
                raw = config[key]
                if isinstance(raw, str):
                    value = raw.strip().lower()
                    config[key] = value in ("1", "true", "yes", "y")
                    if value not in (
                            "0", "false", "no", "n", "1", "true", "yes", "y"
                    ):
                        self.logger.warning(
                            f"Unrecognized boolean for {key}: {raw!r}; "
                            f"treating as {config[key]}"
                        )
        # Coerce target to a single-item list
        if (
            BuildConfig._is_set("TARGET", config) and
            type(config["TARGET"]) is str
        ):
            config["TARGET"] = [config["TARGET"]]
        return config

    def _get_config_from_argv(self) -> dict[str, str | list[str]]:
        """
        Parses `sys.argv[1:]` with an `ArgParser` built for
        `self.system`.

        Everything before a literal `--` marker is parsed as
        PyDeployment options and turned into a dictionary with `vars`;
        everything after the marker is collected verbatim into
        `PYI_ARGS` so it can be appended to the PyInstaller command
        line unchanged. `PYI_ARGS` is an empty list when no marker is
        present.

        :return: Variables from command line
        :rtype: dict[str, str | list[str]]
        """
        parser = ArgParser(self.system)
        args = argv[1:]
        try:
            index = args.index("--")
        except ValueError:
            index = len(args)
        config = vars(parser.parse_args(args[:index]))
        config["PYI_ARGS"] = args[index + 1:]
        return config

    def _validate_target(self, config: dict) -> int:
        """
        Verifies that the configuration names a target and that every
        target listed in `TARGET` exists on disk.

        A missing target, a missing file, or a target that is not a
        regular file is logged through the package logger and makes the
        method return `1`. It returns `0` when all targets are usable.

        :param config: Configuration dictionary
        :type config: dict
        :return: Return code
        :rtype: int
        """
        try:
            if not BuildConfig._is_set("TARGET", config):
                raise ArgumentError(None, "Target not set")
            targets = config["TARGET"]
            for target in targets:
                if not exists(target):
                    raise ArgumentError(
                        None, f"Target '{target}' not found"
                    )
                # `exists` is true for directories too; PyInstaller
                # needs a script or spec file, so reject anything else
                # here instead of failing partway through the build
                if not isfile(target):
                    raise ArgumentError(
                        None, f"Target '{target}' is not a file"
                    )
        except ArgumentError as e:
            self.logger.error(e)
            return 1
        return 0

    @staticmethod
    def _handle_target(config: dict) -> int:
        """
        Normalizes the `TARGET` list so that
        `pydeploy app.py --windowed` behaves as expected.

        The first entry becomes the single `TARGET` value while any
        further entries are treated as PyInstaller arguments and
        prepended to the existing `PYI_ARGS` list. `config` is modified
        in place and `0` is returned. Returns `1` when `TARGET` is
        empty.

        :param config: Configuration dictionary
        :type config: dict
        :return: Return code
        :rtype: int
        """
        targets = config["TARGET"]
        if not targets:
            return 1
        config["TARGET"] = targets[0]
        args = targets[1:]
        if args:
            config["PYI_ARGS"] = args + config["PYI_ARGS"]
        return 0

    @staticmethod
    def _handle_defaults(config: dict) -> int:
        """
        Fills in the values that can be derived from the target file
        name.

        `MODE` is set to `SPEC` for a `.spec` target and to `PY`
        otherwise. `FILENAME` falls back to the target basename, and
        `ID` (`id.not.found.<filename>`) and `OUTDIR` (`dist`) are
        supplied only when they are missing or empty. `APPNAME` falls
        back to `FILENAME` and `PUBLISHER` to `AUTHOR`. `config` is
        modified in place and `0` is returned.

        :param config: Configuration dictionary
        :type config: dict
        :return: Return code
        :rtype: int
        """
        target = config["TARGET"]
        if target.endswith(".spec"):
            config["MODE"] = "SPEC"
            filename = basename(target.removesuffix(".spec"))
        else:
            config["MODE"] = "PY"
            filename = basename(target.removesuffix(".py"))
        defaults = {
            "FILENAME": filename,
            "ID": f"id.not.found.{filename}",
            "OUTDIR": "dist"
        }
        for k, v in defaults.items():
            if not BuildConfig._is_set(k, config):
                config[k] = v
        # Special cases for application name and publisher
        defaults = {
            "APPNAME": "FILENAME",
            "PUBLISHER": "AUTHOR"
        }
        for k, v in defaults.items():
            if not BuildConfig._is_set(k, config):
                config[k] = config[v]
        return 0

    def get_config(self, skip_validation: bool=False) -> Namespace | int:
        """
        Produces the final build configuration from all sources.

        The environment-file values are merged with the command-line
        values, with a command-line value winning whenever it is
        non-empty. Unless `skip_validation` is true, the targets are
        validated. `_handle_target` then splits the target from the
        PyInstaller arguments, and `_handle_defaults` applies the
        derived defaults; both run regardless of `skip_validation`.

        :param skip_validation: Skip file validation
        :type skip_validation: bool
        :return: Build configuration namespace, or the return code of a
            failed validation
        :rtype: argparse.Namespace | int
        """
        # Get configuration from environment file
        env = self._get_config_from_env()
        # Get configuration from command line arguments
        args = self._get_config_from_argv()
        # Override values in env that are not empty in args
        config = env | {
            k: v for k, v in args.items() if k not in env.keys() or v
        }
        # Validate target files
        if not skip_validation:
            result = self._validate_target(config)
            if result:
                return result
        # Handle target file
        result = self._handle_target(config)
        if result:
            return result
        # Handle defaults
        BuildConfig._handle_defaults(config)
        return Namespace(**config)
