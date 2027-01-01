from argparse import ArgumentParser

from . import __version__


class ArgParser(ArgumentParser):
    """
    `argparse.ArgumentParser` subclass defining the complete `pydeploy`
    command line.

    The parser always registers the version flag and the options shared
    by all platforms (log level, confirmation, archive mode, packaging
    and identity settings, and the positional `TARGET` option).
    It then adds the option group for `system`: `_add_linux_args` for
    AppImage settings, `_add_macos_args` for signing and notarization
    settings, and `_add_windows_args` for NSIS settings. When `system`
    is `None` or unrecognized, all three groups are added, which is how
    the tests exercise every platform's flags at once.

    :param system: Name of system OS (`Linux`, `Darwin`, or `Windows`)
    :type system: str | None
    """
    def __init__(self, system: str | None=None) -> None:
        """
        Builds the parser with `prog="pydeploy"` and the PyDeployment
        description, then registers the arguments.

        `-v`/`--version` prints the package version, and the universal
        options for logging, confirmation, archiving, packaging,
        identity, icon, license, output, requirements, the virtual
        environment, and the positional `TARGET` are added for every
        system. Finally, the platform-specific `_add_*_args` helper
        selected by `system` is called, falling back to adding all of
        them when `system` is `None` or unrecognized.

        :param system: Name of system OS (`Linux`, `Darwin`, or
            `Windows`)
        :type system: str | None
        """
        super().__init__(
            prog="pydeploy",
            description="PyDeployment - Deploy Python projects with ease"
        )
        # PyDeployment version
        self.add_argument(
            "-v", "--version",
            action="version",
            version=f"PyDeployment {__version__}"
        )
        # Universal arguments
        self.add_argument(
            "--log",
            action="store",
            help="Set the log level",
            dest="LOG",
            choices=("DEBUG", "INFO", "WARNING", "ERROR"),
            default="INFO"
        )
        self.add_argument(
            "-y", "--no-confirm",
            action="store_true",
            help="Do not ask for confirmation",
            dest="NO_CONFIRM",
            default=False
        )
        self.add_argument(
            "--no-clean",
            action="store_true",
            help="Do not clean build artifacts",
            dest="NO_CLEAN",
            default=False
        )
        self.add_argument(
            "--archive",
            action="store_true",
            help="Package as an archive file",
            dest="ARCHIVE",
            default=False
        )
        self.add_argument(
            "-f", "--filename",
            action="store",
            help="Output filename",
            dest="FILENAME",
            default=None
        )
        self.add_argument(
            "-a", "--appname",
            action="store",
            help="Application name",
            dest="APPNAME",
            default=None
        )
        self.add_argument(
            "--id",
            action="store",
            help="Application ID",
            dest="ID",
            default=None
        )
        self.add_argument(
            "--appv", "--app-version",
            action="store",
            help="Application version",
            dest="VERSION",
            default=None
        )
        self.add_argument(
            "--author",
            action="store",
            help="Author",
            dest="AUTHOR",
            default=None
        )
        self.add_argument(
            "--publisher",
            action="store",
            help="Publisher",
            dest="PUBLISHER",
            default=None
        )
        self.add_argument(
            "-d", "--description",
            action="store",
            help="Application description",
            dest="DESCRIPTION",
            default=None
        )
        self.add_argument(
            "--pyi-version",
            action="store",
            help="PyInstaller version to be used",
            dest="PYI_VERSION",
            default=None
        )
        self.add_argument(
            "-i", "--icon",
            action="store",
            help="Path to icon file",
            dest="ICON",
            default=None
        )
        self.add_argument(
            "-l", "--license",
            action="store",
            help="Path to license file",
            dest="LICENSE",
            default=None
        )
        self.add_argument(
            "-o", "--outdir",
            action="store",
            help="Path to output directory",
            dest="OUTDIR",
            default=None
        )
        self.add_argument(
            "-r", "--requirements",
            action="store",
            help="Path to pip requirements file",
            dest="REQUIREMENTS",
            default=None
        )
        self.add_argument(
            "--venv",
            action="store",
            help="Path to Python virtual environment",
            dest="VENV",
            default=None
        )
        # Positional argument for the spec file
        self.add_argument(
            "TARGET",
            action="store",
            nargs="*",
            help="Path to Python file(s) or PyInstaller spec file"
        )
        # Add OS-specific arguments
        match system:
            case "Linux":
                self._add_linux_args()
            case "Darwin":
                self._add_macos_args()
            case "Windows":
                self._add_windows_args()
            case _:
                # Add all arguments for testing
                self._add_linux_args()
                self._add_macos_args()
                self._add_windows_args()

    def _add_linux_args(self) -> None:
        """
        Registers the options used when bundling for Linux AppImages.

        `--appdata` takes the AppStream metadata file, `--appimagetool`
        the path to the appimagetool binary, and `--runtime-file` the
        path to the AppImage runtime. Each is stored under its
        upper-case destination name with a default of `None` so the
        build class can substitute its bundled copy.
        """
        self.add_argument(
            "--appdata",
            action="store",
            help="Path to AppStream metadata file",
            dest="APPDATA",
            default=None
        )
        self.add_argument(
            "--appimagetool",
            action="store",
            help="Path to appimagetool",
            dest="APPIMAGETOOL",
            default=None
        )
        self.add_argument(
            "--runtime-file",
            action="store",
            help="Path to AppImage runtime",
            dest="RUNTIME_FILE",
            default=None
        )

    def _add_macos_args(self) -> None:
        """
        Registers the options used for macOS bundles, code signing,
        and notarization.

        These cover the entitlements file (`-E`/`--enti`/
        `--entitlements`), the signing certificate (`-C`/`--cert`/
        `--certificate`), the keychain profile (`-K`/`--keyc`/
        `--keychain-profile`), the Apple ID (`-A`/`--apid`/
        `--apple-id`), the team ID (`-T`/`--tmid`/`--team-id`), and
        the app-specific password (`-P`/`--pass`/`--password`). The
        values are stored as `ENTI`, `CERT`, `KEYC`, `APID`, `TMID`,
        and `PASS`, defaulting to `None`.
        """
        self.add_argument(
            "-E", "--enti", "--entitlements",
            action="store",
            help="Path to entitlements file",
            dest="ENTI",
            default=None
        )
        self.add_argument(
            "-C", "--cert", "--certificate",
            action="store",
            help="Common Name of Certificate",
            dest="CERT",
            default=None
        )
        self.add_argument(
            "-K", "--keyc", "--keychain-profile",
            action="store",
            help="Name of stored Keychain Profile",
            dest="KEYC",
            default=None
        )
        self.add_argument(
            "-A", "--apid", "--apple-id",
            action="store",
            help="Apple ID",
            dest="APID",
            default=None
        )
        self.add_argument(
            "-T", "--tmid", "--team-id",
            action="store",
            help="Team ID",
            dest="TMID",
            default=None
        )
        self.add_argument(
            "-P", "--pass", "--password",
            action="store",
            help="App-specific Password",
            dest="PASS",
            default=None
        )

    def _add_windows_args(self) -> None:
        """
        Registers the options used when building Windows installers.

        `--nsis` accepts the NSIS template script and is stored as
        `NSIS`; `--makensis` accepts the `makensis` binary and is
        stored as `MAKENSIS`. Both default to `None`, letting
        `BuildWindows` fall back to the copies bundled with
        PyDeployment.
        """
        self.add_argument(
            "--nsis",
            action="store",
            help="Path to NSIS template file",
            dest="NSIS",
            default=None
        )
        self.add_argument(
            "--makensis",
            action="store",
            help="Path to makensis binary",
            dest="MAKENSIS",
            default=None
        )
