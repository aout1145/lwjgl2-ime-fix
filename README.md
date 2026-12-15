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
  `keyCode` 保持 0，避免误触发 `keyCode == 1` 等分支。
- **游玩中按键被输入法吃掉**：`WindowsDisplay` 按「抓取沿 + repeat 变化」判断
  游玩状态：抓取鼠标时若 repeat events 已经是打开的，视为进入游玩前的残留状态
  并忽略；只有抓取期间 repeat events 从关到开，才视为文字输入（供抓取中打开
  文本框的 mod 使用）。非文字输入时在 `nUpdate()` 之前切换窗口 IME：
  - 关闭：`ImmAssociateContext(hwnd, NULL)`
  - 恢复：`ImmAssociateContextEx(hwnd, NULL, IACE_DEFAULT)`
  - 销毁窗口前恢复 IME；加载或调用失败只记日志，退回 IME 常开。

  窗口 IME 接口由 natives-windows jar 里的辅助 DLL `lwjgl2_ime_fix.dll` /
  `lwjgl2_ime_fix64.dll` 提供，源码在 `native/windows/`。按 `Sys.is64Bit()` 选 32/64 位，
  依次在 `org.lwjgl.librarypath` 的各目录里找，找不到再用 `java.library.path`。

### Linux

1. `liblwjgl*.so` 在 `XOpenIM` 前设置 `XSetLocaleModifiers("@im=none")`，输入法无法
   拿到 IC。构建时把该字符串原地清零 9 字节，等价于传空串。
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
   natives-linux jar 里的辅助库 `liblwjgl2_ime_fix.so` / `liblwjgl2_ime_fix64.so`
   调用 `XUnsetICFocus` / `XSetICFocus` 切换 XIC 焦点，使输入法层也不消费游玩按键；
   辅助库加载或调用失败时退回只跳过 `XFilterEvent`。

Windows 与 Linux 都用「抓取沿 + repeat 变化」判断文字输入：抓取鼠标时已经打开的
repeat events 视为残留并忽略，抓取期间从关到开才算 mod 主动打开文字输入；此时保留
输入法中文输入，否则关闭 IME / XIC 焦点。抓取中不打开
`Keyboard.enableRepeatEvents(true)` 的 mod 拿不到中文输入。

## 产物

### 下载的补丁文件（Release）

| 文件 | 内容 |
|---|---|
| `out/lwjgl-ime-fix-<版本>.jar` | Java 类补丁（~46 KB）：只有 4 个 `.class` 及其内部类，没有 native 辅助库 |
| `out/lwjgl2_ime_fix.dll` | x86 Windows 辅助 DLL |
| `out/lwjgl2_ime_fix64.dll` | x64 Windows 辅助 DLL |
| `out/liblwjgl2_ime_fix.so` | x86 Linux 辅助共享库 |
| `out/liblwjgl2_ime_fix64.so` | x64 Linux 辅助共享库 |

DLL 由 `native/windows/lwjgl2_ime_fix.c` 用 mingw-w64 编译得到，共享库由
`native/linux/lwjgl2_ime_fix.c` 用 gcc `-m32` / `-m64` 编译得到，`tools/natives.py`
输出到 `out/`，不提交进仓库。

Release 另附完整替换文件（大小接近官方原件），供直接测试/参考：

- `out/lwjgl-platform-<版本>-ime-fix-natives-linux.jar`：官方 natives-linux jar，
  改过其中的 `liblwjgl*.so`（`@im=none` 清零），并追加 `liblwjgl2_ime_fix.so` /
  `liblwjgl2_ime_fix64.so`。
- `out/lwjgl-platform-<版本>-ime-fix-natives-windows.jar`：官方 natives-windows jar，
  追加了上面两个 DLL。
- `out/repacked/lwjgl-<版本>-ime-fix.jar`：官方 `lwjgl.jar`，覆盖了类补丁。

`out/manifest.json` 分两块（`schema: 1`）：

- `downloads`：需要下载的补丁组件
  - `downloads.class_patches[版本线]`：`artifact` / `size` / `sha1` / `classes`
  - `downloads.linux_helpers["x86" | "x64"]`：`artifact` / `size` / `sha1`
  - `downloads.windows_helpers["x86" | "x64"]`：`artifact` / `size` / `sha1`
