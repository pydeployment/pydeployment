from pathlib import PosixPath


class TmpFile:
    """
    Callable helper bound to a pytest `tmp_path` directory.

    Calling it creates a subdirectory and, optionally, a small Python
    file inside that subdirectory, and returns their paths, so tests
    can obtain throw-away targets, configuration paths and directories
    without touching the repository.

    :param tmp_path: Temporary path
    :type tmp_path: pathlib.PosixPath
    """
    def __init__(self, tmp_path: PosixPath) -> None:
        """
        Stores the pytest `tmp_path` directory.

        Every directory and file created by later calls to `call` is
        placed inside this path.

        :param tmp_path: Temporary path
        :type tmp_path: pathlib.PosixPath
        """
        self._tmp_path = tmp_path

    def __call__(
            self,
            dir_: str = "tmp",
            path: str | None = None
        ) -> tuple:
        """
        Creates a temporary directory and, optionally, a file inside
        it.

        The directory `dir_` is created under the stored temporary
        path. When `path` is given, a file of that name containing
        `print()` is written so the file is valid Python, and
        `(str(dir_path), str(file_path))` is returned; when `path` is
        `None`, a one-element tuple `(str(dir_path),)` is returned
        because no file was created.

        :param dir_: Directory name
        :type dir_: str
        :param path: File name
        :type path: str | None
        :return: Tuple of directory and file path if it exists
        :rtype: tuple
        """
        d = self._tmp_path / dir_
        d.mkdir()
        if path:
            p = d / path
            p.write_text("print()", encoding="utf-8")
            return str(d), str(p)
        else:
            return (str(d),)
