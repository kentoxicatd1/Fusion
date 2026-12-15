package com.kentoxicatd.fusion;

import android.net.Uri;
import androidx.media3.common.MediaItem;
import androidx.media3.common.MediaMetadata;
import java.util.Collections;
import java.util.Locale;

record Track(String id, String title, String artist, String album, String folder,
             long duration, long modified, boolean video, String subtitle) {
    static String extension(String path) {
        return path.substring(path.lastIndexOf('.') + 1).toLowerCase(Locale.ROOT);
    }

    static String time(long ms) {
        long seconds = Math.max(0, ms / 1000);
        return seconds < 3600
                ? String.format(Locale.ROOT, "%d:%02d", seconds / 60, seconds % 60)
                : String.format(Locale.ROOT, "%d:%02d:%02d", seconds / 3600, (seconds / 60) % 60, seconds % 60);
    }

    boolean matches(String query) {
        return (title + " " + artist + " " + album + " " + folder).toLowerCase(Locale.ROOT)
                .contains(query.trim().toLowerCase(Locale.ROOT));
    }

    MediaItem item() {
        MediaItem.Builder b = new MediaItem.Builder().setMediaId(id).setUri(id)
                .setMediaMetadata(new MediaMetadata.Builder().setTitle(title).setArtist(artist)
                        .setAlbumTitle(album).setMediaType(video ? MediaMetadata.MEDIA_TYPE_VIDEO
                                : MediaMetadata.MEDIA_TYPE_MUSIC).build());
        if (!subtitle.isEmpty()) {
            String mime = switch (extension(subtitle)) {
                case "vtt" -> "text/vtt";
                case "ass", "ssa" -> "text/x-ssa";
                default -> "application/x-subrip";
            };
            b.setSubtitleConfigurations(Collections.singletonList(new MediaItem.SubtitleConfiguration.Builder(Uri.parse(subtitle))
                    .setLabel("External").setMimeType(mime).build()));
        }
        return b.build();
    }
}
