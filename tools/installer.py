#!/usr/bin/env python3
"""编译辅助库并打包统一的 lwjgl2-ime-fix installer jar。

jar 根目录放 install_profile.json 与 versions/<lwjgl版本>/version.json，
data/ 内嵌类补丁 jar 与 Windows/Linux 辅助库，安装器代码只用 JDK 8 标准库。

version.json 中的生成物路径、sha1、size 在打包时固定写入；构建先用 Java
安装器在临时目录生成一次并采集校验值，再把最终资源打入 jar 并重新验证。

用法：
    tools/installer.py                 # 编译全部辅助库并打包
    tools/installer.py --linux-only    # 只编译 Linux 辅助库（复用已有的 Windows DLL）
"""

from __future__ import annotations

import datetime
import json
import os
import pathlib
import shutil
import subprocess
import sys
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from build import (
    BUILD,
    OUT,
    ROOT,
    TARGETS,
    official_jar,
    official_natives_linux,
    official_natives_windows,
    official_platform,
    sha1,
)

JAVA_SOURCE = ROOT / "installer" / "src"
VERSION_FILE = ROOT / "VERSION"
HELPERS = (
    "liblwjgl2_ime_fix.so",
    "liblwjgl2_ime_fix64.so",
    "lwjgl2_ime_fix.dll",
    "lwjgl2_ime_fix64.dll",
)
MAIN_CLASS = "lwjgl2imefix.installer.Installer"
RULES = [
    {"action": "allow"},
    {"action": "disallow", "os": {"name": "osx"}},
]
NATIVE_WINDOWS = ROOT / "native" / "windows"
NATIVE_LINUX = ROOT / "native" / "linux"
LINUX_HELPERS = {
    "x86": ("liblwjgl2_ime_fix.so", "-m32"),
    "x64": ("liblwjgl2_ime_fix64.so", "-m64"),
}
WINDOWS_HELPERS = {
    "x86": ("lwjgl2_ime_fix.dll", "i686-w64-mingw32-gcc", "lwjgl2_ime_fix.def"),
    "x64": ("lwjgl2_ime_fix64.dll", "x86_64-w64-mingw32-gcc", "lwjgl2_ime_fix64.def"),
}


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


def compile_linux_helpers() -> None:
    OUT.mkdir(exist_ok=True)
    compiler = shutil.which("gcc")
    if compiler is None:
        raise SystemExit("找不到 gcc，需要安装 C 编译器")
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
        print(f"{output.name}: {output.stat().st_size} 字节, sha1 {sha1(output)}")


def compile_windows_helpers() -> None:
    OUT.mkdir(exist_ok=True)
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
        print(f"{output.name}: {output.stat().st_size} 字节, sha1 {sha1(output)}")


def read_version() -> str:
    if not VERSION_FILE.exists():
        raise SystemExit(f"找不到 {VERSION_FILE}")
    version = VERSION_FILE.read_text().strip()
    if not version or any(ch.isspace() for ch in version):
        raise SystemExit(f"{VERSION_FILE} 内容无效: {version!r}")
    return version


def official_download(info: dict) -> dict:
    return {
        "path": info["path"],
        "url": f"https://libraries.minecraft.net/{info['path']}",
        "sha1": info["sha1"],
        "size": info["size"],
    }


def build_install_profile(version: str, release_time: str) -> dict:
    targets = {}
    for target, info in TARGETS.items():
        downloads = {
            "classifiers": {
                "natives-linux": official_download(info["natives_linux"]),
                "natives-windows": official_download(info["natives_windows"]),
            }
        }
        if "platform" in info:
            downloads = {
                "artifact": official_download(info["platform"]),
                "classifiers": downloads["classifiers"],
            }
        targets[target] = {
            "versionJson": f"/versions/{target}/version.json",
            "libraries": [
                {
                    "name": f"org.lwjgl.lwjgl:lwjgl:{target}",
                    "downloads": {"artifact": official_download(info["jar"])},
                },
                {
                    "name": f"org.lwjgl.lwjgl:lwjgl-platform:{target}",
                    "downloads": downloads,
                },
            ],
        }
    return {
        "spec": 1,
        "profile": "lwjgl2-ime-fix",
        "version": version,
        "releaseTime": release_time,
        "targets": targets,
    }


