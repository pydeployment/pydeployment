from pathlib import PosixPath


class TmpFile:
    """
    Callable that creates a temporary directory and optionally a file
    in it

    :param tmp_path: Temporary path
    :type tmp_path: pathlib.PosixPath
    """
    def __init__(self, tmp_path: PosixPath) -> None:
        """
        Constructor
        """
        self._tmp_path = tmp_path

    def __call__(
            self,
            dir_: str = "tmp",
            path: str | None = None
        ) -> tuple:
        """
        Create a temporary directory and optionally a file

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
