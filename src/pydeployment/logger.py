from logging import Formatter, getLogger, StreamHandler
from sys import stdout

logger = getLogger("PyDeployment")
logger.setLevel("INFO")
_handler = StreamHandler(stdout)
_handler.setFormatter(Formatter("%(name)s: %(levelname)s: %(message)s"))
logger.addHandler(_handler)
