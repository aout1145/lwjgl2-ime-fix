package lwjgl2imefix.installer;

import java.io.BufferedOutputStream;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Enumeration;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipInputStream;
import java.util.zip.ZipOutputStream;

/** 生成确定性补丁 jar，并读取安装器内嵌资源。 */
final class JarBuilder {
    private JarBuilder() {}

    static byte[] readResource(String name) throws IOException {
        InputStream in = JarBuilder.class.getResourceAsStream(name);
        if (in == null) {
            throw new IOException("安装器 jar 缺少资源: " + name);
        }
        try {
            return readAll(in);
        } finally {
            in.close();
        }
    }

    static void writeClassJar(Path official, byte[] patchJar, Path temp)
            throws IOException {
        Map<String, byte[]> replacements = new LinkedHashMap<String, byte[]>();
        try (ZipInputStream zin = new ZipInputStream(new ByteArrayInputStream(patchJar))) {
            ZipEntry entry;
            while ((entry = zin.getNextEntry()) != null) {
                if (!entry.isDirectory() && !entry.getName().startsWith("META-INF/")) {
                    replacements.put(entry.getName(), readAll(zin));
                }
            }
        }

        int replaced = 0;
        try (ZipFile source = new ZipFile(official.toFile());
                ZipOutputStream out = openZip(temp)) {
            Enumeration<? extends ZipEntry> entries = source.entries();
            while (entries.hasMoreElements()) {
                ZipEntry entry = entries.nextElement();
                byte[] data = readEntry(source, entry);
                byte[] patch = replacements.remove(entry.getName());
                if (patch != null) {
                    data = patch;
                    replaced++;
                }
                writeStored(out, entry.getName(), data);
            }
            for (Map.Entry<String, byte[]> entry : replacements.entrySet()) {
                writeStored(out, entry.getKey(), entry.getValue());
            }
        }
        if (replaced == 0) {
            throw new IOException("补丁 jar 与官方 " + official.getFileName() + " 没有同名条目");
        }
    }

    static void writeNatives(
            Path official, Map<String, byte[]> helpers, boolean patchLinux, Path temp)
            throws IOException {
        int changed = 0;
        try (ZipFile source = new ZipFile(official.toFile());
                ZipOutputStream out = openZip(temp)) {
            Enumeration<? extends ZipEntry> entries = source.entries();
            while (entries.hasMoreElements()) {
                ZipEntry entry = entries.nextElement();
                byte[] data = readEntry(source, entry);
                if (patchLinux
                        && ("liblwjgl.so".equals(entry.getName())
                                || "liblwjgl64.so".equals(entry.getName()))) {
                    data = patchMarker(data, entry.getName());
                    changed++;
                }
                writeStored(out, entry.getName(), data);
            }
            for (Map.Entry<String, byte[]> entry : helpers.entrySet()) {
                writeStored(out, entry.getKey(), entry.getValue());
            }
        }
        if (patchLinux && changed == 0) {
            throw new IOException("官方 natives-linux jar 里没有找到 liblwjgl*.so");
        }
    }

    private static byte[] readEntry(ZipFile source, ZipEntry entry) throws IOException {
        if (entry.isDirectory()) {
            return new byte[0];
        }
        try (InputStream in = source.getInputStream(entry)) {
            return readAll(in);
        }
    }

    private static byte[] patchMarker(byte[] blob, String name) throws IOException {
        byte[] marker = "@im=none\0".getBytes(StandardCharsets.US_ASCII);
        int first = -1;
        int hits = 0;
        for (int pos = indexOf(blob, marker, 0);
                pos >= 0;
                pos = indexOf(blob, marker, pos + marker.length)) {
            if (first < 0) {
                first = pos;
            }
            hits++;
        }
        if (hits != 1) {
            throw new IOException(name + ": 期望 @im=none 恰好出现 1 次，实际 " + hits + " 次");
        }
        byte[] patched = blob.clone();
        for (int i = 0; i < marker.length; i++) {
            patched[first + i] = 0;
        }
        return patched;
    }

    private static int indexOf(byte[] data, byte[] pattern, int from) {
        for (int i = from; i <= data.length - pattern.length; i++) {
            boolean match = true;
            for (int j = 0; j < pattern.length; j++) {
                if (data[i + j] != pattern[j]) {
                    match = false;
                    break;
                }
            }
            if (match) {
                return i;
            }
        }
        return -1;
    }

    private static ZipOutputStream openZip(Path temp) throws IOException {
        OutputStream out = Files.newOutputStream(temp);
        return new ZipOutputStream(new BufferedOutputStream(out), StandardCharsets.UTF_8);
    }

    private static void writeStored(ZipOutputStream out, String name, byte[] data)
            throws IOException {
        ZipEntry entry = new ZipEntry(name);
        entry.setTime(0L);
        entry.setMethod(ZipEntry.STORED);
        entry.setSize(data.length);
        entry.setCompressedSize(data.length);
        CRC32 crc = new CRC32();
        crc.update(data);
        entry.setCrc(crc.getValue());
        out.putNextEntry(entry);
        out.write(data);
        out.closeEntry();
    }

    private static byte[] readAll(InputStream in) throws IOException {
        ByteArrayOutputStream buffer = new ByteArrayOutputStream();
        byte[] block = new byte[8192];
        int count;
        while ((count = in.read(block)) != -1) {
            buffer.write(block, 0, count);
        }
        return buffer.toByteArray();
    }
}
