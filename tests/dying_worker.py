"""A stand-in for one document's conversion that kills its worker process on "dies.pdf".

It is a module of its own so that a spawned worker can import it: convert_many starts its
workers with "spawn", which runs a function by importing the module that defines it.
"""

import os
from pathlib import Path

from reflow.convert import DocResult


def convert_or_die(pdf: Path, out_dir: Path, *_) -> DocResult:
    if pdf.name == "dies.pdf":
        os._exit(1)
    return DocResult(pdf, out_dir)
