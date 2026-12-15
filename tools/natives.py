#!/usr/bin/env python3
"""生成打过补丁的 Linux / Windows natives jar。

Linux：把 XIM 的 "@im=none" 抹成空串。LWJGL2 在打开输入法前硬编码
`XSetLocaleModifiers("@im=none")`，导致 XOpenIM 拿不到任何输入法。该字符串在
liblwjgl*.so 里各出现一次，原地清零即等价于 `XSetLocaleModifiers("")`；再用 gcc
编译 native/linux/ 下的辅助库，把 liblwjgl2_ime_fix.so / liblwjgl2_ime_fix64.so
放进 natives jar，供 Java 侧调用 XSetICFocus / XUnsetICFocus 切换 XIC 焦点。

Windows：用 mingw-w64 交叉编译 native/windows/ 下的辅助库，把
lwjgl2_ime_fix.dll / lwjgl2_ime_fix64.dll 输出到 out/ 并放进 natives jar，
供 Java 侧调用 ImmAssociateContext 切换窗口 IME 关联。

用法：
    tools/natives.py                    # 处理 TARGETS 里的全部版本线与平台
    tools/natives.py 2.9.4-nightly-20150209
    tools/natives.py --jar <官方 Linux natives jar> [--windows-jar <官方 Windows natives jar>]
    tools/natives.py --linux-only   # 只生成 Linux jar，不编译 Windows 辅助 DLL（仍需 gcc）
"""

from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from build import (
    OUT,
    ROOT,
    TARGETS,
    official_natives_linux,
    official_natives_windows,
    sha1,
    update_manifest,
)

MARKER = b"@im=none\x00"
LIBS = ("liblwjgl.so", "liblwjgl64.so")
NATIVE_WINDOWS = ROOT / "native" / "windows"
NATIVE_LINUX = ROOT / "native" / "linux"
WINDOWS_HELPERS = {
    "x86": ("lwjgl2_ime_fix.dll", "i686-w64-mingw32-gcc", "lwjgl2_ime_fix.def"),
    "x64": ("lwjgl2_ime_fix64.dll", "x86_64-w64-mingw32-gcc", "lwjgl2_ime_fix64.def"),
}
LINUX_HELPERS = {
    "x86": ("liblwjgl2_ime_fix.so", "-m32"),
    "x64": ("liblwjgl2_ime_fix64.so", "-m64"),
}


def patch_library(blob: bytes, name: str) -> bytes:
    hits = blob.count(MARKER)
    if hits != 1:
        raise SystemExit(f"{name}: 期望 @im=none 恰好出现 1 次，实际 {hits} 次")
    offset = blob.index(MARKER)
    print(f"  {name}: 偏移 {offset} 抹 9 字节")
    return blob[:offset] + b"\x00" * len(MARKER) + blob[offset + len(MARKER) :]


def zero_pe_timestamp(path: pathlib.Path) -> None:
    """PE 头时间戳随编译时间变化；置零保证同一工具链的产物可复现。"""
    data = bytearray(path.read_bytes())
    if data[:2] != b"MZ":
        raise SystemExit(f"{path}: 不是 PE 文件")
    offset = int.from_bytes(data[0x3C:0x40], "little")
    if data[offset : offset + 4] != b"PE\0\0":
        raise SystemExit(f"{path}: 找不到 PE 头")
    data[offset + 8 : offset + 12] = b"\x00\x00\x00\x00"
    path.write_bytes(data)


def compile_linux_helpers() -> dict[str, bytes]:
    OUT.mkdir(exist_ok=True)
    compiler = shutil.which("gcc")
    if compiler is None:
        raise SystemExit("找不到 gcc，需要安装 C 编译器")
    helpers: dict[str, bytes] = {}
    for arch, (name, arch_flag) in LINUX_HELPERS.items():
        output = OUT / name
        command = [
            compiler,
            arch_flag,
            "-shared",
            "-fPIC",
            "-O2",
            "-s",
            "-nostdlib",
            "-Wl,--build-id=none",
            "-Wl,-z,noexecstack",
            "-o",
            str(output),
            str(NATIVE_LINUX / "lwjgl2_ime_fix.c"),
        ]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0:
            sys.stderr.write(result.stdout + result.stderr)
            raise SystemExit(f"失败: {' '.join(command)}")
        data = output.read_bytes()
        print(f"{output.name}: {output.stat().st_size} 字节, sha1 {sha1(output)}")
        helpers[name] = data
        update_manifest(
            "downloads",
            ("linux_helpers",),
            arch,
            {
                "artifact": name,
                "size": output.stat().st_size,
                "sha1": sha1(output),
            },
        )
    return helpers


