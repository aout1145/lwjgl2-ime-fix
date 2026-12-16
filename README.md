# lwjgl2-ime-fix

LWJGL 2.9.x 的输入法修复分支，让 Minecraft 老版本在 Windows / Linux 上能输入中文，
并在游玩中不被输入法吃掉按键。

| 版本线 | 覆盖的 Minecraft | 官方 lwjgl jar sha1 |
|---|---|---|
| `2.9.4-nightly-20150209` | 1.8.2 – 1.12.2（Windows / Linux） | `697517568c68e78ae0b4544145af031c81082dfe` |
| `2.9.1` | 1.7.5 – 1.8.1 | `f58c5aabcef0e41718a564be9f8e412fff8db847` |

1.8 / 1.8.1 用 `2.9.1`，1.8.2 起用 `2.9.4-nightly-20150209`；macOS 从 1.8 起走
`2.9.2-nightly-20140822`，1.7.4 及更早走旧版本线，均见「待做」。1.13+ 是 LWJGL3，
不在本分支内。

## 改了什么

### Windows

- **输入法字符被丢弃**：`WindowsKeyboard.handleChar` 把 `WM_CHAR` 按 `state = 0` 入队，
  Minecraft 1.8–1.12 的 `keyTyped` 只处理按下事件。改为按 `state = 1` 入队，
  `keyCode` 保持 0，避免误触发 `keyCode == 1` 等分支；`WM_CHAR` 落在
  `VK_PROCESSKEY` 的 keyup 之后时，不能挂到那条抬起事件上，先刷出抬起事件再单独按
  按下事件入队。
- **游玩中按键被输入法吃掉**：`WindowsDisplay` 按「抓取沿 + repeat 变化」判断
  游玩状态：抓取鼠标时若 repeat events 已经是打开的，视为进入游玩前的残留状态
  并忽略；只有抓取期间 repeat events 从关到开，才视为文字输入（供抓取中打开
  文本框的 mod 使用）。非文字输入时在 `nUpdate()` 之前切换窗口 IME：
  - 关闭：`ImmAssociateContext(hwnd, NULL)`
  - 恢复：`ImmAssociateContextEx(hwnd, NULL, IACE_DEFAULT)`
  - 销毁窗口前恢复 IME；加载或调用失败只记日志，退回 IME 常开。

  窗口 IME 接口由 installer 生成的 natives-windows jar 里的辅助 DLL
  `lwjgl2_ime_fix.dll` / `lwjgl2_ime_fix64.dll` 提供，源码在 `native/windows/`。
  按 `Sys.is64Bit()` 选 32/64 位，依次在 `org.lwjgl.librarypath` 的各目录里找，
  找不到再用 `java.library.path`。

### Linux

1. `liblwjgl*.so` 在 `XOpenIM` 前设置 `XSetLocaleModifiers("@im=none")`，输入法无法
   拿到 IC。installer 生成 natives-linux jar 时把该字符串原地清零 9 字节，等价于传空串。
2. `LinuxDisplay.processEvents` 先调 `XFilterEvent` 再判断事件窗口，避免输入法协议消息
   被窗口过滤掉。
3. 被 `XFilterEvent` 命中的按键直接丢弃，只保留 XIM 提交产生的合成 `KeyPress` 经
   `translateEvent` 处理，避免普通字符和提交串一起上屏；一次返回多个字符时都按按下
   事件入队。
4. XIM 合成的 `KeyPress`（X keycode 为 0）不参与 repeat 判定，也不写入
   `key_down_buffer`，避免第二次提交被 `Keyboard.next()` 当 repeat 跳过、`isKeyDown(0)`
   恒为真。
5. 游玩中（鼠标被抓且不在文字输入）按键不经过 `XFilterEvent`，直接按普通按键处理；
   XIM 协议消息仍始终过滤。抓取/释放鼠标以及 repeat events 变化时，同时通过
   installer 生成的 natives-linux jar 里的辅助库 `liblwjgl2_ime_fix.so` /
   `liblwjgl2_ime_fix64.so` 调用 `XUnsetICFocus` / `XSetICFocus` 切换 XIC 焦点，
   使输入法层也不消费游玩按键；辅助库加载或调用失败时退回只跳过 `XFilterEvent`。

