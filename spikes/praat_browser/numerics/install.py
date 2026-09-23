"""Select the numerical diagnostic in a separately prepared browser probe site."""

import argparse
import shutil
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("site", type=Path)
args = parser.parse_args()
if not (args.site / "runtime/manifest.json").is_file():
    raise ValueError("Prepare a separate probe site with an owned runtime first")
shutil.copyfile(Path(__file__).with_name("diagnostics.py"), args.site / "suite.py")
