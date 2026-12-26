from logging import INFO, Logger, StreamHandler

from pytest import mark


@mark.order(2)
def test_logger(logger: Logger) -> None:
    """
    Checks the configuration of the shared PyDeployment logger.

    The logger must be named `PyDeployment`, report the effective level
    `INFO`, use a `StreamHandler` as its first handler, and format
    messages as `%(name)s: %(levelname)s: %(message)s`.

    :param logger: Build logger
    :type logger: logging.Logger
    """
    name = logger.name
    handler = logger.handlers[0]
    formatter = handler.formatter
    assert formatter is not None
    fmt = formatter._fmt
    assert logger.getEffectiveLevel() == INFO
    assert name == "PyDeployment"
    assert isinstance(handler, StreamHandler)
    assert fmt == "%(name)s: %(levelname)s: %(message)s"
