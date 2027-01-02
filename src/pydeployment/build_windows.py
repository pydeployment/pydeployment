from argparse import Namespace
from glob import glob
from os.path import abspath, basename, isdir, islink, join
from shutil import copy, make_archive, move

from .build import Build


class BuildWindows(Build):
    """
    Windows implementation of `Build`.

    PyInstaller's one-folder output is wrapped in an NSIS installer
    using the bundled portable NSIS (`makensis.exe`) and the
    `build.nsi` template, or a `.zip` archive is produced when
    `ARCHIVE` mode is requested.

    :param config: Configuration
    :type config: argparse.Namespace
    """
    def __init__(self, config: Namespace) -> None:
        """
        Calls the base constructor and applies the Windows-specific
        setup.

        `self.dir` is pointed at the packaged `windows` resource
        directory, `WINDOWS_`-prefixed configuration values are
        applied, missing settings are defaulted to the bundled
        `default.ico` icon, `build.nsi` template, and `makensis.exe`
        path, and the icon option is added to `PYI_ARGS` for script
        targets.

        :param config: Configuration
        :type config: argparse.Namespace
        """
        super().__init__(config=config)
        self.dir = join(self.dir, "windows")
        # Override variables with platform-specific variables
        self.override_platform_vars("WINDOWS_")
        # Handle defaults
        defaults = {
            "ICON": "default.ico",
            "NSIS": "build.nsi"
        }
        for k, v in defaults.items():
            if not self.is_set(k):
                setattr(self.config, k, join(self.dir, v))
        if not self.is_set("MAKENSIS"):
            self.config.MAKENSIS = self._get_makensis()
        # Add to PyInstaller command line arguments
        if self.config.MODE == "PY":
            self.validate_pyi_arg(["-i", "--icon"], self.config.ICON)

    def _get_makensis(self) -> str:
        """
        Returns the path of the `makensis.exe` binary shipped with
        PyDeployment's portable NSIS.

        The path is
        `<dir>/windows/NSISPortable/App/NSIS/makensis.exe`,
        where `<dir>` is the package directory.

        :return: Path to makensis
        :rtype: str
        """
        return join(self.dir, "NSISPortable", "App", "NSIS", "makensis.exe")

    def _make_app_from_appdir(self, appdir: str) -> str | int:
        """
        Compiles the NSIS installer for an application directory.

        The configured NSIS template, the icon, and the optional license
        file are copied into `build`, `makensis` is run on the
        template, and the resulting `.exe` is moved into the current
        working directory and returned by name. Returns `1` if no
        `.exe` file is found.

        One value file per NSIS variable (`APPDIR`, `FILENAME`, `ICON`,
        `INSTALLSIZE`, `ARCH`, ...) is also written. A value containing
        a control character is rejected with `1` before `makensis`
        runs.

        :param appdir: Path to app directory
        :type appdir: str
        :return: Package filename or return code
        :rtype: str | int
        """
        self.logger.info(f"Packaging app: {basename(appdir)}")
        # A leftover `build` tree (`--no-clean`) may contain symlinks;
        # refuse to write the NSIS inputs through them. The NSIS value
        # files below use the NSIS variable names, so they must be
        # guarded as well; this tuple must stay in sync with the keys
        # of `nsis_params`
        value_files = (
            "APPDIR", "FILENAME", "APPNAME", "VERSION", "AUTHOR",
            "PUBLISHER", "DESCRIPTION", "ICON", "LICENSE", "INSTALLSIZE",
            "ARCH"
        )
        if islink("build") or any(
                islink(join("build", name)) for name in (
                        "build.nsi", basename(self.config.ICON), "LICENSE.txt",
                        *value_files
                )
        ):
            self.logger.error(
                "Refusing to write build files through a symlink in build/"
            )
            return 1
        self.logger.debug(f"Copying build files")
        # Copy NSI template file
        nsis = join("build", "build.nsi")
        copy(self.config.NSIS, join("build", "build.nsi"))
        # Copy icon file
        copy(self.config.ICON, "build")
        # Copy license file
        if self.is_set("LICENSE"):
            copy(self.config.LICENSE, join("build", "LICENSE.txt"))
        self.logger.debug(f"Copied build files")
        # Create build info files
        self.logger.debug(f"Creating build info files")
        nsis_params = {
            "APPDIR": abspath(appdir),
            "FILENAME": self.config.FILENAME,
            "APPNAME": self.config.APPNAME,
            "VERSION": self.config.VERSION,
            "AUTHOR": self.config.AUTHOR,
            "PUBLISHER": self.config.PUBLISHER,
            "DESCRIPTION": self.config.DESCRIPTION,
            "ICON": basename(self.config.ICON),
            "LICENSE": "LICENSE.txt" if self.is_set("LICENSE") else None,
            "INSTALLSIZE": Build.calc_dir_size(appdir),
            "ARCH": self.arch
        }
        for k, v in nsis_params.items():
            if any(c in str(v) for c in ("\r", "\n", "\0")):
                # Reject control characters in NSIS value files
                self.logger.error(f"Invalid character in build value: {k}")
                return 1
            with open(join("build", k), "w", encoding="utf-8") as file:
                file.write(str(v))
        self.logger.debug(f"Created build info files")
        self.logger.info("Running makensis")
        self.run_command([self.config.MAKENSIS, nsis], self.logger.info)
        self.logger.debug("Finished running makensis")
        try:
            package = glob(join("build", "*.exe"))[0]
        except IndexError:
            self.logger.error("makensis did not produce an installer")
            return 1
        # Move file to current working directory
        self.logger.debug(f"Moving app to current working directory")
        move(package, basename(package))
        self.logger.debug(f"Moved app to current working directory")
        self.logger.debug(f"Packaged app: {basename(package)}")
        return basename(package)

    def make_app(self) -> str | int:
        """
        Builds the Windows installer package.

        PyInstaller is run on the configured target and the generated
        `dist` directory is turned into an NSIS installer by
        `_make_app_from_appdir`. A one-file executable produced by
        PyInstaller is reported as an error with return code `1`.

        :return: Package filename or return code
        :rtype: str | int
        """
        result = self.run_pyinstaller(self.config.TARGET)
        if result:
            # Do not package a pre-existing `dist` (for example, one
            # kept by --no-clean) when PyInstaller never ran
            return result
        try:
            appdir = glob(join("dist", "*"))[0]
        except IndexError:
            self.logger.error(
                "PyInstaller appears to have created a one-file bundled "
                "executable. Be sure to create a one-folder bundle instead."
            )
            return 1
        if not isdir(appdir):
            self.logger.error(
                "PyInstaller appears to have created a one-file bundled "
                "executable. Be sure to create a one-folder bundle instead."
            )
            return 1
        return self._make_app_from_appdir(appdir)

    def _make_arc_from_appdir(self, appdir: str) -> str:
        """
        Packages an application directory as `<package>-windows.zip`.

        When `LICENSE` is configured the license file is copied into
        `appdir` first, then `shutil.make_archive` is called with the
        `zip` format.

        :param appdir: Path to app directory
        :type appdir: str
        :return: Package filename
        :rtype: str
        """
        self.logger.info(f"Packaging app: {basename(appdir)}")
        package = f"{self.package}-windows.zip"
        if self.is_set("LICENSE"):
            copy(self.config.LICENSE, appdir)
        self.logger.info("Packaging app into archive")
        make_archive(package.removesuffix(".zip"), "zip", appdir)
        self.logger.debug(f"Packaged app: {package}")
        return package

    def make_arc(self) -> str | int:
        """
        Builds the Windows archive package.

        PyInstaller is run on the configured target and the `dist`
        directory is packaged by `_make_arc_from_appdir`.

        :return: Package filename or return code
        :rtype: str | int
        """
        result = self.run_pyinstaller(self.config.TARGET)
        if result:
            # Do not package a pre-existing `dist` (for example, one
            # kept by --no-clean) when PyInstaller never ran
            return result
        appdir = "dist"
        return self._make_arc_from_appdir(appdir)
