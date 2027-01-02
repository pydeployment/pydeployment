from collections.abc import Iterator
from os.path import join
from platform import python_compiler
from subprocess import CalledProcessError, PIPE, Popen

# PyDeployment version
__version__ = "1.4.0"
# Pinned version of PyInstaller. Can be set to a specific value if
# PyDeployment breaks using a future version. When set to `None`, the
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
    Check whether a token names a sensitive flag. Called by
    `redact_command` to decide whether a command-line token is a flag
    whose value must be hidden.

    A token is treated as sensitive when it matches one of the
    following forms (`-O` stands for any single-letter sensitive flag,
    `--option` for a long one):

    `--option`    an entry of `SENSITIVE_FLAGS` matches exactly
    `-O`          an entry of `SENSITIVE_FLAGS` matches exactly
    `--opt`       a long option that is a prefix of an entry of
                  `LONG_FLAGS`

    Matching is case-sensitive, so `--Password` is not redacted. Prefix
    matching only applies to long options: the token must start with
    `--` and be longer than two characters, and it must be a prefix of
    a sensitive long flag, as accepted by argparse and PyInstaller.
    `--passw` therefore names `--password`, while an unrelated long
    option such as `--config` is left alone. Short flags must match
    exactly.

    Glued short flags such as `-Psecret` are deliberately not matched
    here, because the token then carries its value; `redact_command`
    detects and masks that form separately. The token must also have
    any `=value` part already removed before it is passed in, which is
    what `redact_command` does with `partition("=")` before calling
    this helper.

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


def redact_command(cmd: list) -> list[str]:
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
    :type cmd: list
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
            # argparse accepts clustered short options (`-yPsecret`,
            # `-yP secret`): each character is an option, and the first
            # one taking a value gets the rest of the token or the next
            # argument. Walk the cluster so a sensitive short flag is
            # found even when it is not the first character
            if (
                    arg.startswith("-") and not arg.startswith("--") and
                    len(arg) > 2
            ):
                for pos in range(1, len(arg)):
                    flag = f"-{arg[pos]}"
                    if flag not in SHORT_FLAGS:
                        continue
                    if pos == len(arg) - 1:
                        # `-yP secret`: the value is the next argument
                        if i + 1 < len(args):
                            redacted[i + 1] = "***"
                            masked.add(i + 1)
                    else:
                        # `-yPsecret`: the rest of the token is the
                        # value
                        redacted[i] = f"{arg[:pos + 1]}***"
                    # The first sensitive short flag consumes the rest
                    # of the token (or the next argument); later
                    # characters are part of that value and must not be
                    # re-read as flags
                    break
    return redacted


def run_command(cmd: list[str], **kwargs: object) -> Iterator[str]:
    """
    Generator that runs `cmd` and yields its standard output line by
    line.

    `cmd` is launched through `subprocess.Popen` with `shell=False`,
    stdout piped and opened in text mode, and every keyword argument in
    `kwargs` is forwarded to `Popen`. Lines are yielded as they are
    produced so callers can log build output incrementally; once the
    process ends the pipe is closed. If the exit status is non-zero,
    `subprocess.CalledProcessError` is raised. Its command has been
    passed through `redact_command`, so sensitive argument values
    never reach logs or tracebacks.

    Because the function is a generator, the command is not checked
    until iteration begins: an empty `cmd` raises `ValueError` on the
    first line requested, not when the generator is created. Checking
    explicitly keeps the failure the same on every platform, rather
    than depending on how `Popen` reacts to an empty argument list
    (`IndexError` on POSIX, `OSError` on Windows).

    :param cmd: Command
    :type cmd: list[str]
    :param kwargs: Keyword arguments to pass to `subprocess.Popen`
    :type kwargs: object
    :return: Output line
    :rtype: Iterator[str]
    :raises ValueError: If `cmd` is empty
    :raises CalledProcessError: If the exit status is non-zero
    """
    # An empty command cannot be executed; reject it explicitly so the
    # error is the same on every platform instead of depending on how
    # Popen happens to fail (IndexError on POSIX, OSError on Windows).
    if not cmd:
        raise ValueError("cmd must not be empty")
    process = Popen(cmd, stdout=PIPE, shell=False, text=True, **kwargs)
    for line in iter(process.stdout.readline, ""):
        yield line
    process.stdout.close()
    return_code = process.wait()
    if return_code:
        raise CalledProcessError(return_code, redact_command(cmd))
