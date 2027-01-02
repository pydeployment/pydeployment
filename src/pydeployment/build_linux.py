from argparse import Namespace
from glob import glob
from os import makedirs, symlink
from os.path import basename, isdir, join, relpath, splitext
from shutil import copy, make_archive, move

from . import LINUX_DESKTOP_KEYS as KEYS
from .build import Build


class BuildLinux(Build):
    """
    Linux implementation of `Build`.

    It packages PyInstaller's one-folder output as an AppImage using
    the bundled `appimagetool` and runtime, generating the `.desktop`
    entry from `LINUX_DESKTOP_KEYS` values in the configuration, or as
    a `.tar.xz` archive when `ARCHIVE` mode is requested.

    :param config: Configuration
    :type config: argparse.Namespace
    """
    def __init__(self, config: Namespace) -> None:
        """
        Calls the base constructor and applies the Linux-specific
        setup.

        `self.dir` is pointed at the packaged `linux` resource
        directory, `LINUX_`-prefixed configuration values are applied,
        and missing settings default to the bundled `default.png` icon,
        `appimagetool-<arch>.AppImage`, and the matching AppImage
        runtime.

        :param config: Configuration
        :type config: argparse.Namespace
        """
        super().__init__(config=config)
        self.dir = join(self.dir, "linux")
        # Override variables with platform-specific variables
        self.override_platform_vars("LINUX_")
        # Handle defaults
        if not self.is_set("ICON"):
            self.config.ICON = join(self.dir, "default.png")
        if not self.is_set("APPIMAGETOOL"):
            self.config.APPIMAGETOOL = self._get_appimagetool()
        if not self.is_set("RUNTIME_FILE"):
            self.config.RUNTIME_FILE = self._get_appimage_runtime()

    def _get_appimagetool(self) -> str:
        """
        Returns the path of the bundled appimagetool AppImage for the
        current architecture.

        The path is
        `<dir>/linux/appimagetool/appimagetool-<arch>.AppImage`,
        where `<dir>` is the package directory and `<arch>` is the
        value of `self.arch`.

        :return: Path to appimagetool
        :rtype: str
        """
        tool = f"appimagetool-{self.arch}.AppImage"
        return join(self.dir, "appimagetool", tool)

    def _get_appimage_runtime(self) -> str:
        """
        Returns the path of the bundled AppImage runtime for the
        current architecture.

        The path is
        `<dir>/linux/appimagetool/runtime-<arch>`,
        where `<dir>` is the package directory and `<arch>` is the
        value of `self.arch`.

        :return: Path to AppImage runtime
        :rtype: str
        """
        runtime = f"runtime-{self.arch}"
        return join(self.dir, "appimagetool", runtime)

    def _make_desktop_file(self, appdir: str, apprun: str) -> int:
        """
        Writes the freedesktop `.desktop` entry for the packaged
        application into `appdir`.

        The file is created at
        `<appdir>/usr/share/applications/<ID>.desktop`
        from the values already present in the configuration. Missing
        `Type`, `Name`, `Exec`, and `Categories` values fall back to
        their defaults, and a missing `Icon` falls back to the icon
        file name without its extension. `KEYS` (`LINUX_DESKTOP_KEYS`)
        gives the order in which keys are written. `apprun` is the name
        of the executable that becomes `AppRun`, and so the launch
        command of the entry. A relative symbolic link to the desktop
        file is created at the root of `appdir`, where AppImage tooling
        expects to find it.

        `1` is returned when `ID` is not a plain file name, or when a
        value contains a control character. In the second case the
        partially written entry is left behind.

        `X-AppImage-Version` is always written from `VERSION` when that
        value is set.

        :param appdir: Path to app directory
        :type appdir: str
        :param apprun: Name of executable file
        :type apprun: str
        :return: Return code
        :rtype: int
        """
        # Path to desktop file
        path = join(appdir, "usr", "share", "applications")
        makedirs(path, exist_ok=True)
        # `ID` becomes part of a file name and may come from an untrusted
        # `.env`; reject values that could escape the applications dir
        if not BuildLinux._is_safe_name(self.config.ID):
            self.logger.error(f"Invalid desktop file ID: {self.config.ID}")
            return 1
        path = join(path, f"{self.config.ID}.desktop")
        self.logger.debug(f"Creating desktop file: {basename(path)}")
        # Handle desktop entry defaults
        defaults = {
            "Type": "Application",
            "Name": self.config.APPNAME,
            "Exec": apprun,
            "Categories": "Utility"
        }
        for k, v in defaults.items():
            if not self.is_set(k):
                setattr(self.config, k, v)
        # Special case for icon file
        if not self.is_set("Icon"):
            self.config.Icon = basename(splitext(self.config.ICON)[0])
        # Special case for version
        setattr(self.config, "X-AppImage-Version", self.config.VERSION)
        with open(path, "w", encoding="utf-8") as desktop:
            desktop.write("[Desktop Entry]\n")
            for key in KEYS:
                if self.is_set(key):
                    val = getattr(self.config, key)
                    # A newline would start a new key, e.g. an `Exec=`
                    # line
                    if any(c in str(val) for c in ("\r", "\n", "\0")):
                        self.logger.error(
                            f"Invalid character in desktop key: {key}"
                        )
                        return 1
                    desktop.write(f"{key}={val}\n")
        self.logger.debug(f"Created desktop file: {basename(path)}")
        self.logger.debug("Creating symbolic link to desktop file")
        symlink(relpath(path, appdir), join(appdir, basename(path)))
        self.logger.debug("Created symbolic link to desktop file")
        return 0

    def _add_appdata(self, appdir: str) -> int:
        """
        Adds the AppStream metadata file to an app directory.

        Creates `<appdir>/usr/share/metainfo` and copies the configured
        `APPDATA` file into it, logging both the directory creation and
        the copy.

        :param appdir: Path to app directory
        :type appdir: str
        :return: Return code
        :rtype: int
        """
        datadir = join(appdir, "usr", "share", "metainfo")
        self.logger.debug(f"Creating data directory: {datadir}")
        makedirs(datadir)
        self.logger.debug(f"Created data directory: {datadir}")
        self.logger.debug(f"Copying {self.config.APPDATA} to {datadir}")
        copy(self.config.APPDATA, datadir)
        self.logger.debug(f"Copied {self.config.APPDATA} to {datadir}")
        return 0

    def _make_app_from_appdir(self, appdir: str) -> str | int:
        """
        Turns a PyInstaller application directory into an AppImage.

        The application executable is renamed to `AppRun`, the desktop
        file is created and the icon copied, and the configured
        appimagetool is run with `APPIMAGE_EXTRACT_AND_RUN=1`,
        `APPIMAGETOOL_APP_NAME`, and `ARCH` set in its environment,
        producing `<package>.AppImage`. In the event of an error in
        making the desktop file, returns an error code.

        The icon is also linked as `.DirIcon`, `APPDATA` metadata is
        added when configured, and `-v` is passed to appimagetool at
        `DEBUG` level.

        :param appdir: Path to app directory
        :type appdir: str
        :return: Package filename or return code
        :rtype: str | int
        """
        self.logger.info(f"Packaging app: {basename(appdir)}")
        # Rename executable to AppRun
        self.logger.debug("Renaming executable to AppRun")
        apprun = basename(appdir)
        move(join(appdir, apprun), join(appdir, "AppRun"))
        self.logger.debug("Renamed executable to AppRun")
        # Create desktop file
        result = self._make_desktop_file(appdir, apprun)
        if result:
            return result
        # Copy icon file to app directory
        self.logger.debug(f"Copying icon file to {basename(appdir)}")
        copy(self.config.ICON, appdir)
        self.logger.debug(f"Copied icon file to {basename(appdir)}")
        # Create a symbolic link for .DirIcon
        self.logger.debug(f"Creating symbolic link for .DirIcon")
        symlink(basename(self.config.ICON), join(appdir, ".DirIcon"))
        self.logger.debug(f"Created symbolic link for .DirIcon")
        # Add appstream metadata
        if self.is_set("APPDATA"):
            self._add_appdata(appdir)
        # Prepare to run appimagetool
        self.logger.info("Running appimagetool")
        package = f"{self.package}.AppImage"
        appname = package.removesuffix(f"-{self.arch}.AppImage")
        cmd = [
            self.config.APPIMAGETOOL, "--no-check-permissions",
            "--no-appstream"
        ]
        if self.config.LOG == "DEBUG":
            cmd.append("-v")
        if self.config.RUNTIME_FILE:
            cmd += ["--runtime-file", self.config.RUNTIME_FILE]
        cmd.append(appdir)
        # Set environment
        env = {
            "APPIMAGE_EXTRACT_AND_RUN": "1",
            "APPIMAGETOOL_APP_NAME": appname,
            "ARCH": self.arch
        }
        # Run appimagetool
        self.run_command(cmd, self.logger.debug, env=env)
        self.logger.debug(f"Packaged app: {package}")
        return package

    def make_app(self) -> str | int:
        """
        Builds the Linux AppImage package.

        PyInstaller is run on the configured target and
        `_make_app_from_appdir` is applied to the resulting `dist`
        bundle. When PyInstaller produced a one-file executable instead
        of a directory, an error is logged and `1` is returned.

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
        Packages an application directory as `<package>-linux.tar.xz`.

        When `LICENSE` is configured the license file is copied into
        `appdir` first, then `shutil.make_archive` is called with the
        `xztar` format.

        :param appdir: Path to app directory
        :type appdir: str
        :return: Package filename
        :rtype: str
        """
        self.logger.info(f"Packaging app: {basename(appdir)}")
        package = f"{self.package}-linux.tar.xz"
        if self.is_set("LICENSE"):
            copy(self.config.LICENSE, appdir)
        self.logger.info("Packaging app into archive")
        make_archive(package.removesuffix(".tar.xz"), "xztar", appdir)
        self.logger.debug(f"Packaged app: {package}")
        return package

    def make_arc(self) -> str | int:
        """
        Builds the Linux archive package.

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