Windows 与 Linux 都用「抓取沿 + repeat 变化」判断文字输入：抓取鼠标时已经打开的
repeat events 视为残留并忽略，抓取期间从关到开才算 mod 主动打开文字输入；此时保留
输入法中文输入，否则关闭 IME / XIC 焦点。抓取中不打开
`Keyboard.enableRepeatEvents(true)` 的 mod 拿不到中文输入。

## 产物

Release 只发布一个统一的 installer jar：

```text
out/lwjgl2-ime-fix-installer-<版本>.jar
```

`<版本>` 来自仓库根目录的 `VERSION` 文件（当前 `0.0.6`）。jar 内布局：

```text
META-INF/MANIFEST.MF
install_profile.json
versions/
  2.9.1/version.json
  2.9.4-nightly-20150209/version.json
data/
  install.properties
  lwjgl-ime-fix-2.9.1.jar
  lwjgl-ime-fix-2.9.4-nightly-20150209.jar
  lwjgl2_ime_fix.dll
  lwjgl2_ime_fix64.dll
  liblwjgl2_ime_fix.so
  liblwjgl2_ime_fix64.so
lwjgl2imefix/installer/*.class
```

installer 代码兼容 Java 8，不引入第三方依赖，不做 GUI、不联网、不写 `versions/`，
也不改父版本 JSON 或 `launcher_profiles.json`。jar 内 `install_profile.json` 与
`version.json` 的 `releaseTime` 取构建时间，因此 installer jar 本身豁免可复现要求；
它生成到 `libraries/` 的补丁库仍是确定性输出，`sha1` / `size` 固定写在内嵌
`version.json` 中。

## 接入启动器

### 1. 读取输入清单

启动器从 installer jar 根目录读取 `install_profile.json`，按 `--lwjgl-version` 选择
`targets.<lwjgl版本>`。每条线的 `libraries` 用标准 Mojang library 结构列出需要预先准备
的官方库：

```json
{
  "spec": 1,
  "profile": "lwjgl2-ime-fix",
  "version": "0.0.6",
  "releaseTime": "2026-12-15T12:00:00+00:00",
  "targets": {
    "2.9.4-nightly-20150209": {
      "versionJson": "/versions/2.9.4-nightly-20150209/version.json",
      "libraries": [
        {
          "name": "org.lwjgl.lwjgl:lwjgl:2.9.4-nightly-20150209",
          "downloads": {
            "artifact": { "path": "...", "url": "...", "sha1": "...", "size": 0 }
          }
        },
        {
          "name": "org.lwjgl.lwjgl:lwjgl-platform:2.9.4-nightly-20150209",
          "downloads": {
            "artifact": { "path": "...", "url": "...", "sha1": "...", "size": 0 },
            "classifiers": {
              "natives-linux": { "path": "...", "url": "...", "sha1": "...", "size": 0 },
              "natives-windows": { "path": "...", "url": "...", "sha1": "...", "size": 0 }
            }
          }
        }
      ]
    }
  }
}
```

- 启动器把 `downloads.artifact` 与 `downloads.classifiers` 里的每个文件下载到
  `<root>/libraries/<path>`，并按 `sha1` / `size` 校验。
- `2.9.4-nightly-20150209` 有 4 个输入文件（`lwjgl` 主 jar、`lwjgl-platform` 22 字节
  空主 jar、Linux/Windows natives jar）。
- `2.9.1` 的 `lwjgl-platform` 官方没有主 jar，所以只列 Linux/Windows 两个 classifiers。

### 2. 调用 installer

```bash
java -jar lwjgl2-ime-fix-installer-0.0.6.jar \
    --minecraft-dir <root> \
    --lwjgl-version <2.9.1|2.9.4-nightly-20150209>
```

- 支持 `--help`；失败时非 0 退出并在 stderr 打印原因。
- installer 在 `<root>/libraries/` 下按清单里的 `path` 定位输入文件，校验存在、大小与
  `sha1`；缺失或不符直接报错，不联网。
