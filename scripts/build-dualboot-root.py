#!/usr/bin/env python3
"""Build the dedicated unixnu image without publishing userdata flash instructions."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import struct
import subprocess
import sys

DEVICE = Path(__file__).resolve().parents[1]
GIB = 1 << 30
CAPACITY = 254651323 * 4096
DATA_GIB = 900


def check_layout(seed, root_bytes, capacity):
    with seed.open('rb') as stream:
        magic, version, block, size = struct.unpack('<8sIIQ', stream.read(24))
    if (magic, version, block, size) != (b'DBRDISK1', 1, 4096, DATA_GIB * GIB):
        raise ValueError('Expected a packed 900 GiB Data seed')
    # Match seed-data-grow.py and ShengUfs: store header, bitmap, 4 MiB guard and log.
    bitmap = (size // block + 8 * block - 1) // (8 * block)
    required = root_bytes + size + (1 + bitmap + 1024) * block + GIB
    if capacity != CAPACITY or not root_bytes or root_bytes % block or required > capacity:
        raise ValueError(f'Invalid unixnu layout: need {required} bytes in {capacity}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--os', choices=('27', 'macos-27'), required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(Path.cwd() / 'scripts'))
    from unixnu import userdata
    from unixnu.cli import parser as cli_parser
    from unixnu.config import Context

    ctx = Context(cli_parser().parse_args(['build', 'userdata', '-D', str(DEVICE), '--os', args.os]))
    spec = ctx.board['userdata']
    names = [window['name'] for window in spec['windows']]
    ctx.args.object = [f'{name}.vroot={ctx.tree}/build/verified-root-{name}/hashes.bin' for name in names]
    # The shared builder prints a generic userdata command. Keep it out of dual-boot logs.
    output = io.StringIO()
    try:
        with contextlib.redirect_stdout(output):
            image = userdata.build(ctx)
    finally:
        for line in output.getvalue().splitlines():
            if 'fastboot flash' not in line:
                print(line)
    report = image.with_suffix('.json')
    data = json.loads(report.read_text())
    data.pop('flash_command', None)
    if data['image_bytes'] != image.stat().st_size:
        raise ValueError('Unexpected root image length')
    check_layout(ctx.work / 'runtime/data.dbr', data['image_bytes'], data['userdata_bytes'])
    if ([w['name'] for w in data['windows']] != names or
            [o['name'] for o in data['objects']] != [f'{n}.vroot' for n in names]):
        raise ValueError('Root windows and policy tables do not match the selected profile')
    data.update(partition='userdata', os_profile=ctx.work.parent.name, data_gib=DATA_GIB)
    if args.os == '27':
        # FILL the entire tail to clear the old macOS store, including its header.
        sparse = image.with_name('userdata-ipados27-1tb.sparse.img')
        subprocess.run([sys.executable, DEVICE / 'scripts/make-userdata-full.py',
                        '--raw', image, str(CAPACITY), sparse], check=True)
        data.update(sparse_image=sparse.name, expanded_bytes=CAPACITY)
    report.write_text(json.dumps(data, indent=2) + '\n')


if __name__ == '__main__':
    main()
