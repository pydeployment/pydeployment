from collections.abc import Iterator
from os.path import join
from platform import python_compiler
from subprocess import CalledProcessError, PIPE, Popen

# PyDeployment version
__version__ = "1.4.0"
# Default version of PyInstaller. Can be set to a specific value if
# PyDeployment breaks using a future version. When set to None, the
# latest version of PyInstaller is used.
PYI_VERSION = "6.22.3"
# Python executable path
if python_compiler()[:3] == "MSC":
    PYEXE = join("Scripts", "python")
else:
    PYEXE = join("bin", "python3")
# Linux desktop file keys
LINUX_DESKTOP_KEYS = (
    "Type", "Version", "Name", "GenericName", "NoDisplay", "Comment", "Icon",
    "Hidden", "OnlyShowIn", "DBusActivatable", "TryExec", "Exec", "Path",
    "Terminal", "Actions", "MimeType", "Categories", "Implements", "Keywords",
    "StartupNotify", "StartupWMClass", "URL", "PrefersNonDefaultGPU",
    "SingleMainWindow", "X-AppImage-Version"
)
# Build option display order
DISPLAY_ORDER = (
    "NO_CONFIRM", "NO_CLEAN", "ARCHIVE", "FILENAME", "APPNAME", "ID",
    "VERSION", "AUTHOR", "PUBLISHER", "DESCRIPTION", "PYI_VERSION", "ICON",
    "LICENSE", "OUTDIR", "REQUIREMENTS", "VENV", "APPDATA", "APPIMAGETOOL",
    "RUNTIME_FILE", *LINUX_DESKTOP_KEYS, "ENTI", "CERT", "KEYC", "APID",
    "TMID", "PASS", "NSIS", "MAKENSIS", "TARGET", "PYI_ARGS"
)


def run_command(cmd: list[str], **kwargs: object) -> Iterator[str]:
    """
    Generator function yielding command outputs

    :param cmd: Command
    :type cmd: list[str]
    :param kwargs: Keyword arguments to pass to `subprocess.Popen`
    :type kwargs: object
    :return: Output line
    :rtype: Iterator[str]
    """
    process = Popen(cmd, stdout=PIPE, shell=False, text=True,  **kwargs)
    for line in iter(process.stdout.readline, ""):
        yield line
    process.stdout.close()
    return_code = process.wait()
    if return_code:
        raise CalledProcessError(return_code, cmd)
