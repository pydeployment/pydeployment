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
# Sensitive keys
SENSITIVE_KEYS = ("CERT", "KEYC", "APID", "TMID", "PASS")
# Sensitive flags
SENSITIVE_FLAGS = (
    "--certificate", "--keychain-profile", "--apple-id", "--team-id",
    "--password", "--cert", "--keyc", "--apid", "--tmid", "--pass",
    "-C", "-K", "-A", "-T", "-P", "--codesign-identity", "--key"
)
# Short, single-dash flags whose value may be glued on: -Psecret
SHORT_FLAGS = tuple(
    flag for flag in SENSITIVE_FLAGS
    if len(flag) == 2 and flag.startswith("-") and not flag.startswith("--")
)
# Long flags, used to match argparse-style abbreviations (--passw for
# --password)
LONG_FLAGS = tuple(
    flag for flag in SENSITIVE_FLAGS if flag.startswith("--")
)


def _is_sensitive_flag(token: str) -> bool:
    """
    Check whether a token names a sensitive flag. Matches an exact flag or
    a long-option abbreviation of one, as accepted by argparse/PyInstaller.
    Glued short flags (-Psecret) are deliberately not matched here; they
    are handled separately.

    :param token: Flag token (without any `=value` part)
    :type token: str
    :return: True if the token names a sensitive flag
    :rtype: bool
    """
    if token in SENSITIVE_FLAGS:
        return True
    # argparse allows long options to be abbreviated to a unique prefix
    return (
        token.startswith("--") and len(token) > 2 and
        any(flag.startswith(token) for flag in LONG_FLAGS)
    )


def redact_command(cmd: list[object]) -> list[str]:
    """
    Redact sensitive values from a command line. The value of any flag
    listed in `SENSITIVE_FLAGS` is replaced with `***`. The following
    forms are supported (`-O` stands for any single-letter sensitive
    flag, `--option` for a long one):

    --option arg    the following argument is masked
    --option=arg    the value after `=` is masked
    -O arg          the following argument is masked
    -O=arg          the value after `=` is masked
    -Oarg           the value glued to the single-letter flag is masked

    Matching is case-sensitive, so `--Password` is not redacted. Short
    flags must match exactly (`-Path` is treated as `-P` with the glued
    value `ath`). Long flags also match any prefix of a sensitive long
    flag, as accepted by argparse and PyInstaller: `--passw=secret` and
    `--passw secret` are redacted like `--password`. A prefix match
    only applies to the flag name being a prefix of a sensitive flag,
    so an unrelated long option such as `--config` is left alone.

    Every argument is converted to `str` before matching. The input
    list is not modified; a redacted copy is returned.

    :param cmd: Command
    :type cmd: list[object]
    :return: Redacted copy of the command
    :rtype: list[str]
    """
    args = [str(arg) for arg in cmd]
    redacted = list(args)
    # Indices whose value was produced by a preceding flag
    masked: set[int] = set()
    for i, arg in enumerate(args):
        # Skip tokens already masked as the value of a preceding flag,
        # unless the token is itself a sensitive flag (then its value
        # still needs masking, e.g. "-K --apple-id --team-id")
        if i in masked and not _is_sensitive_flag(arg):
            continue
        name, sep, _ = arg.partition("=")
        if sep and _is_sensitive_flag(name):
            # --password=secret, --passw=secret, -P=secret
            redacted[i] = f"{name}=***"
        elif _is_sensitive_flag(arg):
            # --password secret, --passw secret, -P secret
            if i + 1 < len(args):
                redacted[i + 1] = "***"
                masked.add(i + 1)
        else:
            # -Psecret
            for short_flag in SHORT_FLAGS:
                if arg.startswith(short_flag) and len(arg) > len(short_flag):
                    redacted[i] = f"{short_flag}***"
                    break
    return redacted


def run_command(cmd: list[str], **kwargs: object) -> Iterator[str]:
    """
    Runs cmd through subprocess.Popen with shell=False, stdout piped
    and decoded as text, forwarding every keyword argument to Popen.
    Yields each line of stdout as it is produced so callers can log
    output incrementally. When the process ends the pipe is closed and,
    if the exit status is non-zero, subprocess.CalledProcessError is
    raised with the command redacted by redact_command so that secrets
    never appear in the traceback or log.

    :param cmd: Command
    :type cmd: list[str]
    :param kwargs: Keyword arguments to pass to `subprocess.Popen`
    :type kwargs: object
    :return: Output line
    :rtype: Iterator[str]
    """
    process = Popen(cmd, stdout=PIPE, shell=False, text=True, **kwargs)
    for line in iter(process.stdout.readline, ""):
        yield line
    process.stdout.close()
    return_code = process.wait()
    if return_code:
        raise CalledProcessError(return_code, redact_command(cmd))