- `generated`：完整替换文件的参考信息，`generated[版本线]` 下分 `lwjgl`、
  `natives-linux`、`natives-windows`，各含 `artifact` / `size` / `sha1`

### 启动器生成的文件（用户机器）

启动器不下载、也不内嵌下面三个完整文件，而是在用户机器上从官方原件生成，放到
`<libraries>` 下：

- `<libraries>/org/lwjgl/lwjgl/lwjgl/<版本串>/lwjgl-<版本串>.jar`：
  复制官方 `lwjgl.jar`，用类补丁 jar 覆盖同名条目。
- `<libraries>/org/lwjgl/lwjgl/lwjgl-platform/<版本串>/lwjgl-platform-<版本串>-natives-linux.jar`：
  复制官方 natives-linux jar，把 `liblwjgl.so` / `liblwjgl64.so` 里的
  `"@im=none\0"` 抹成 9 个 0，再追加 `liblwjgl2_ime_fix.so` /
  `liblwjgl2_ime_fix64.so`（来自 Release 的上述文件，或 `tools/natives.py` 的构建输出）。
- `<libraries>/org/lwjgl/lwjgl/lwjgl-platform/<版本串>/lwjgl-platform-<版本串>-natives-windows.jar`：
  复制官方 natives-windows jar，追加 `lwjgl2_ime_fix.dll` / `lwjgl2_ime_fix64.dll`
  （DLL 来自 Release 的上述文件，或 `tools/natives.py` 的构建输出）。

## 接入启动器

补丁库的 `name` 沿用官方坐标，只把版本串换成 `<上游版本>-<本项目版本>-ime-fix`
（`<本项目版本>` 是 release tag 去掉 `v`，如 `0.0.3`）。版本串不同就落在不同目录，
不会和官方文件或其他补丁版本冲突。

`<libraries>` 是版本的库目录；`downloads.path` 必须等于按 maven 坐标推导的路径
`group/artifact/version/artifact-version[-classifier].jar`，分类器固定为
`natives-linux`、`natives-windows`。官方原件在 `<libraries>` 下按 maven 坐标摆放，
原版 JSON（`dmcl-patches[0]`）里仍有它们的下载地址。

参考实现：类覆盖见 `tools/repack.py`，natives jar 见 `tools/natives.py`。

生成文件没有 `url`，启动器只校验本地文件：缺失或与 `sha1` / `size` 不符时直接报错，
不会自己下载。生成时机最晚是第一次启动前。

### `dmcl-patches` 条目

下面是结构示意，尖括号 `<...>` 是占位符，不能直接复制。以 1.8.9 / 1.12.2 的
`2.9.4-nightly-20150209` 为例；`rules` 必须与目标条目原样一致：

```json
{
  "name": "lwjgl2-ime-fix",
  "version": "<本项目版本，如 0.0.3>",
  "libraries": [
    {
      "name": "org.lwjgl.lwjgl:lwjgl:<版本串>",
      "rules": [
        { "action": "allow" },
        { "action": "disallow", "os": { "name": "osx" } }
      ],
      "downloads": {
        "artifact": {
          "path": "org/lwjgl/lwjgl/lwjgl/<版本串>/lwjgl-<版本串>.jar",
          "sha1": "<启动器生成文件的 sha1>",
          "size": "<字节数>"
        }
      }
    },
    {
      "name": "org.lwjgl.lwjgl:lwjgl-platform:<版本串>",
      "rules": [
        { "action": "allow" },
        { "action": "disallow", "os": { "name": "osx" } }
      ],
      "natives": {
        "linux": "natives-linux",
        "osx": "natives-osx",
        "windows": "natives-windows"
      },
      "downloads": {
        "classifiers": {
          "natives-linux": {
            "path": "org/lwjgl/lwjgl/lwjgl-platform/<版本串>/lwjgl-platform-<版本串>-natives-linux.jar",
            "sha1": "<启动器生成文件的 sha1>",
            "size": "<字节数>"
          },
          "natives-windows": {
            "path": "org/lwjgl/lwjgl/lwjgl-platform/<版本串>/lwjgl-platform-<版本串>-natives-windows.jar",
            "sha1": "<启动器生成文件的 sha1>",
            "size": "<字节数>"
          }
        }
      }
    }
  ]
}
```