def build_version_template(target: str, version: str, release_time: str) -> dict:
    patched = f"{target}-{version}-ime-fix"
    base = f"org/lwjgl/lwjgl/lwjgl-platform/{patched}"
    lwjgl_artifact = {
        "url": "",
        "path": f"org/lwjgl/lwjgl/lwjgl/{patched}/lwjgl-{patched}.jar",
        "sha1": "",
        "size": 0,
    }
    platform_downloads = {
        "classifiers": {
            "natives-linux": {
                "url": "",
                "path": f"{base}/lwjgl-platform-{patched}-natives-linux.jar",
                "sha1": "",
                "size": 0,
            },
            "natives-windows": {
                "url": "",
                "path": f"{base}/lwjgl-platform-{patched}-natives-windows.jar",
                "sha1": "",
                "size": 0,
            },
        }
    }
    if "platform" in TARGETS[target]:
        platform_downloads = {
            "artifact": {
                "url": "",
                "path": f"{base}/lwjgl-platform-{patched}.jar",
                "sha1": "",
                "size": 0,
            },
            "classifiers": platform_downloads["classifiers"],
        }
    return {
        "id": f"lwjgl2-ime-fix-{target}-{version}",
        "releaseTime": release_time,
        "libraries": [
            {
                "name": f"org.lwjgl.lwjgl:lwjgl:{patched}",
                "rules": RULES,
                "downloads": {"artifact": lwjgl_artifact},
            },
            {
                "name": f"org.lwjgl.lwjgl:lwjgl-platform:{patched}",
                "rules": RULES,
                "downloads": platform_downloads,
                "natives": {"linux": "natives-linux", "windows": "natives-windows"},
                "extract": {"exclude": ["META-INF/"]},
            },
        ],
    }


