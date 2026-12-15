/*
 * LWJGL2 XIM 焦点的 JNI 辅助库。
 *
 * LWJGL2 的 Java 侧没有暴露 XSetICFocus / XUnsetICFocus，这里通过 libX11
 * 运行时符号调用。运行时加载 libX11，不在链接期依赖 32 位 X11 开发库。
 *
 * 不使用 jni.h：这里只声明用到的 JNI ABI 类型，避免不同架构头文件差异。
 *
 * 由 tools/installer.py 用 gcc -m32 / -m64 编译成
 * liblwjgl2_ime_fix.so / liblwjgl2_ime_fix64.so，编译产物写到 out/，
 * 不提交进仓库。
 */
typedef void *JNIEnv;
typedef void *jclass;
typedef long long jlong;
typedef unsigned char jboolean;

#define RTLD_LAZY 0x00001
#define RTLD_NOLOAD 0x00004

extern void *dlopen(const char *filename, int flags);
extern void *dlsym(void *handle, const char *symbol);

static void *x11_handle(void) {
	static void *handle;
	if (!handle)
		handle = dlopen("libX11.so.6", RTLD_LAZY | RTLD_NOLOAD);
	if (!handle)
		handle = dlopen("libX11.so.6", RTLD_LAZY);
	return handle;
}

void Java_org_lwjgl_opengl_LinuxKeyboard_nSetICFocus(
		JNIEnv *env, jclass cls, jlong xic_ptr, jboolean focused) {
	typedef void (*XICFocusProc)(void *);
	void *handle = x11_handle();
	XICFocusProc proc;
	(void)env;
	(void)cls;
	if (!handle || xic_ptr == 0)
		return;
	proc = (XICFocusProc)dlsym(handle, focused ? "XSetICFocus" : "XUnsetICFocus");
	if (proc)
		proc((void *)(unsigned long)xic_ptr);
}
