#!/usr/bin/env python3
"""文件覆盖：官方 lwjgl.jar + 补丁 jar → 补丁后的 jar。

官方 jar 的 manifest 是 Sealed: true，补丁 jar 不能直接挂 classpath，必须把同名
条目写进官方 jar 的副本。这是启动器安装时要做的同一步；`sha1` / `size` 必须用
生成出来的字节重新计算。

用法：
    tools/repack.py                     # 生成全部版本线，写到 out/repacked/
    tools/repack.py --all               # 同上
    tools/repack.py 2.9.1               # 只生成一条版本线
    tools/repack.py <官方 jar> <补丁 jar> <输出 jar>
"""

from __future__ import annotations

import io
import pathlib
import sys
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from build import OUT, TARGETS, official_jar, sha1, update_manifest

DEST = OUT / "repacked"


def overwrite(official: pathlib.Path, patch: pathlib.Path) -> bytes:
    """把补丁 jar 的同名条目写进官方 jar 的副本，返回副本字节。

    条目顺序、时间戳、压缩方式沿用官方 jar，只换内容；补丁 jar 里多出来的条目
    追加到末尾。补丁 jar 的 META-INF/ 不参与覆盖，manifest 保持官方原样。
    """
    with zipfile.ZipFile(patch) as archive:
        replacements = {
            info.filename: archive.read(info)
            for info in archive.infolist()
            if not info.filename.startswith("META-INF/")
        }

    buffer = io.BytesIO()
    replaced = 0
    with zipfile.ZipFile(official) as source, zipfile.ZipFile(buffer, "w") as target:
        for info in source.infolist():
            data = replacements.pop(info.filename, None)
            if data is None:
                data = source.read(info)
            else:
                replaced += 1
            target.writestr(info, data)
        for name, data in replacements.items():
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            target.writestr(info, data)
        target.comment = source.comment

    if replaced == 0:
        raise SystemExit(f"{patch.name}: 与 {official.name} 没有同名条目，检查版本")
    return buffer.getvalue()


def build(target: str) -> pathlib.Path:
    """生成一条版本线的完整 jar。"""
    official = official_jar(target, None)
    patch = OUT / f"lwjgl-ime-fix-{target}.jar"
    if not patch.exists():
        raise SystemExit(f"找不到 {patch}，先跑 tools/build.py")

    output = DEST / f"lwjgl-{target}-ime-fix.jar"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(overwrite(official, patch))
    print(f"{output.name}: {output.stat().st_size} 字节, sha1 {sha1(output)}")
    update_manifest(
        "generated",
        (target,),
        "lwjgl",
        {
            "artifact": output.name,
            "size": output.stat().st_size,
            "sha1": sha1(output),
        },
    )
    return output


def generate_all() -> None:
    """给补丁集里的每一条版本线都生成一份，与当前系统、架构无关。

    覆盖后的 jar 里同时有 Windows 和 Linux 的键盘类，一份 jar 三个系统通用；
    2.9.1 的条目没有 rules，macOS 也会用到。安装实例可能被拷到别的系统，
    不能只生成「当前系统用得到」的那一份。
    """
    for target in TARGETS:
        build(target)


def main(argv: list[str]) -> int:
    names = [arg for arg in argv if arg != "--all"]
    if not names:
        generate_all()
        return 0
    if all(name in TARGETS for name in names):
        for target in names:
            build(target)
        return 0
    if len(names) == 3:
        official, patch, output = (pathlib.Path(name) for name in names)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(overwrite(official, patch))
        print(f"{output.name}: {output.stat().st_size} 字节")
        return 0
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