- 目标文件已存在且 `sha1` / `size` 与内嵌模板一致时跳过生成；不一致才重新生成。
- 在 `<root>/libraries/` 的补丁坐标下生成文件（先写临时文件，校验后替换）：
  - `lwjgl-<版本串>-ime-fix.jar`：复制官方 `lwjgl.jar`，用内嵌类补丁覆盖同名条目；
  - `lwjgl-platform-<版本串>-ime-fix.jar`（仅 `2.9.4-nightly-20150209`）：原样复制官方
    22 字节空主 jar；
  - `lwjgl-platform-<版本串>-ime-fix-natives-linux.jar`：复制官方 natives-linux jar，
    把 `liblwjgl.so` / `liblwjgl64.so` 里的 `"@im=none\0"` 抹成 9 个 0，再追加内嵌
    `liblwjgl2_ime_fix.so` / `liblwjgl2_ime_fix64.so`；
  - `lwjgl-platform-<版本串>-ime-fix-natives-windows.jar`：复制官方 natives-windows jar，
    追加内嵌 `lwjgl2_ime_fix.dll` / `lwjgl2_ime_fix64.dll`。
- 补丁坐标的版本串是 `<上游版本>-<补丁版本>-ime-fix`，路径符合 maven 布局
  `group/artifact/version/artifact-version[-classifier].jar`。
- 生成 jar 的条目顺序、固定 1980 时间戳和 STORED 存储方式固定，不依赖 JDK 的压缩实现
  或本机时区；生成后按内嵌 `version.json` 核对 `sha1` / `size`，不一致报错。

### 3. 使用内嵌版本模板

jar 内 `versions/<lwjgl版本>/version.json` 是固定模板，只有 `id`、`releaseTime`、
`libraries` 三个字段，不含 `inheritsFrom`、`version`、`mainClass`、`jar`、`type`：

```json
{
  "id": "lwjgl2-ime-fix-2.9.4-nightly-20150209-0.0.6",
  "releaseTime": "2026-12-15T12:00:00+00:00",
  "libraries": [
    {
      "name": "org.lwjgl.lwjgl:lwjgl:2.9.4-nightly-20150209-0.0.6-ime-fix",
      "rules": [
        { "action": "allow" },
        { "action": "disallow", "os": { "name": "osx" } }
      ],
      "downloads": {
        "artifact": {
          "url": "",
          "path": "org/lwjgl/lwjgl/lwjgl/2.9.4-nightly-20150209-0.0.6-ime-fix/lwjgl-2.9.4-nightly-20150209-0.0.6-ime-fix.jar",
          "sha1": "...",
          "size": 0
        }
      }
    }
  ]
}
```

- 启动器读取对应版本线的模板，自己填入 `inheritsFrom`（或与父版本的 libraries 合并），
  写入 `versions/<id>/<id>.json`；installer 本身不写这个文件。
- `id` 固定为 `lwjgl2-ime-fix-<lwjgl版本>-<补丁版本>`。
- `rules` 两条 LWJGL 库固定为仅 Linux/Windows（`allow` + `disallow osx`），macOS 继续
  继承父版本的原 LWJGL；`natives` 固定为 `linux` / `windows`，`extract.exclude` 固定为
  `META-INF/`。
- `2.9.1` 的 `lwjgl-platform` 条目只有 `classifiers`，没有 `artifact`。
- 补丁库的 `url` 为空，启动器按 `path` 读取本地文件并校验 `sha1` / `size`。

## 构建与测试

需要 JDK（`javac --release 8` 可用）、Python 3、gcc（编译 Linux 辅助共享库），以及
编译 Windows 辅助 DLL 用的 mingw-w64（`i686-w64-mingw32-gcc` /
`x86_64-w64-mingw32-gcc`）。

```bash
tools/build.py --check          # 校验上游源码与补丁差异，产出类补丁 jar
tools/installer.py              # 编译辅助库、打包并验证统一的 installer jar
```

`--check` 先用未改动的上游源码重编译，要求指令流与官方 class 一致；再比较补丁后的
class，只允许以下方法变化：`WindowsKeyboard.handleChar`、`WindowsDisplay.update`、
`WindowsDisplay.destroyWindow`、`WindowsDisplay.updateIme`、
`WindowsDisplay.nSetImeEnabled`、`WindowsDisplay.grabMouse`、
`LinuxKeyboard.translateEvent`、`LinuxKeyboard.handleKeyEvent`、
`LinuxKeyboard.setICFocus`、`LinuxKeyboard.nSetICFocus`、`LinuxDisplay.destroyWindow`、
`LinuxDisplay.processEvents`、`LinuxDisplay.grabMouse`、`LinuxDisplay.updateIme`。
失败时打印指令 diff。

