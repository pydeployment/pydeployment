from argparse import Namespace
from glob import glob
from os import sep, symlink
from os.path import basename, dirname, exists, islink, join
from re import Match, sub
from shutil import copy, make_archive, move
from subprocess import CalledProcessError
from time import sleep

from .build import Build


class BuildMacos(Build):
    """
    macOS implementation of `Build`.

    PyInstaller produces an `.app` bundle (optionally from a copy of
    the spec file patched with the version, signing identity,
    entitlements file, and bundle identifier). The bundle is notarized
    when signing credentials are configured, and it is wrapped in a
    compressed `.dmg`. In `ARCHIVE` mode a `.tar.xz` archive is
    produced instead.

    :param config: Configuration
    :type config: argparse.Namespace
    """
    def __init__(self, config: Namespace) -> None:
        """
        Calls the base constructor and applies the macOS-specific
        setup.

        `self.dir` is pointed at the packaged `macos` resource
        directory, `MACOS_`-prefixed configuration values are applied,
        and the bundled `default.icns` icon and `entitlements.plist`
        are substituted when the corresponding settings are unset. The
        icon option is added to `PYI_ARGS` for script targets, along
        with the windowed-mode option when `ARCHIVE` is not set.

        :param config: Configuration
        :type config: argparse.Namespace
        """
        super().__init__(config=config)
        self.dir = join(self.dir, "macos")
        # Override variables with platform-specific variables
        self.override_platform_vars("MACOS_")
        # Handle defaults
        defaults = {
            "ICON": "default.icns",
            "ENTI": "entitlements.plist"
        }
        for k, v in defaults.items():
            if not self.is_set(k):
                setattr(self.config, k, join(self.dir, v))
        # Add to PyInstaller command line arguments
        if self.config.MODE == "PY":
            self.validate_pyi_arg(["-i", "--icon"], self.config.ICON)
            if not self.config.ARCHIVE:
                self.validate_pyi_arg(["-w", "--windowed", "--noconsole"], "")

    def _notarize_app(self, appdir: str) -> int:
        """
        Submits an app bundle to Apple's notary service and staples the
        ticket to it.

        The bundle is zipped with `ditto`, submitted with
        `xcrun notarytool submit --wait` using either the stored
        keychain profile (`KEYC`) or the Apple ID, team ID, and
        app-specific password (`APID`, `TMID`, `PASS`). The resulting
        ticket is attached with `xcrun stapler staple`. When neither
        set of credentials is complete, `1` is returned.

        :param appdir: Path to app bundle
        :type appdir: str
        :return: Return code
        :rtype: int
        """
        self.logger.info(f"Notarizing: {basename(appdir)}")
        zip_ = f"{self.package}.zip"
        self.run_command(
            [
                "/usr/bin/ditto", "-ck", "--sequesterRsrc", "--keepParent",
                appdir, zip_
            ],
            None
        )
        if self.is_set("KEYC"):
            self.logger.info("Using keychain profile: ***")
            self.run_command(
                [
                    "/usr/bin/xcrun", "notarytool", "submit", zip_,
                    "--keychain-profile", self.config.KEYC, "--wait"
                ],
                self.logger.info
            )
        elif all((
            self.is_set("APID"), self.is_set("TMID"), self.is_set("PASS")
        )):
            self.logger.info("Using Apple ID: ***")
            # `xcrun notarytool` only accepts the password as an
            # argument or from a keychain profile. Warn about the
            # exposure and steer users to `pydeploy -K <profile>`
            # (stored credentials).
            self.logger.warning(
                "Passing the app-specific password as a command-line argument "
                "exposes it to other local users; store it with 'xcrun "
                "notarytool store-credentials' and pass --keychain-profile "
                "instead"
            )
            self.run_command(
                [
                    "/usr/bin/xcrun", "notarytool", "submit", zip_,
                    "--apple-id", self.config.APID,
                    "--team-id", self.config.TMID,
                    "--password", self.config.PASS,
                    "--wait"
                ],
                self.logger.info
            )
        else:
            return 1
        self.run_command(
            ["/usr/bin/xcrun", "stapler", "staple", appdir],
            self.logger.info
        )
        self.logger.debug(f"Notarized: {basename(appdir)}")
        return 0

    def _build_dmg(self, appdir: str) -> str:
        """
        Creates the compressed disk image for an app bundle.

        `hdiutil` creates and attaches a disk image sized from
        `calc_dir_size`. Then, the bundle is moved in, the usual
        symbolic link to `/Applications` is added, and the configured
        icon is set as the volume icon. Detaching retries up to three
        times, backing off 3 then 6 seconds and forcing detach on the
        last attempt, because a freshly populated image is often
        briefly busy. The image is then converted to compressed
        read-only (`UDZO`) form as `<package>.dmg`.

        :param appdir: Path to app bundle
        :type appdir: str
        :return: Package filename
        :rtype: str
        """
        package = f"{self.package}.dmg"
        self.logger.info(f"Building DMG: {package}")
        # Create a directory to be converted to DMG
        dmg = join("build", "build.dmg")
        self.run_command(
            [
                "/usr/bin/hdiutil", "create", "-size",
                f"{Build.calc_dir_size(appdir)}k", "-fs", "HFS+", "-volname",
                self.config.APPNAME, "-o", dmg
            ],
            self.logger.info
        )
        # Get the name of the DMG directory
        output = self.run_command(
            # `-nobrowse` keeps Finder from opening the volume, which
            # is the main source of the transient "Resource busy" claim
            # that occasionally occurs on macOS
            ["/usr/bin/hdiutil", "attach", "-nobrowse", dmg],
            self.logger.info
        )
        dmgdir = output.split("\t")[-1]
        # Move the app bundle to the DMG directory
        self.logger.debug(f"Moving {basename(appdir)} to {dmgdir}")
        move(appdir, dmgdir)
        self.logger.debug(f"Moved {basename(appdir)} to {dmgdir}")
        # Create a symbolic link to Applications directory
        src = join(sep, "Applications")
        self.logger.debug(f"Creating symbolic link: {src} at {dmgdir}")
        symlink(src, join(dmgdir, basename(src)))
        self.logger.debug(f"Created symbolic link: {src} at {dmgdir}")
        # Copy icon to the DMG directory
        self.logger.debug(f"Setting icon: {basename(self.config.ICON)}")
        volumeicon = join(dmgdir, ".VolumeIcon.icns")
        copy(self.config.ICON, volumeicon)
        self.run_command(["/usr/bin/SetFile", "-c", "icnC", volumeicon], None)
        self.run_command(["/usr/bin/SetFile", "-a", "C", dmgdir], None)
        self.logger.debug(f"Set icon: {basename(self.config.ICON)}")
        # Detach DMG directory
        # A freshly populated image can be claimed briefly by Spotlight
        # or Finder, so `hdiutil detach` intermittently exits 16
        # ("Resource busy"); worse, `hdiutil` can exit non-zero even
        # after a successful ejection. Retry on a real busy state, but
        # only after confirming the volume is still mounted, and force
        # the detach as a last resort.
        for attempt in range(3):
            try:
                self.run_command(
                    ["/usr/bin/hdiutil", "detach", dmgdir],
                    self.logger.info
                )
            except CalledProcessError:
                if not exists(dmgdir):
                    self.logger.debug(
                        f"Volume already detached: {dmgdir}"
                    )
                    break
                if attempt == 2:
                    self.run_command(
                        ["/usr/bin/hdiutil", "detach", "-force", dmgdir],
                        self.logger.info
                    )
                else:
                    self.logger.debug(
                        f"Volume busy, retrying detach: {dmgdir}"
                    )
                    # Back off linearly: 3 s, then 6 s, so a slow
                    # Spotlight index gets more time without slowing
                    # the common early-clear case
                    sleep(3 * (attempt + 1))
        # Convert DMG file to immutable DMG
        self.run_command(
            [
                "/usr/bin/hdiutil", "convert", dmg, "-format", "UDZO", "-o",
                package
            ],
            self.logger.info
        )
        self.logger.debug(f"Built DMG: {package}")
        return package

    def _make_app_from_appdir(self, appdir: str) -> str | int:
        """
        Packages an application directory as a DMG.

        When a certificate and complete notarization credentials are
        configured the bundle is notarized first with `_notarize_app`.
        A non-zero return code from `_notarize_app` is logged and
        returned as-is, and the disk image is not built. Otherwise, the
        disk image is produced by `_build_dmg`.

        :param appdir: Path to app directory
        :type appdir: str
        :return: Package filename or return code
        :rtype: str | int
        """
        self.logger.info(f"Packaging app: {basename(appdir)}")
        # Check if using stored keychain profile for notarization
        uses_keyc = self.is_set("KEYC")
        # Check if using app-specific password for notarization
        uses_apid = all((
            self.is_set("APID"), self.is_set("TMID"), self.is_set("PASS")
        ))
        # Notarize app
        if self.is_set("CERT") and any((uses_keyc, uses_apid)):
            result = self._notarize_app(appdir)
            if result:
                self.logger.error(f"Notarization failed: {basename(appdir)}")
                return result
        # Build DMG
        package = self._build_dmg(appdir)
        self.logger.debug(f"Packaged app: {package}")
        return package

    @staticmethod
    def _sub(pattern: str, repl: str, path: str) -> int:
        """
        Rewrites a PyInstaller spec file so that the value assigned to
        `pattern` becomes `repl`.

        The regular expression matches the text that follows `pattern`
        up to the next comma or closing parenthesis, which is where
        spec file values such as `version=`, `codesign_identity=` or
        `bundle_identifier=` end. The file at `path` is only rewritten
        when the substitution actually changes its contents.

        :param pattern: Pattern to match
        :type pattern: str
        :param repl: String to insert
        :type repl: str
        :param path: Path to file
        :type path: str
        :return: Return code
        :rtype: int
        """
        with open(path, "r", encoding="utf-8") as file:
            contents = file.read()
        # Matches string between `pattern` at the beginning and
        # anything but a comma or close parenthesis at the end
        expr = f"(?<={pattern})[^,)]*"
        # `repr` produces a correctly escaped Python literal, so a
        # quote or backslash in a certificate name, path or ID cannot
        # break out of the string or terminate the statement
        def _quote(_match: Match[str]) -> str:
            return repr(repl)
        updated = sub(expr, _quote, contents)
        if contents != updated:
            with open(path, "w", encoding="utf-8") as file:
                file.write(updated)
        return 0

    def make_app(self) -> str | int:
        """
        Builds the macOS application package.

        In `SPEC` mode the configured spec file is copied, and the
        version, entitlements path, and bundle identifier are rewritten
        into the copy. The signing identity is rewritten as well when
        `CERT` is set. PyInstaller then runs on the copy, which is
        moved into `build`. In script mode the matching options are
        added to `PYI_ARGS` and PyInstaller runs on the target. The
        generated `.app` directory is then packaged with
        `_make_app_from_appdir`. A one-file executable is reported as
        an error with return code `1`.

        :return: Package filename or return code
        :rtype: str | int
        """
        if self.config.MODE == "SPEC":
            basename_spec = basename(self.config.TARGET.removesuffix(".spec"))
            build_spec = join(
                dirname(self.config.TARGET),
                f"{basename_spec}~.spec"
            )
            # Do not write the rewritten spec through a pre-existing
            # symlink placed at the copy path
            if islink(build_spec):
                self.logger.error(
                    f"Refusing to overwrite symlink: {build_spec}"
                )
                return 1
            copy(self.config.TARGET, build_spec)
            BuildMacos._sub("version=", self.config.VERSION, build_spec)
            if self.is_set("CERT"):
                BuildMacos._sub(
                    "codesign_identity=", self.config.CERT, build_spec
                )
            BuildMacos._sub(
                "entitlements_file=", self.config.ENTI, build_spec
            )
            BuildMacos._sub(
                "bundle_identifier=", self.config.ID, build_spec
            )
            result = self.run_pyinstaller(build_spec)
            if result:
                # Do not package a pre-existing `dist` (for example, one
                # kept by --no-clean) when PyInstaller never ran
                return result
            if islink("build"):
                self.logger.error(
                    "Refusing to move the rewritten spec into a "
                    "symlinked directory: build"
                )
                return 1
            move(build_spec, "build")
        else:
            if self.is_set("CERT"):
                self.validate_pyi_arg(
                    ["--codesign-identity"], self.config.CERT
                )
            self.validate_pyi_arg(
                ["--osx-entitlements-file"], self.config.ENTI
            )
            self.validate_pyi_arg(
                ["--osx-bundle-identifier"], self.config.ID
            )
            result = self.run_pyinstaller(self.config.TARGET)
            if result:
                # Do not package a pre-existing `dist` (for example, one
                # kept by --no-clean) when PyInstaller never ran
                return result
        try:
            appdir = glob(join("dist", "*.app"))[0]
        except IndexError:
            self.logger.error(
                "PyInstaller appears to have created a one-file bundled "
                "executable. Be sure to create a one-folder bundle instead."
            )
            return 1
        return self._make_app_from_appdir(appdir)

    def _make_arc_from_appdir(self, appdir: str) -> str:
        """
        Packages an application directory as `<package>-macos.tar.xz`.

        When `LICENSE` is configured the license file is copied into
        `appdir` first, then `shutil.make_archive` is called with the
        `xztar` format.

        :param appdir: Path to app directory
        :type appdir: str
        :return: Package filename
        :rtype: str
        """
        self.logger.info(f"Packaging app: {basename(appdir)}")
        package = f"{self.package}-macos.tar.xz"
        if self.is_set("LICENSE"):
            copy(self.config.LICENSE, appdir)
        self.logger.info("Packaging app into archive")
        make_archive(package.removesuffix(".tar.xz"), "xztar", appdir)
        self.logger.debug(f"Packaged app: {package}")
        return package

    def make_arc(self) -> str | int:
        """
        Builds the macOS archive package.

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
