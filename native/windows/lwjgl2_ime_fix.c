/*
 * LWJGL2 窗口 IME 关联的 JNI 辅助库。
 *
 * Windows 上游 native 没导入 imm32，Java 侧只能通过这个小 DLL 调用
 * ImmAssociateContext。关闭用 NULL，恢复用 IACE_DEFAULT，与 SDL 的 Windows
 * 后端一致，避免保存的旧 HIMC 在 TSF 输入法下为空时无法恢复。
 *
 * 不使用 jni.h：交叉编译时 JDK 的 Linux jni_md.h 会把 x86 的 JNICALL 定义成
 * cdecl；这里只声明用到的 JNI ABI 类型。
 *
 * 由 tools/installer.py 用 mingw-w64 交叉编译成 lwjgl2_ime_fix(.64).dll，
 * 编译产物写到 out/，不提交进仓库。
 */
#include <windows.h>
#include <imm.h>

#ifndef IACE_DEFAULT
#define IACE_DEFAULT 0x0010
#endif

typedef void *JNIEnv;
typedef void *jclass;
typedef long long jlong;
typedef unsigned char jboolean;

BOOL WINAPI DllMain(HINSTANCE instance, DWORD reason, LPVOID reserved) {
	(void)instance;
	(void)reason;
	(void)reserved;
	return TRUE;
}

__stdcall void Java_org_lwjgl_opengl_WindowsDisplay_nSetImeEnabled(
		JNIEnv *env, jclass cls, jlong hwnd_ptr, jboolean enabled) {
	HWND hwnd = (HWND)(INT_PTR)hwnd_ptr;
	(void)env;
	(void)cls;
	if (enabled)
		ImmAssociateContextEx(hwnd, NULL, IACE_DEFAULT);
	else
		ImmAssociateContext(hwnd, NULL);
}