要点：

- 版本串以 `-ime-fix` 结尾。启动器按 `group:artifact` 取版本高者；
  `…-ime-fix-0.0.3` 会被当成预发布，反而比上游低。
- `natives-linux` 和 `natives-windows` 两个分类器都要填；条目不写 `url`，
  `sha1` / `size` 用实际生成的文件计算。
- `2.9.1` 结构相同，版本串是 `2.9.1-<本项目版本>-ime-fix`；`rules` 按目标版本复制：
  1.7.5–1.7.10 没有 `rules`，1.8 / 1.8.1 是 `allow` + `disallow osx`。

## 构建与测试

需要 JDK（`javac --release 8` 可用）、Python 3、gcc（编译 Linux 辅助共享库），以及
编译 Windows 辅助 DLL 用的 mingw-w64（`i686-w64-mingw32-gcc` /
`x86_64-w64-mingw32-gcc`）。

```bash
tools/build.py --check          # 校验上游源码与补丁差异，产出补丁 jar
tools/build.py 2.9.1            # 只构建一条版本线
tools/natives.py                # 产出全部版本线的 Linux 与 Windows natives jar
tools/repack.py                 # 产出全部版本线的完整 jar（out/repacked/）
```

`--check` 先用未改动的上游源码重编译，要求指令流与官方 class 一致；再比较补丁后的
class，只允许以下方法变化：`WindowsKeyboard.handleChar`、`WindowsDisplay.update`、
`WindowsDisplay.destroyWindow`、`WindowsDisplay.updateIme`、
`WindowsDisplay.nSetImeEnabled`、`WindowsDisplay.grabMouse`、
`LinuxKeyboard.translateEvent`、`LinuxKeyboard.handleKeyEvent`、
`LinuxKeyboard.setICFocus`、`LinuxKeyboard.nSetICFocus`、`LinuxDisplay.destroyWindow`、
`LinuxDisplay.processEvents`、`LinuxDisplay.grabMouse`、`LinuxDisplay.updateIme`。
失败时打印指令 diff。

`tools/natives.py` 接受版本线名（如 `2.9.1`），不带参数时处理全部；加 `--linux-only`
则跳过需要 mingw-w64 的 Windows 部分（Linux 辅助共享库仍需 gcc）。校验官方
natives jar 的 sha1。Linux 先用 gcc `-m32` / `-m64` 把
`native/linux/lwjgl2_ime_fix.c` 编译成 `out/liblwjgl2_ime_fix.so` /
`out/liblwjgl2_ime_fix64.so`，再抹掉 `@im=none` 并把两个共享库追加进 natives jar；
Windows 先用 mingw-w64 把 `native/windows/lwjgl2_ime_fix.c` 编译成
`out/lwjgl2_ime_fix.dll` / `out/lwjgl2_ime_fix64.dll`，再追加进 natives jar。
`native/` 只放源码和 `.def`，不提交编译产物。补丁 jar、辅助库、natives jar 与
完整 lwjgl jar 的 `size` / `sha1` 写进 `out/manifest.json`。

`cache/` 放上游源码与官方 jar；缺失时自动从 GitHub / BMCLAPI 拉取，之后可离线构建。

冒烟测试（Linux 需要 X 显示；Wayland 下走 XWayland）：

```bash
javac -cp cache/lwjgl-2.9.4-nightly-20150209.jar -d /tmp/probe tools/probe/ImeProbe.java
unzip -q out/lwjgl-platform-2.9.4-nightly-20150209-ime-fix-natives-linux.jar -d /tmp/natives
java -cp /tmp/probe:out/repacked/lwjgl-2.9.4-nightly-20150209-ime-fix.jar \
    -Djava.library.path=/tmp/natives ImeProbe 10
```

Windows 上把 `out/lwjgl-platform-<版本>-ime-fix-natives-windows.jar` 解压到 natives 目录，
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
