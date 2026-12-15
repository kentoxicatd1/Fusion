package com.kentoxicatd.fusion;

import org.junit.Test;
import static org.junit.Assert.*;

public class TrackTest {
    @Test public void formatsTime() {
        assertEquals("0:00", Track.time(-1));
        assertEquals("0:59", Track.time(59999));
        assertEquals("1:00", Track.time(60000));
        assertEquals("1:00:05", Track.time(3605000));
    }

    @Test public void searchesMetadata() {
        Track t = new Track("uri", "Morning", "Blue Current", "Night Map", "無題", 0, 0, false, "");
        assertTrue(t.matches(" morning "));
        assertTrue(t.matches("BLUE"));
        assertTrue(t.matches("Map"));
        assertTrue(t.matches("無題"));
        assertFalse(t.matches("Unknown"));
    }

    @Test public void normalizesExtensions() {
        assertEquals("mp4", Track.extension("video.1.MP4"));
        assertEquals("srt", Track.extension("content://provider/path%2Fmovie.SRT"));
    }
}
