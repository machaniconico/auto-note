from dataclasses import dataclass
from logging import Logger
from pathlib import Path


@dataclass(frozen=True)
class ApiContext:
    project_dir: Path
    logger: Logger
