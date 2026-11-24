"""Pinned upstream build → project-local literal credits → recompile → upstream QC elsewhere."""
import os
from pathlib import Path
import subprocess
import sys
from studio_core.ebooks import ENGINE,TYPST
from studio_core.ebook_personalize import personalize


def main():
    directory=Path(sys.argv[1]).resolve()
    result=subprocess.run([sys.executable,str(ENGINE/'scripts/build.py'),str(directory)],stdin=subprocess.DEVNULL)
    if result.returncode:return result.returncode
    personalize(directory)
    args=[str(TYPST),'compile','--root',str(directory),'--font-path',str(ENGINE/'assets/fonts'),
          '--ignore-system-fonts',str(directory/'typeset/main.typ'),str(directory/'draft/book.pdf')]
    return subprocess.run(args,stdin=subprocess.DEVNULL).returncode


if __name__=='__main__':sys.exit(main())
