from argparse import Namespace
from collections.abc import Callable
from importlib.resources import files
from os import access, chmod, makedirs, stat, walk, W_OK, X_OK
from os.path import abspath, basename, exists, isfile, islink, join
from pathlib import Path
from platform import machine
from re import fullmatch
from shutil import Error as ShutilError, move, rmtree
from stat import S_IWUSR
from venv import create

from . import (
    DISPLAY_ORDER, PYEXE, PYI_VERSION, SENSITIVE_KEYS, redact_command,
    run_command
)
from .logger import logger


class Build:
    """
    Platform-independent base class implementing the parts of a build
    shared by Linux, macOS, and Windows.

    It stores the configuration and logger, and resolves the package
    resource directory, machine architecture, virtual-environment
    paths, package name, and PyInstaller version. It also provides the
    helpers every subclass relies on: path validation, option display,
    cleanup of old artifacts, virtual-environment creation, PyInstaller
    invocation, and PyInstaller-argument handling. Subclasses supply
    the platform packaging steps through `make_app` and `make_arc`.

    :param config: Configuration
    :type config: argparse.Namespace
    """
    def __init__(self, config: Namespace) -> None:
        """
        Stores the configuration namespace and derives all build state
        from it.

        Sets the package logger to the configured log level and
        computes the directory holding the bundled platform resources.
        Next, sets the machine architecture and the virtual environment
        path (from `VENV`, or `build/venv` when unset). After, computes
        the interpreter path inside that environment, the package name
        built from `FILENAME` with the optional `VERSION` and the
        architecture appended, and the PyInstaller version from
        `PYI_VERSION` or its default. A user-supplied `--distpath`
        option and its value are also removed from `PYI_ARGS`, so
        PyInstaller writes to the `dist` directory the rest of the
        build expects.

        :param config: Configuration
        :type config: argparse.Namespace
        """
        self.config = config
        self.logger = logger
        self.logger.setLevel(self.config.LOG)
        self.dir = abspath(str(files(__package__)))
        self.arch = machine()
        self._derive_state()
        # Remove --distpath option and its value from the PYI_ARGS list
        args = self.config.PYI_ARGS
        for index, arg in enumerate(list(args)):
            if arg == "--distpath":
                del args[index:index + 2]
                break
            if arg.startswith("--distpath="):
                del args[index]
                break
        self.config.PYI_ARGS = args

    def _derive_state(self) -> None:
        """
        Derives the interpreter, package and PyInstaller-version state
        from the configuration.

        Kept separate so `override_platform_vars` can recompute the
        derived attributes after copying platform-prefixed values onto
        their generic names; otherwise a prefixed `FILENAME`, `VERSION`,
        `VENV` or `PYI_VERSION` would be applied after the package name
        and interpreter path were already computed.
        """
        if self.is_set("VENV"):
            self.venv = self.config.VENV
        else:
            self.venv = abspath(join("build", "venv"))
        self.py = join(self.venv, PYEXE)
        self.package = self.config.FILENAME
        if self.config.VERSION:
            self.package += f"-{self.config.VERSION}"
        self.package += f"-{self.arch}"
        if self.is_set("PYI_VERSION"):
            self.pyi_version = self.config.PYI_VERSION
        else:
            self.pyi_version = PYI_VERSION

    def override_platform_vars(self, prefix: str) -> int:
        """
        Copies platform-specific configuration values onto their
        generic names.

        Every attribute of the configuration namespace whose name
        starts with `prefix` (for example `LINUX_FILENAME`) is assigned
        to the unprefixed name (`FILENAME`) on the same namespace. That
        way, a platform-prefixed value from the env file or command
        line overrides the generic one.

        :param prefix: Prefix to check
        :type prefix: str
        :return: Return code
        :rtype: int
        """
        for key in list(vars(self.config).keys()):
            if key.startswith(prefix):
                setattr(
                    self.config,
                    key.removeprefix(prefix),
                    getattr(self.config, key)
                )
        self._derive_state()
        return 0

    def validate_pyi_arg(self, opts: list[str], arg: str) -> int:
        """
        Ensures a required PyInstaller option is present in `PYI_ARGS`.

        When none of the option spellings in `opts` appears in the
        list, the first spelling (followed by `arg` when `arg` is
        non-empty) is inserted at the end of the arguments that precede
        the literal `--` separator. This is so that options intended
        for PyInstaller still come before the arguments meant for the
        spec file. `PYI_ARGS` on the configuration is updated and `0`
        is returned; when the option is already present the list is
        left untouched.

        :param opts: Options to check
        :type opts: list[str]
        :param arg: Argument to add
        :type arg: str
        :return: Return code
        :rtype: int
        """
        args = self.config.PYI_ARGS
        if all(
            not any(
                token == opt or token.startswith(f"{opt}=") for token in args
            )
            for opt in opts
        ):
            insert = [opts[0]] + ([arg] if arg else [])
            if "--" in args:
                index = args.index("--")
                args = args[:index] + insert + args[index:]
            else:
                args = args + insert
            self.config.PYI_ARGS = args
        return 0

    def is_set(self, key: str) -> bool:
        """
        Returns `True` only when the configuration namespace has an
        attribute named `key` whose value is truthy.

        Missing attributes, `None`, `""` and empty lists all count as
        unset, which is what the build classes rely on when deciding
        whether to fall back to a bundled or derived default.

        :param key: Key to check
        :type key: str
        :return: True if a key in the config exists and is not empty
        :rtype: bool
        """
        return bool(hasattr(self.config, key) and getattr(self.config, key))

    @staticmethod
    def calc_dir_size(path: str) -> int:
        """
        Calculates the size in kilobytes of the directory at `path`,
        rounding up to the next whole kilobyte, with a floor of 1024 if
        the calculated size is smaller.

        :param path: Path to directory
        :type path: str
        :return: Size of directory in kilobytes
        :rtype: int
        """
        # Size of directory
        directory = Path(path).stat().st_size
        # Size of contents
        contents = sum(file.stat().st_size for file in Path(path).rglob("*"))
        return max((directory + contents + 1023) // 1024, 1024)

    def run_command(
        self,
        cmd: list[str],
        method: Callable[[str], None] | None=None,
        **kwargs: object
    ) -> str:
        """
        Executes `cmd` in a subprocess and returns its output as a
        string.

        The command is logged at debug level with sensitive values
        hidden by `redact_command`. Captured output is consumed line by
        line and each stripped line is passed to `method` when one is
        given (typically a logger method such as `self.logger.info`),
        so build tools report progress while they run. Keyword
        arguments are forwarded to the module-level `run_command`.

        :param cmd: Command to run
        :type cmd: list[str]
        :param method: Logger method
        :type method: Callable[[str], None] | None
        :param kwargs: Keyword arguments to pass to `run_command`
        :type kwargs: object
        :return: Command output with trailing whitespace removed
        :rtype: str
        """
        self.logger.debug(f"Command: {redact_command(cmd)}")
        output = ""
        for line in run_command(cmd, **kwargs):
            output += line
            if method:
                method(line.rstrip())
        return output.rstrip()

    def run_pyinstaller(self, target: str) -> int:
        """
        Runs PyInstaller from the build virtual environment against
        `target`.

        The interpreter is invoked with
        `-OO -m PyInstaller --noconfirm`, the configured log level
        translated for PyInstaller (`WARNING` becomes `WARN`) and any
        `PYI_ARGS` appended. For script targets the name of the spec
        file PyInstaller will generate is derived from the target,
        honoring `-n`/`--name` and `--specpath` in `PYI_ARGS`. The
        generated `.spec` file is moved into `build` so it is not left
        beside the source.

        A target whose name starts with `-` is rejected with an error
        and return code `1` before PyInstaller is invoked.

        :param target: Path to target file
        :type target: str
        :return: Return code
        :rtype: int
        """
        self.logger.info("Running PyInstaller")
        log = self.config.LOG if self.config.LOG != "WARNING" else "WARN"
        # A target whose name starts with `-` would be parsed by
        # PyInstaller as an option instead of as a script
        if target.startswith("-"):
            self.logger.error(f"Invalid target name: {target}")
            return 1
        cmd = [
            self.py, "-OO", "-m", "PyInstaller", "--noconfirm",
            "--log", log, target
        ]
        if self.is_set("PYI_ARGS"):
            cmd += self.config.PYI_ARGS
        self.run_command(cmd, None)
        if self.config.MODE == "PY":
            basename_py = basename(target.removesuffix(".py"))
            args = self.config.PYI_ARGS
            for opt in ("-n", "--name"):
                if opt in args:
                    index = args.index(opt)
                    basename_py = args[index + 1]
                else:
                    for arg in args:
                        if arg.startswith(f"{opt}="):
                            basename_py = arg.split("=", 1)[1]
                            break
            # `-n`/`--name` becomes the basename of the spec file that
            # is moved into `build`; reject a value with a path
            # separator or control character so the move cannot read
            # from outside the spec directory
            if not Build._is_safe_name(basename_py):
                self.logger.error(
                    f"Invalid PyInstaller name: {basename_py!r}"
                )
                return 1
            if "--specpath" in args:
                index = args.index("--specpath")
                basename_py = join(args[index + 1], basename_py)
            else:
                for arg in args:
                    if arg.startswith("--specpath="):
                        basename_py = join(
                            arg.split("=", 1)[1], basename_py
                        )
                        break
            generated_spec = f"{basename_py}.spec"
            if islink("build"):
                self.logger.error(
                    "Refusing to move the generated spec into a "
                    "symlinked directory: build"
                )
                return 1
            move(generated_spec, "build")
        self.logger.debug("Finished running PyInstaller")
        return 0

    def _validate_paths(self) -> int:
        """
        Checks that every optional configuration path that is set
        exists on disk.

        The keys inspected are `ICON`, `LICENSE`, `VENV`,
        `REQUIREMENTS`, `APPDATA`, `APPIMAGETOOL`, `RUNTIME_FILE`,
        `ENTI`, `NSIS`, and `MAKENSIS`. `APPIMAGETOOL` and `MAKENSIS`
        must be executable files and `RUNTIME_FILE` must be a regular
        file. The first bad path is logged and makes the method return
        `1`. Also validates the PyInstaller version string and returns
        `1` if invalid.

        :return: Return code
        :rtype: int
        """
        keys = (
            "ICON", "LICENSE", "VENV", "REQUIREMENTS", "APPDATA",
            "APPIMAGETOOL", "RUNTIME_FILE", "ENTI", "NSIS", "MAKENSIS"
        )
        executables = ("APPIMAGETOOL", "MAKENSIS")
        for key in keys:
            if not self.is_set(key):
                continue
            path = getattr(self.config, key)
            if not exists(path):
                self.logger.error(f"{path} not found")
                return 1
            if key in executables and (
                    not isfile(path) or not access(path, X_OK)
            ):
                self.logger.error(f"{path} is not an executable file")
                return 1
        # Component: the AppImage runtime is appended by appimagetool
        # rather than executed, so it only has to be a regular file
        if self.is_set("RUNTIME_FILE") and not isfile(
                self.config.RUNTIME_FILE
        ):
            self.logger.error(
                f"{self.config.RUNTIME_FILE} is not a file"
            )
            return 1
        # Validate the PyInstaller version string
        if self.is_set("PYI_VERSION") and not fullmatch(
                r"\d+(\.\d+)*", self.config.PYI_VERSION
        ):
            self.logger.error(
                f"Invalid PyInstaller version: {self.config.PYI_VERSION}"
            )
            return 1
        # FILENAME, VERSION and ID become parts of package, archive,
        # image and desktop file names; reject a value that contains a
        # path separator or a control character so nothing is written
        # outside the working directory
        for key in ("FILENAME", "VERSION", "ID"):
            if self.is_set(key) and not Build._is_safe_name(
                getattr(self.config, key)
            ):
                self.logger.error(
                    f"Invalid character in {key}: "
                    f"{getattr(self.config, key)!r}"
                )
                return 1
        return 0

    @staticmethod
    def _is_safe_name(value: str) -> bool:
        """
        Reports whether `value` is safe to use as a single file name.

        The value is rejected when it is empty, a dot-only name (`.` or
        `..`), contains a forward or backslash, or contains a carriage
        return, newline, or NUL character. Such a value could escape
        the directory it is written into or start a new line in a
        generated file. The check is kept in one place so
        `_validate_paths` and `BuildLinux._make_desktop_file` apply the
        same rule.

        :param value: Value to check
        :type value: str
        :return: False if the value is unsafe as a file name, True
            otherwise
        :rtype: bool
        """
        if not value or value in (".", ".."):
            return False
        separators = ("/", "\\")
        if any(sep in value for sep in separators):
            return False
        control = ("\r", "\n", "\0")
        return not any(c in value for c in control)

    def _format_options(self) -> str:
        """
        Renders the configuration as a multi-line `OPTIONS: { ... }`
        block for the build summary.

        Only keys listed in `DISPLAY_ORDER` that are present and
        non-empty are shown. Values of keys in `SENSITIVE_KEYS` are
        replaced with `***`, and a `PYI_ARGS` list is passed through
        `redact_command` so secrets on the PyInstaller command line are
        not printed.

        :return: Build options in a format for display
        :rtype: str
        """
        cfg = vars(self.config)
        display = {
            k: "***" if k in SENSITIVE_KEYS
            else redact_command(cfg[k])
            if k == "PYI_ARGS" and isinstance(cfg[k], list)
            else cfg[k]
            for k in DISPLAY_ORDER if k in cfg and cfg[k]
        }
        options = "OPTIONS:\n{\n"
        # Keep each option on one line: a newline in a value (e.g. from
        # an implicit `.env`) must not forge extra lines in the summary
        def _one_line(value: str | list[str]) -> str:
            return (
                str(value)
                .replace("\r", "\\r")
                .replace("\n", "\\n")
                .replace("\0", "\\0")
            )
        options += "".join(
            f"\t{k}: {_one_line(v)}\n" for k, v in display.items()
        )
        options += "}"
        return options

    def _confirm_delete_dirs(self) -> int:
        """
        Asks whether the existing `build` and `dist` directories may be
        deleted.

        The directories that currently exist are listed in a warning.
        The user is prompted unless `NO_CONFIRM` is set; an empty
        answer or a closed stdin counts as a decline. On confirmation
        `_clean` is called and `0` is returned, otherwise `1` is
        returned.

        :return: Return code
        :rtype: int
        """
        dirs = []
        for build_dir in ("build", "dist"):
            if exists(build_dir) or islink(build_dir):
                dirs.append(build_dir)
        build_dirs = ", ".join(dirs)
        self.logger.warning(
            f"Continuing will delete the directories: {build_dirs}"
        )
        if not self.config.NO_CONFIRM:
            try:
                response = input("Continue (y/N)? ").upper()
            except EOFError:
                self.logger.error(
                    "No confirmation available; pass --no-confirm to delete"
                )
                return 1
        else:
            response = "Y"
        if response == "Y":
            return self._clean()
        else:
            return 1

    def _set_up_venv(self) -> int:
        """
        Creates or recreates the build virtual environment at
        `self.venv`.

        The environment is created with pip and upgraded dependencies
        but without system site packages. When `REQUIREMENTS` is set
        that file is installed first, and PyInstaller is installed
        afterward, pinned to `self.pyi_version` when a version is
        known. pip output is logged through `self.logger.info`.

        :return: Return code
        :rtype: int
        """
        self.logger.info(
            f"Setting up virtual environment: {self.venv}"
        )
        self.logger.warning(
            "Creating a limited virtual environment: system-installed "
            "packages are not visible to the build. If your project "
            "needs them (for example PyGObject), set VENV to use and "
            "manage your own environment"
        )
        if islink(self.venv):
            self.logger.error(
                "Refusing to use symlinked virtual environment: "
                f"{self.venv}; remove the symlink or choose another VENV"
            )
            return 1
        if (
            exists(self.venv) and
            not exists(join(self.venv, "pyvenv.cfg")) and
            any(Path(self.venv).iterdir())
        ):
            self.logger.error(
                "Refusing to clear non-empty directory that is not a "
                f"virtual environment: {self.venv}; remove it or choose "
                "another VENV"
            )
            return 1
        create(
            self.venv,
            system_site_packages=False,
            clear=True,
            with_pip=True,
            upgrade_deps=True
        )
        if self.is_set("REQUIREMENTS"):
            self.run_command(
                [
                    self.py, "-m", "pip", "install", "-r",
                    self.config.REQUIREMENTS
                ],
                self.logger.info
            )
        spec = "pyinstaller"
        if self.pyi_version:
            spec += f"=={self.pyi_version}"
        else:
            # Warn rather than refuse: an unpinned installation
            # resolves to whatever PyPI serves at build time
            self.logger.warning(
                "Installing PyInstaller without a version pin; the latest "
                "release will be used"
            )
        self.run_command(
            [self.py, "-m", "pip", "install", spec],
            self.logger.info
        )
        self.logger.debug(f"Set up virtual environment: {self.venv}")
        return 0

    def _clean(self) -> int:
        """
        Removes the `build` and `dist` directories when they exist.

        Files that are not writable are made writable first (a
        recurring problem on Windows) before the tree is deleted with
        `rmtree`, and each removal is logged at debug level.

        A symlinked `build` or `dist` is refused and `1` is returned.
        Symlinks inside the tree are skipped by the permission fixup,
        and symlinked directories are not descended into, so the fixup
        cannot add the write bit to files outside the tree.

        :return: Return code
        :rtype: int
        """
        self.logger.debug("Deleting build artifacts")
        for build_dir in ("build", "dist"):
            # `exists` follows the link, so a broken symlink reports
            # False; a symlink must still be refused rather than
            # skipped silently
            if not exists(build_dir) and not islink(build_dir):
                continue
            self.logger.debug(f"Deleting {build_dir}")
            # Refuse to walk or chmod through a symlinked build directory
            if islink(build_dir):
                self.logger.error(
                    f"Refusing to delete symlinked directory: {build_dir}; "
                    "remove the symlink manually"
                )
                return 1
            # Address potential access permission error on Windows
            # `os.walk` with `followlinks=False` never descends through a
            # symlinked directory, so only entries inside the tree can be
            # chmod'ed; `rmtree` itself removes links without following them
            for root, dirs, files_ in walk(build_dir, followlinks=False):
                for name in dirs + files_:
                    file = join(root, name)
                    if islink(file):
                        continue
                    if not access(file, W_OK):
                        # Preserve the existing bits, only add owner write
                        chmod(file, stat(file).st_mode | S_IWUSR)
            rmtree(build_dir)
            self.logger.debug(f"Deleted {build_dir}")
        self.logger.debug("Build artifacts deleted")
        return 0

    def _move_app(self, package: str) -> int:
        """
        Moves the finished package into the configured output
        directory.

        `package` is moved to `OUTDIR` under its own base name, with
        `OUTDIR` created if needed. A `shutil` error is logged and
        reported as `1`; otherwise the new path is logged and `0` is
        returned.

        :param package: Package name
        :type package: str
        :return: Return code
        :rtype: int
        """
        self.logger.debug(f"Moving {package} to {self.config.OUTDIR}")
        path = join(self.config.OUTDIR, basename(package))
        makedirs(self.config.OUTDIR, exist_ok=True)
        if exists(path):
            self.logger.warning(
                f"Overwriting existing file in output directory: {path}"
            )
        try:
            move(package, path)
        except ShutilError as e:
            self.logger.error(e)
            return 1
        self.logger.debug(f"Package moved to {path}")
        return 0

    def make_app(self) -> str | int:
        """
        Placeholder that platform subclasses override to build the
        native application package.

        An override turns PyInstaller's output into an AppImage on
        Linux, a DMG on macOS, or an NSIS installer on Windows, and
        returns the path of the created package, or an integer return
        code when packaging fails. The base implementation does
        nothing.

        :return: Package path or a failure return code
        :rtype: str | int
        """
        pass

    def make_arc(self) -> str | int:
        """
        Placeholder that platform subclasses override to package
        PyInstaller's output as an archive.

        An override produces a `.tar.xz` archive on Linux and macOS,
        or a `.zip` archive on Windows instead of a native installer,
        and returns the path of the created archive, or an integer
        return code when packaging fails. The base implementation does
        nothing.

        :return: Package path, or a failure return code
        :rtype: str | int
        """
        pass

    def run(self) -> int:
        """
        Runs the complete build for the current configuration.

        Configured paths are validated and the build options are
        printed. The user is asked to confirm when running at `DEBUG`
        or `INFO` level. Pre-existing `build` and `dist` directories
        are offered for deletion, and the virtual environment is
        created when no `VENV` was supplied. The package is then
        produced with `make_app` or `make_arc` depending on `ARCHIVE`,
        and build artifacts are deleted afterward unless `NO_CLEAN` is
        set.

        With a user-supplied `VENV`, `PYI_VERSION` and `REQUIREMENTS`
        are reported as ignored instead.

        :return: Return code, `0` on success or the first non-zero code
            from a step
        :rtype: int
        """
        # Validate paths
        result = self._validate_paths()
        if result:
            return result
        # Display build options
        self.logger.info(self._format_options())
        if self.config.LOG == "DEBUG" or self.config.LOG == "INFO":
            if not self.config.NO_CONFIRM:
                # Closed stdin is a refusal here, matching the delete prompt
                try:
                    response = input("Confirm build (y/N)? ").upper()
                except EOFError:
                    self.logger.error(
                        "No confirmation available; pass --no-confirm to build"
                    )
                    return 1
                if response != "Y":
                    return 1
        # Delete existing build directories
        if (
            exists("build") or exists("dist") or
            islink("build") or islink("dist")
        ):
            result = self._confirm_delete_dirs()
            if result:
                return result
        # Set up virtual environment
        if not self.is_set("VENV"):
            result = self._set_up_venv()
            if result:
                return result
        else:
            # Only `_set_up_venv` applies these; with a user-supplied
            # environment they would silently do nothing
            if self.is_set("PYI_VERSION"):
                self.logger.warning(
                    "PYI_VERSION is ignored when VENV is set; install "
                    "PyInstaller yourself"
                )
            if self.is_set("REQUIREMENTS"):
                self.logger.warning(
                    "REQUIREMENTS not installed; VENV is expected to "
                    "be complete"
                )
        # Build package
        if not self.config.ARCHIVE:
            package = self.make_app()
        else:
            package = self.make_arc()
        if isinstance(package, int):
            return package
        # Delete build artifacts
        if not self.config.NO_CLEAN:
            result = self._clean()
            if result:
                return result
        # Move application
        result = self._move_app(package)
        if result:
            return result
        self.logger.info(f"{basename(package)} built successfully")
        return 0