def compile_windows_helpers() -> dict[str, bytes]:
    OUT.mkdir(exist_ok=True)
    helpers: dict[str, bytes] = {}
    for arch, (name, compiler, def_name) in WINDOWS_HELPERS.items():
        if shutil.which(compiler) is None:
            raise SystemExit(f"找不到 {compiler}，需要安装 mingw-w64 交叉编译器")
        output = OUT / name
        command = [
            compiler,
            "-shared",
            "-O2",
            "-s",
            "-fno-stack-protector",
            "-o",
            str(output),
            str(NATIVE_WINDOWS / "lwjgl2_ime_fix.c"),
            str(NATIVE_WINDOWS / def_name),
            "-limm32",
        ]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0:
            sys.stderr.write(result.stdout + result.stderr)
            raise SystemExit(f"失败: {' '.join(command)}")
        zero_pe_timestamp(output)
        data = output.read_bytes()
        print(f"{output.name}: {output.stat().st_size} 字节, sha1 {sha1(output)}")
        helpers[name] = data
        update_manifest(
            "downloads",
            ("windows_helpers",),
            arch,
            {
                "artifact": name,
                "size": output.stat().st_size,
                "sha1": sha1(output),
            },
        )
    return helpers


def build_linux(
    target: str, jar_override: str | None, helpers: dict[str, bytes]
) -> dict:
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
        for name, data in sorted(helpers.items()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            patched.writestr(info, data)

    if changed == 0:
        raise SystemExit(f"{source.name}: 没有找到 liblwjgl*.so，natives jar 结构不符")

    print(f"{output.name}: {output.stat().st_size} 字节, sha1 {sha1(output)}")
    entry = {
        "artifact": output.name,
        "size": output.stat().st_size,
        "sha1": sha1(output),
    }
    update_manifest("generated", (target,), "natives-linux", entry)
    return {"target": target, "platform": "linux", **entry}


def build_windows(
    target: str, jar_override: str | None, helpers: dict[str, bytes]
) -> dict:
    source = official_natives_windows(target, jar_override)
    OUT.mkdir(exist_ok=True)
    output = OUT / f"lwjgl-platform-{target}-ime-fix-natives-windows.jar"

    with zipfile.ZipFile(source) as archive, zipfile.ZipFile(output, "w") as patched:
        for entry in archive.infolist():
            patched.writestr(entry, archive.read(entry))
        for name, data in sorted(helpers.items()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            patched.writestr(info, data)
        patched.comment = archive.comment

    print(f"{output.name}: {output.stat().st_size} 字节, sha1 {sha1(output)}")
    entry = {
        "artifact": output.name,
        "size": output.stat().st_size,
        "sha1": sha1(output),
    }
    update_manifest("generated", (target,), "natives-windows", entry)
    return {"target": target, "platform": "windows", **entry}


def option(argv: list[str], flag: str) -> str | None:
    if flag not in argv:
        return None
    position = argv.index(flag)
    if position + 1 == len(argv):
        raise SystemExit(f"{flag} 后面缺少路径")
    return argv[position + 1]


def main(argv: list[str]) -> int:
    targets = [arg for arg in argv if not arg.startswith("--") and arg in TARGETS]
    linux_jar = option(argv, "--jar")
    windows_jar = option(argv, "--windows-jar")
    if not targets:
        targets = list(TARGETS)

    linux_only = "--linux-only" in argv
    linux_helpers = compile_linux_helpers()
    windows_helpers = {} if linux_only else compile_windows_helpers()
    report = []
    for target in targets:
        print(f"== {target}")
        report.append(build_linux(target, linux_jar, linux_helpers))
        if not linux_only:
            report.append(build_windows(target, windows_jar, windows_helpers))

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
