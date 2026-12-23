#!/usr/bin/env python3
"""Configure a disposable sheng checkout for the tablet's full 1 TB userdata partition."""
import argparse
from pathlib import Path
import tomllib

DEVICE = Path(__file__).resolve().parents[1]
SELECTOR = 'static const char wanted[] = "userdata";'
FIRST_LBA = 3094592
LAST_LBA = 257745914
DATA_GIB = 900


def configure(device, os_name, page_size):
    path = device / "board.toml"
    text = path.read_text()
    board = tomllib.loads(text)
    layout = board["userdata"]
    if (layout["first_lba"], layout["last_lba"], layout["lba_bytes"]) != (FIRST_LBA, LAST_LBA, 4096):
        raise ValueError("Expected the sheng 1 TB userdata layout")
    ipad = os_name == "ipados27"
    profile = "ipados-27.0.1-24A446" if ipad else "macos-27.3-26C5035r"
    config = "sheng_ipados27" if ipad else "sheng_macos"
    if page_size == "4k":
        config += "_4k"
    defconfig = config + "_defconfig"
    if not (device / "configs" / defconfig).is_file():
        raise ValueError(f"Missing {defconfig}")
    # All commands, including policy preparation, must resolve the same tree.
    previous = board["package"]["defconfig"][profile]
    text = text.replace(f'"{profile}" = "{previous}"', f'"{profile}" = "{defconfig}"')
    if ipad:
        # build-boot-runtime.py takes this from the board's runtime request.
        text = text.replace("data_gib = 900\n", "data_gib = 900\n", 1)
    board = tomllib.loads(text)
    selected = board if ipad else board["os_overrides"][profile]
    if board["package"]["defconfig"][profile] != defconfig:
        raise ValueError("Unexpected defconfig selection")
    if ipad and selected["payload"]["runtime"]["data_gib"] != DATA_GIB:
        raise ValueError("Unexpected iPadOS Data size")
    target = device / "drivers/ShengUfs/RootLayout.h"
    driver = target.read_text()
    if driver.count(SELECTOR) != 1 or driver.count("static const char wanted[]") != 1:
        raise ValueError("Expected the original userdata partition selector")
    path.write_text(text, newline="\n")
    return {"os_arg": "27" if ipad else "macos-27", "defconfig": defconfig,
            "work_dir": f"UniXNU/out/sheng/{profile}/{config}"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--os", choices=("ipados27", "macos27"), default="macos27")
    parser.add_argument("--page-size", choices=("16k", "4k"), default="16k")
    args = parser.parse_args()
    for key, value in configure(DEVICE, args.os, args.page_size).items():
        print(f"{key}={value}")