def write_json(path: pathlib.Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def download_roles(libraries: list[dict]) -> dict[str, dict]:
    roles = {}
    for library in libraries:
        artifact = library["name"].split(":")[1]
        downloads = library["downloads"]
        if "artifact" in downloads:
            roles[artifact] = downloads["artifact"]
        if artifact == "lwjgl-platform":
            for role, ref in downloads.get("classifiers", {}).items():
                roles[role] = ref
    return roles


def write_plan_properties(
    path: pathlib.Path, profile: dict, templates: dict[str, dict]
) -> None:
    """生成 Java 安装器内部读取的扁平清单；JSON 仍单独留给启动器。"""
    lines = [f"targets={','.join(profile['targets'])}"]
    for target, target_profile in profile["targets"].items():
        for role, ref in download_roles(target_profile["libraries"]).items():
            lines.extend([
                f"input.{target}.{role}.path={ref['path']}",
                f"input.{target}.{role}.sha1={ref['sha1']}",
                f"input.{target}.{role}.size={ref['size']}",
            ])
    for target, template in templates.items():
        for role, ref in download_roles(template["libraries"]).items():
            lines.extend([
                f"output.{target}.{role}.path={ref['path']}",
                f"output.{target}.{role}.sha1={ref['sha1']}",
                f"output.{target}.{role}.size={ref['size']}",
            ])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")


def compile_installer(classes: pathlib.Path) -> None:
    sources = sorted(JAVA_SOURCE.rglob("*.java"))
    if not sources:
        raise SystemExit(f"找不到 installer Java 源码: {JAVA_SOURCE}")
    result = subprocess.run(
        [
            "javac",
            "--release",
            "8",
            "-nowarn",
            "-d",
            str(classes),
            *map(str, sources),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        sys.stderr.write(result.stdout + result.stderr)
        raise SystemExit("编译 installer Java 源码失败")


def prepare_resources(
    resources: pathlib.Path, profile: dict, templates: dict[str, dict]
) -> None:
    write_json(resources / "install_profile.json", profile)
    for target, template in templates.items():
        write_json(resources / "versions" / target / "version.json", template)
    data = resources / "data"
    data.mkdir(parents=True, exist_ok=True)
    for target in TARGETS:
        source = OUT / f"lwjgl-ime-fix-{target}.jar"
        if not source.exists():
            raise SystemExit(f"找不到 {source}，先运行 tools/build.py")
        shutil.copyfile(source, data / source.name)
    for name in HELPERS:
        source = OUT / name
        if not source.exists():
            raise SystemExit(f"找不到 {source}，先编译对应平台的辅助库")
        shutil.copyfile(source, data / name)
    write_plan_properties(data / "install.properties", profile, templates)


def prepare_staging(stage: pathlib.Path) -> None:
    shutil.rmtree(stage, ignore_errors=True)
    libraries = stage / "libraries"
    libraries.mkdir(parents=True)
    for target, info in TARGETS.items():
        sources = [
            (official_jar(target), info["jar"]["path"]),
            (official_natives_linux(target), info["natives_linux"]["path"]),
            (official_natives_windows(target), info["natives_windows"]["path"]),
        ]
        if "platform" in info:
            sources.append((official_platform(target), info["platform"]["path"]))
        for source, relative in sources:
            destination = libraries / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)


def run_installer(command_prefix: list[str], stage: pathlib.Path, target: str) -> None:
    result = subprocess.run(
        [
            *command_prefix,
            "--minecraft-dir",
            str(stage),
            "--lwjgl-version",
            target,
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        sys.stderr.write(result.stdout + result.stderr)
        raise SystemExit(f"installer 执行失败: {target}")


def template_files(template: dict) -> list[dict]:
    entries = []
    for library in template["libraries"]:
        downloads = library["downloads"]
        if "artifact" in downloads:
            entries.append(downloads["artifact"])
        entries.extend(downloads.get("classifiers", {}).values())
    return entries


def fill_expected(template: dict, libraries: pathlib.Path) -> None:
    for entry in template_files(template):
        path = libraries / entry["path"]
        if not path.is_file():
            raise SystemExit(f"安装器没有生成预期文件: {path}")
        entry["sha1"] = sha1(path)
        entry["size"] = path.stat().st_size


def package_jar(
    output: pathlib.Path,
    classes: pathlib.Path,
    resources: pathlib.Path,
) -> None:
    manifest = (f"Manifest-Version: 1.0\r\nMain-Class: {MAIN_CLASS}\r\n\r\n").encode(
        "utf-8"
    )
    entries: list[tuple[str, bytes]] = [("META-INF/MANIFEST.MF", manifest)]
    for base, prefix in ((resources, ""), (classes, "")):
        for path in sorted(base.rglob("*")):
            if path.is_file():
                entries.append(
                    (prefix + path.relative_to(base).as_posix(), path.read_bytes())
                )
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in entries:
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)


def verify_jar(
    jar: pathlib.Path, work: pathlib.Path, templates: dict[str, dict]
) -> None:
    stage = work / "verify"
    prepare_staging(stage)
    libraries = stage / "libraries"
    for target in TARGETS:
        run_installer(["java", "-jar", str(jar)], stage, target)
        for entry in template_files(templates[target]):
            path = libraries / entry["path"]
            if not path.is_file():
                raise SystemExit(f"安装器没有生成预期文件: {path}")
            actual_sha1 = sha1(path)
            if actual_sha1 != entry["sha1"] or path.stat().st_size != entry["size"]:
                raise SystemExit(f"生成文件与 version.json 不符: {path}")


def main(argv: list[str]) -> int:
    unknown = [arg for arg in argv if arg != "--linux-only"]
    if unknown:
        raise SystemExit(__doc__)
    linux_only = "--linux-only" in argv
    compile_linux_helpers()
    if not linux_only:
        compile_windows_helpers()

    version = read_version()
    release_time = (
        datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
    )
    work = BUILD / "installer"
    shutil.rmtree(work, ignore_errors=True)
    classes = work / "classes"
    resources = work / "resources"
    classes.mkdir(parents=True)
    resources.mkdir(parents=True)

    compile_installer(classes)
    profile = build_install_profile(version, release_time)
    templates = {
        target: build_version_template(target, version, release_time)
        for target in TARGETS
    }
    prepare_resources(resources, profile, templates)

    stage1 = work / "stage1"
    prepare_staging(stage1)
    for target in TARGETS:
        command_prefix = [
            "java",
            "-cp",
            f"{classes}{os.pathsep}{resources}",
            MAIN_CLASS,
        ]
        run_installer(command_prefix, stage1, target)
        fill_expected(templates[target], stage1 / "libraries")
        write_json(resources / "versions" / target / "version.json", templates[target])
    write_plan_properties(resources / "data" / "install.properties", profile, templates)

    output = OUT / f"lwjgl2-ime-fix-installer-{version}.jar"
    package_jar(output, classes, resources)
    verify_jar(output, work, templates)
    print(f"{output.name}: {output.stat().st_size} 字节, sha1 {sha1(output)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
