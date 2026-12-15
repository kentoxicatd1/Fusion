package com.kentoxicatd.fusion;

import android.content.*;
import android.database.Cursor;
import android.media.MediaMetadataRetriever;
import android.net.Uri;
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;
import android.util.AtomicFile;
import org.json.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

final class Library {
    private final Context context;
    private final AtomicFile cache;
    private final ContentResolver resolver;
    private static final String[] COLUMNS = {Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME,
            Document.COLUMN_MIME_TYPE, Document.COLUMN_LAST_MODIFIED, Document.COLUMN_SIZE};

    Library(Context context) {
        this.context = context;
        cache = new AtomicFile(new File(context.getFilesDir(), "tracks.json"));
        resolver = context.getContentResolver();
    }

    static String name(Uri uri) {
        String part = DocumentsContract.isTreeUri(uri) ? DocumentsContract.getTreeDocumentId(uri)
                : uri.getLastPathSegment();
        if (part == null) return uri.toString();
        return part.substring(Math.max(part.lastIndexOf('/'), part.lastIndexOf(':')) + 1);
    }

    Map<String,Track> load() {
        Map<String,Track> tracks = new LinkedHashMap<>();
        try {
            JSONArray rows = new JSONArray(new String(cache.readFully(), StandardCharsets.UTF_8));
            for (int i = 0; i < rows.length(); i++) {
                JSONArray a = rows.getJSONArray(i);
                Track t = new Track(a.getString(0), a.getString(1), a.getString(2), a.getString(3),
                        a.getString(4), a.getLong(5), a.getLong(6), a.getBoolean(7), a.getString(8));
                tracks.put(t.id(), t);
            }
        } catch (IOException | JSONException ignored) { /* Rebuilt on scan. */ }
        return tracks;
    }

    private void save(Collection<Track> tracks) throws IOException {
        JSONArray rows = new JSONArray();
        for (Track t : tracks) {
            rows.put(new JSONArray().put(t.id()).put(t.title()).put(t.artist()).put(t.album())
                    .put(t.folder()).put(t.duration()).put(t.modified()).put(t.video()).put(t.subtitle()));
        }
        FileOutputStream out = cache.startWrite();
        try {
            out.write(rows.toString().getBytes(StandardCharsets.UTF_8));
            cache.finishWrite(out);
        } catch (IOException e) {
            cache.failWrite(out);
            throw e;
        }
    }

    private record Source(Uri uri, String name, String folder, boolean video, long modified) {}
    private record Directory(Uri uri, String label) {}
    record Result(Map<String,Track> tracks, int errors) {}

    Result scan(Map<String,Track> existing, java.util.function.IntConsumer progress) {
        Map<String,Source> files = new LinkedHashMap<>();
        Map<String,String> subtitles = new HashMap<>();
        Set<String> visited = new HashSet<>();
        int errors = 0;
        for (UriPermission permission : resolver.getPersistedUriPermissions()) {
            if (!permission.isReadPermission()) continue;
            Uri root = permission.getUri();
            boolean tree = DocumentsContract.isTreeUri(root);
            Deque<Directory> todo = new ArrayDeque<>();
            todo.add(new Directory(tree ? DocumentsContract.buildChildDocumentsUriUsingTree(root,
                    DocumentsContract.getTreeDocumentId(root)) : root, tree ? name(root) : "Files"));
            while (!todo.isEmpty()) {
                Directory dir = todo.remove();
                if (!visited.add(dir.uri.toString())) continue;
                try (Cursor c = resolver.query(dir.uri, COLUMNS, null, null, null)) {
                    if (c == null) { errors++; continue; }
                    while (c.moveToNext()) {
                        String id = c.getString(0), file = c.getString(1), type = c.getString(2);
                        if (file == null || file.startsWith(".")) continue;
                        if (tree && Document.MIME_TYPE_DIR.equals(type)) {
                            todo.add(new Directory(DocumentsContract.buildChildDocumentsUriUsingTree(root, id), file));
                            continue;
                        }
                        if (!c.isNull(4) && c.getLong(4) == 0) continue;
                        Uri uri = tree ? DocumentsContract.buildDocumentUriUsingTree(root, id) : root;
                        String key = uri.getAuthority() + "/" + id;
                        String ext = Track.extension(file);
                        if (ext.matches("srt|ass|ssa|vtt")) {
                            subtitles.put(stem(key), uri.toString());
                            continue;
                        }
                        boolean video = (type != null && type.startsWith("video/"))
                                || ext.matches("mp4|mkv|webm|mov|avi|m4v|ts|flv|wmv|3gp|mpeg|mpg");
                        if (video || (type != null && type.startsWith("audio/"))
                                || ext.matches("mp3|flac|wav|m4a|aac|ogg|opus|wma|alac|aiff|mka")) {
                            files.put(key, new Source(uri, file, dir.label, video, c.getLong(3)));
                        }
                    }
                } catch (RuntimeException e) { errors++; }
            }
        }
        Map<String,Track> found = new LinkedHashMap<>();
        for (Map.Entry<String,Source> entry : files.entrySet()) {
            if (Thread.currentThread().isInterrupted()) return new Result(existing, errors);
            Source src = entry.getValue();
            String id = src.uri.toString();
            String sub = src.video ? subtitles.getOrDefault(stem(entry.getKey()), "") : "";
            Track t = existing.get(id);
            if (t == null || t.modified() != src.modified || !t.subtitle().equals(sub)) {
                t = metadata(src, sub);
            }
            found.put(id, t);
            if (found.size() % 25 == 0) progress.accept(found.size());
        }
        try { save(found.values()); } catch (IOException e) { errors++; }
        return new Result(found, errors);
    }

    private static String stem(String path) {
        int dot = path.lastIndexOf('.');
        return dot > path.lastIndexOf('/') ? path.substring(0, dot) : path;
    }

    private Track metadata(Source s, String sub) {
        String title = stem(s.name), artist = "", album = "";
        long duration = 0;
        MediaMetadataRetriever r = new MediaMetadataRetriever();
        try {
            r.setDataSource(context, s.uri);
            if (!s.video) {
                title = read(r, MediaMetadataRetriever.METADATA_KEY_TITLE, title);
                artist = read(r, MediaMetadataRetriever.METADATA_KEY_ARTIST, artist);
                album = read(r, MediaMetadataRetriever.METADATA_KEY_ALBUM, album);
            }
            duration = Long.parseLong(read(r, MediaMetadataRetriever.METADATA_KEY_DURATION, "0"));
        } catch (RuntimeException ignored) {
            // Some files playable by ExoPlayer have no platform metadata.
        } finally {
            try { r.release(); } catch (Exception ignored) {}
        }
        return new Track(s.uri.toString(), title, artist, album, s.folder, duration, s.modified, s.video, sub);
    }

    private static String read(MediaMetadataRetriever r, int key, String fallback) {
        String value = r.extractMetadata(key);
        return value == null || value.trim().isEmpty() ? fallback : value.trim();
    }
}