`tools/installer.py` 先用 gcc `-m32` / `-m64` 把 `native/linux/lwjgl2_ime_fix.c`
编译成 `out/liblwjgl2_ime_fix.so` / `out/liblwjgl2_ime_fix64.so`，用 mingw-w64 把
`native/windows/lwjgl2_ime_fix.c` 编译成 `out/lwjgl2_ime_fix.dll` /
`out/lwjgl2_ime_fix64.dll`；本地没有 mingw-w64 时可加 `--linux-only` 跳过 Windows
编译，直接复用 `out/` 里已有的 DLL。然后编译 `installer/src/` 下的 Java 安装器，
把 `out/` 的类补丁 jar 与辅助库作为 `data/` 资源，先用安装器在临时目录生成两条
版本线的补丁库并采集 `sha1` / `size` 写入内嵌 `version.json`，再打包最终 installer
jar 并重新验证。`native/` 只放源码和 `.def`，不提交编译产物；`out/` 里的中间产物
不进入 Release。

`cache/` 放上游源码与官方 jar；缺失时自动从 GitHub / BMCLAPI 拉取，之后可离线构建。

冒烟测试（Linux 需要 X 显示；Wayland 下走 XWayland）：

先在含官方 LWJGL 库的测试 `.minecraft` 上执行一次 installer：

```bash
java -jar out/lwjgl2-ime-fix-installer-0.0.6.jar \
    --minecraft-dir <root> --lwjgl-version 2.9.4-nightly-20150209
```

再用生成的补丁库运行探针：

```bash
javac -cp cache/lwjgl-2.9.4-nightly-20150209.jar -d /tmp/probe tools/probe/ImeProbe.java
ROOT=<root>
PATCH=2.9.4-nightly-20150209-0.0.6-ime-fix
unzip -q "$ROOT/libraries/org/lwjgl/lwjgl/lwjgl-platform/$PATCH/lwjgl-platform-$PATCH-natives-linux.jar" -d /tmp/natives
java -cp "/tmp/probe:$ROOT/libraries/org/lwjgl/lwjgl/lwjgl/$PATCH/lwjgl-$PATCH.jar" \
    -Djava.library.path=/tmp/natives ImeProbe 10
```

Windows 上把对应 `lwjgl-platform-$PATCH-natives-windows.jar` 解压到 natives 目录，
`-cp` 改用 `;` 分隔并让 `-Djava.library.path` 指向该目录，运行同样命令。

探针逐条打印键盘事件。切到中文输入法连续提交两段中文，应看到汉字事件
`state=true`、`repeat=false`、`key0Down=false`，且不出现拼音字母和空格。加 `grab`
参数（`ImeProbe 10 grab`）会抓取鼠标并隐藏光标：中文输入法下直接敲字母应得到普通
按键事件，而不是输入法提交。Linux 上这一步要求 natives 目录里有辅助共享库，缺失会
退回只跳过 `XFilterEvent`；Windows 上要求有辅助 DLL，缺失会退回 IME 常开。

## 不解决

- **候选框位置**：LWJGL2 没有告诉输入法光标坐标的 API，候选框由输入法自行定位。
- **界面内的按键冲突**：只在游玩中（鼠标被抓）关闭输入法；背包、设置等界面释放鼠标后，
  非文本框快捷键仍可能被输入法吃掉，库看不到「焦点在不在文本框」。
- **Wayland 原生窗口**：LWJGL2 只走 X11（Wayland 下是 XWayland），XWayland 的 XIM
  是否可用取决于发行版与输入法配置。
- **1.13+**：LWJGL3 是另一套机制（GLFW/SDL），不在本分支内。

## 待做

- **macOS**：1.8 起的 `2.9.2-nightly-20140822`、1.7.5–1.8.1 的 `2.9.1` osx jar 走 Cocoa，
  `insertText:` 是另一条 native 回调，需要单独的类改动、实机验证和同样的按键冲突门槛。
- **1.7.4 及更早**：1.7.3 / 1.7.4 用 `2.9.1-nightly-20131120`，1.7.2 及以前用 `2.9.0`，
  各需要自己的类改动与 natives 补丁。
