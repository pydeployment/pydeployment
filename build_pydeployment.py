from argparse import ArgumentParser
from glob import glob
from os.path import dirname, join
from shutil import rmtree
from sys import exit
from venv import create
from src.pydeployment import PYEXE, run_command
from src.pydeployment.logger import logger


class BuildPyDeployment:
    """
    Driver that builds PyDeployment's own pip distribution.

    It parses its command-line options. Then, it creates a throwaway
    virtual environment inside the source tree and installs the `build`
    tool into it. After, it runs `python -m build` to produce the sdist
    and wheel in the output directory, and optionally removes the
    intermediate `build` and `src/*.egg-info` directories afterward.
    """
    def __init__(self) -> None:
        """
        Parses the script's options and prepares the build context.

        The parsed arguments are stored in `self.args`, `self.logger`
        is set to the shared PyDeployment logger with the requested log
        level applied, and `self.srcdir` records the repository root,
        that is the directory containing this script.
        """
        parser = BuildPyDeployment._set_up_parser()
        self.args = parser.parse_args()
        self.logger = logger
        self.logger.setLevel(self.args.LOG)
        self.srcdir = dirname(__file__)

    @staticmethod
    def _set_up_parser() -> ArgumentParser:
        """
        Creates and returns the argument parser for this script.

        It accepts `--log` (level with `DEBUG`, `INFO`, `WARNING` and
        `ERROR` choices, default `INFO`), `--no-clean` (keep the
        intermediate build directories) and `-o`/`--outdir` (output
        directory for the built distributions, default `dist`).

        :return: Argument parser
        :rtype: argparse.ArgumentParser
        """
        parser = ArgumentParser(
            prog="build_pydeployment.py",
            description="Build PyDeployment"
        )
        parser.add_argument(
            "--log",
            action="store",
            help="Set the log level",
            dest="LOG",
            choices=("DEBUG", "INFO", "WARNING", "ERROR"),
            default="INFO"
        )
        parser.add_argument(
            "--no-clean",
            action="store_true",
            help="Do not clean build artifacts",
            dest="NO_CLEAN",
            default=False
        )
        parser.add_argument(
            "-o", "--outdir",
            action="store",
            help="Path to output directory",
            dest="OUTDIR",
            default="dist"
        )
        return parser

    def _run_command(self, cmd: list[str]) -> int:
        """
        Runs a command and forwards its output to the logger.

        The command is logged at debug level first, then each line
        yielded by the module-level `run_command` generator is logged
        at info level with trailing whitespace stripped.

        :param cmd: Command to run
        :type cmd: list[str]
        :return: Return code
        :rtype: int
        """
        self.logger.debug(cmd)
        for line in run_command(cmd):
            self.logger.info(line.rstrip())
        return 0

    def _set_up_venv(self) -> int:
        """
        Creates the virtual environment used to build the project.

        The environment is created at `build` inside `self.srcdir` with
        pip and upgraded dependencies, its interpreter path is stored
        in `self.py`, and the `build` package is installed into it with
        pip.

        :return: Return code
        :rtype: int
        """
        venv = join(self.srcdir, "build")
        self.logger.info(f"Setting up virtual environment: {venv}")
        self.py = join(venv, PYEXE)
        create(venv, clear=True, with_pip=True, upgrade_deps=True)
        self.logger.debug(f"Installing pip dependency: build")
        # self._run_command(f"{self.py} -m pip install build")
        self._run_command([self.py, "-m", "pip", "install", "build"])
        self.logger.debug(f"Set up virtual environment: {venv}")
        return 0

    def _build_pip(self) -> int:
        """
        Builds the sdist and wheel for the source tree.

        `python -m build` is run with the project-build virtual
        environment's interpreter, writing its output to
        `self.args.OUTDIR`.

        :return: Return code
        :rtype: int
        """
        self.logger.info("Building pip project")
        self._run_command(
            [self.py, "-m", "build", "-o", self.args.OUTDIR, self.srcdir]
        )
        self.logger.debug("Built pip project")
        return 0

    def _clean(self) -> int:
        """
        Removes the intermediate artifacts created by the build.

        Both the `build` directory under `self.srcdir` and any
        `src/*.egg-info` directories are deleted, with each removal
        logged at debug level.

        :return: Return code
        :rtype: int
        """
        builddirs = (
            join(self.srcdir, "build"),
            glob(join(self.srcdir, join("src", "*.egg-info")))[0]
        )
        for builddir in builddirs:
            self.logger.debug(f"Removing {builddir}")
            rmtree(builddir)
            self.logger.debug(f"Removed {builddir}")
        return 0

    def main(self) -> int:
        """
        Runs the full self-build sequence.

        The virtual environment is set up, the pip distributions are
        built, and the intermediate directories are cleaned unless
        `--no-clean` was given. Success is logged and `0` returned; `1`
        is returned as soon as one of the steps fails.

        :return: Return code
        :rtype: int
        """
        result = self._set_up_venv()
        if result:
            return 1
        result = self._build_pip()
        if result:
            return 1
        if not self.args.NO_CLEAN:
            self.logger.debug("Removing build directories")
            result = self._clean()
            if result:
                return 1
            self.logger.debug("Removed build directories")
        self.logger.info("PyDeployment built successfully")
        return 0


if __name__ == "__main__":
    bd = BuildPyDeployment()
    exit(bd.main())
