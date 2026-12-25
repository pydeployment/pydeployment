from platform import system
from sys import exit

from .build_config import BuildConfig
from .build_linux import BuildLinux
from .build_macos import BuildMacos
from .build_windows import BuildWindows


def main() -> int:
    """
    Entry point for the pydeploy command. Detects the host operating
    system, loads and validates the build configuration through
    BuildConfig, and returns the configuration's error code immediately
    if it is an int instead of a namespace. Otherwise, instantiates the
    platform build subclass (BuildMacos, BuildWindows or BuildLinux as
    the fallback) with that configuration and returns the code produced
    by its run method.

    :return: Return code
    :rtype: int
    """
    system_ = system()
    build_config = BuildConfig(system_)
    config = build_config.get_config()
    if isinstance(config, int):
        return config
    match system_:
        case "Darwin":
            build = BuildMacos(config)
        case "Windows":
            build = BuildWindows(config)
        case _:
            build = BuildLinux(config)
    return build.run()


if __name__ == "__main__":
    exit(main())
