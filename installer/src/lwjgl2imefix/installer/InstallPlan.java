package lwjgl2imefix.installer;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Properties;

/** 从安装器内部 install.properties 读取当前 LWJGL 线的输入/输出清单。 */
final class InstallPlan {
    private static final String[] ROLES = {
        "lwjgl", "lwjgl-platform", "natives-linux", "natives-windows"
    };

    static final class FileRef {
        final String path;
        final String sha1;
        final long size;

        FileRef(String path, String sha1, long size) {
            this.path = path;
            this.sha1 = sha1;
            this.size = size;
        }

        Path resolve(Path libraries, String what) throws IOException {
            return resolveUnder(libraries, path, what);
        }
    }

    final String lwjglVersion;
    final Map<String, FileRef> inputs;
    final Map<String, FileRef> outputs;

    private InstallPlan(
            String lwjglVersion,
            Map<String, FileRef> inputs,
            Map<String, FileRef> outputs) {
        this.lwjglVersion = lwjglVersion;
        this.inputs = inputs;
        this.outputs = outputs;
    }

    static InstallPlan load(String lwjglVersion) throws IOException {
        Properties props = new Properties();
        InputStream in = InstallPlan.class.getResourceAsStream("/data/install.properties");
        if (in == null) {
            throw new IOException("安装器 jar 缺少资源: /data/install.properties");
        }
        try {
            props.load(in);
        } finally {
            in.close();
        }

        String targetList = props.getProperty("targets");
        if (targetList == null) {
            throw new IOException("install.properties 缺少 targets");
        }
        if (!Arrays.asList(targetList.split(",")).contains(lwjglVersion)) {
            throw new IOException(
                    "不支持的 lwjgl 版本: " + lwjglVersion + "（支持: " + targetList.replace(',', '、') + "）");
        }

        Map<String, FileRef> inputs = new LinkedHashMap<String, FileRef>();
        Map<String, FileRef> outputs = new LinkedHashMap<String, FileRef>();
        for (String role : ROLES) {
            FileRef input = readRef(props, "input", lwjglVersion, role);
            if (input != null) {
                inputs.put(role, input);
            }
            FileRef output = readRef(props, "output", lwjglVersion, role);
            if (output != null) {
                outputs.put(role, output);
            }
        }
        requireRole(inputs, "lwjgl");
        requireRole(inputs, "natives-linux");
        requireRole(inputs, "natives-windows");
        requireRole(outputs, "lwjgl");
        requireRole(outputs, "natives-linux");
        requireRole(outputs, "natives-windows");
        if (outputs.containsKey("lwjgl-platform") != inputs.containsKey("lwjgl-platform")) {
            throw new IOException("install.properties 的 lwjgl-platform 输入与输出不一致");
        }
        return new InstallPlan(lwjglVersion, inputs, outputs);
    }

    boolean hasPlatformOutput() {
        return outputs.containsKey("lwjgl-platform");
    }

    private static FileRef readRef(
            Properties props, String kind, String target, String role) throws IOException {
        String prefix = kind + "." + target + "." + role + ".";
        String path = props.getProperty(prefix + "path");
        if (path == null) {
            return null;
        }
        String sha1 = props.getProperty(prefix + "sha1");
        String sizeText = props.getProperty(prefix + "size");
        if (sha1 == null || sizeText == null) {
            throw new IOException("install.properties 的 " + prefix + " 字段不完整");
        }
        if ("input".equals(kind) && sha1.isEmpty()) {
            throw new IOException("install.properties 缺少输入库 sha1: " + prefix);
        }
        long size;
        try {
            size = Long.parseLong(sizeText);
        } catch (NumberFormatException e) {
            throw new IOException("install.properties 的 " + prefix + "size 无效: " + sizeText);
        }
        if (size < 0) {
            throw new IOException("install.properties 的 " + prefix + "size 不能为负");
        }
        return new FileRef(path, sha1, size);
    }

    private static void requireRole(Map<String, FileRef> refs, String role) throws IOException {
        if (!refs.containsKey(role)) {
            throw new IOException("install.properties 缺少 " + role + " 条目");
        }
    }

    static Path resolveUnder(Path base, String relative, String what) throws IOException {
        Path path = Paths.get(relative);
        if (path.isAbsolute()) {
            throw new IOException(what + " 不能是绝对路径: " + relative);
        }
        Path resolved = base.resolve(path).normalize();
        if (!resolved.startsWith(base)) {
            throw new IOException(what + " 越出 libraries 目录: " + relative);
        }
        return resolved;
    }

    static void verifyFile(Path path, FileRef expected, String what) throws IOException {
        if (!Files.isRegularFile(path)) {
            throw new IOException("缺少" + what + ": " + path);
        }
        if (expected.sha1.isEmpty()) {
            return;
        }
        long actualSize = Files.size(path);
        if (actualSize != expected.size) {
            throw new IOException(what + " 大小不符: " + path
                    + "（实际 " + actualSize + "，期望 " + expected.size + "）");
        }
        String actualSha1 = sha1(path);
        if (!actualSha1.equalsIgnoreCase(expected.sha1)) {
            throw new IOException(what + " sha1 不符: " + path
                    + "（实际 " + actualSha1 + "，期望 " + expected.sha1 + "）");
        }
    }

    static String sha1(Path path) throws IOException {
        MessageDigest digest;
        try {
            digest = MessageDigest.getInstance("SHA-1");
        } catch (NoSuchAlgorithmException e) {
            throw new IOException("JDK 不支持 SHA-1", e);
        }
        try (InputStream in = Files.newInputStream(path)) {
            byte[] block = new byte[8192];
            int count;
            while ((count = in.read(block)) != -1) {
                digest.update(block, 0, count);
            }
        }
        StringBuilder hex = new StringBuilder(40);
        for (byte value : digest.digest()) {
            hex.append(Character.forDigit((value >> 4) & 0xf, 16));
            hex.append(Character.forDigit(value & 0xf, 16));
        }
        return hex.toString();
    }
}
