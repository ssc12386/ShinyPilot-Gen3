"""Create a writable mGBA source run directory. No game or save is copied."""
import argparse
import importlib.util
from pathlib import Path
import shutil
import tempfile

from pack import stage

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('core', type=Path, help='Directory with pilot-mgba.exe and mgba_libretro.dll')
    parser.add_argument('output', type=Path, help='New directory outside the source tree, or build/app')
    parser.add_argument('--assets', type=Path, help='Optional directory with jp/assets and us/assets')
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Use a new directory to protect any existing progress.')
    for file in ('pilot-mgba.exe', 'mgba_libretro.dll'):
        if not (args.core / file).is_file():
            parser.error('Build the native components first. See mgba/README.md.')
    spec = importlib.util.spec_from_file_location('builder', ROOT / 'packaging/build_local.py')
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    with tempfile.TemporaryDirectory() as temp:
        # Reuse exactly the transformations and file selection of the EXEs.
        files = {name: path for path, name in builder.files(args.assets or Path(temp), False)
                 if not name.startswith('runtime/')}
        prepared = stage(files, args.core, Path(temp))
        args.output.mkdir(parents=True)
        for name, source in prepared.items():
            dest = args.output / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest)
    print('Ready:', args.output / 'run.py')


if __name__ == '__main__':
    main()
