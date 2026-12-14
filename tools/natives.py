#!/usr/bin/env python3
"""给 Linux natives jar 打 9 字节补丁：把 XIM 的 "@im=none" 抹成空串。

LWJGL2 在打开输入法前硬编码 `XSetLocaleModifiers("@im=none")`，导致 XOpenIM
拿不到任何输入法。该字符串在 liblwjgl*.so 里各出现一次，原地清零即等价于
`XSetLocaleModifiers("")`。

用法：
    tools/natives.py                    # 处理 TARGETS 里的全部版本线
    tools/natives.py 2.9.4-nightly-20150209
    tools/natives.py --jar <官方 natives jar>
"""

from __future__ import annotations

import json
import pathlib
import sys
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from build import OUT, TARGETS, official_natives_linux, sha1, update_manifest

MARKER = b"@im=none\x00"
LIBS = ("liblwjgl.so", "liblwjgl64.so")


def patch_library(blob: bytes, name: str) -> bytes:
    hits = blob.count(MARKER)
    if hits != 1:
        raise SystemExit(f"{name}: 期望 @im=none 恰好出现 1 次，实际 {hits} 次")
    offset = blob.index(MARKER)
    print(f"  {name}: 偏移 {offset} 抹 9 字节")
    return blob[:offset] + b"\x00" * len(MARKER) + blob[offset + len(MARKER) :]


def build(target: str, jar_override: str | None) -> dict:
    source = official_natives_linux(target, jar_override)
    OUT.mkdir(exist_ok=True)
    output = OUT / f"lwjgl-platform-{target}-ime-fix-natives-linux.jar"

    changed = 0
    with zipfile.ZipFile(source) as archive, zipfile.ZipFile(output, "w") as patched:
        for entry in archive.infolist():
            data = archive.read(entry)
            if entry.filename in LIBS:
                data = patch_library(data, entry.filename)
                changed += 1
            patched.writestr(entry, data)

    if changed == 0:
        raise SystemExit(f"{source.name}: 没有找到 liblwjgl*.so，natives jar 结构不符")

    print(f"{output.name}: {output.stat().st_size} 字节, sha1 {sha1(output)}")
    return {
        "target": target,
        "artifact": output.name,
        "platform": "linux",
        "size": output.stat().st_size,
        "sha1": sha1(output),
    }


def main(argv: list[str]) -> int:
    targets = [arg for arg in argv if not arg.startswith("--") and arg in TARGETS]
    jar_override = None
    if "--jar" in argv:
        position = argv.index("--jar")
        if position + 1 == len(argv):
            raise SystemExit("--jar 后面缺少路径")
        jar_override = argv[position + 1]
    if not targets:
        targets = list(TARGETS)

    report = []
    for target in targets:
        print(f"== {target}")
        report.append(build(target, jar_override))

    print(json.dumps(report, ensure_ascii=False, indent=2))
    update_manifest(report)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
