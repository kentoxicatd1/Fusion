package com.kentoxicatd.fusion;

import android.content.SharedPreferences;
import java.util.*;
import org.json.JSONArray;
import org.json.JSONException;

/** Gains in dB. The last slot holds the preamp, independent of the ten filters. */
final class EqualizerSettings {
    static final Map<String,double[]> BUILT_INS = new LinkedHashMap<>();
    static {
        BUILT_INS.put("Flat", EqualizerDsp.FLAT);
        BUILT_INS.put("Bass Boost", new double[]{7,6,4,2,0,0,0,0,0,0,0});
        BUILT_INS.put("Treble Boost", new double[]{0,0,0,0,0,0,2,4,6,7,0});
        BUILT_INS.put("Rock", new double[]{5,4,2,-2,-3,0,2,4,4,4,0});
        BUILT_INS.put("Pop", new double[]{-1,1,3,4,2,0,-1,-1,1,2,0});
        BUILT_INS.put("Jazz", new double[]{3,2,1,2,-1,-1,0,1,2,3,0});
        BUILT_INS.put("Classical", new double[]{4,3,2,1,-1,-1,0,2,3,4,0});
        BUILT_INS.put("Electronic", new double[]{5,4,1,-2,-1,1,0,2,4,5,0});
        BUILT_INS.put("Vocal", new double[]{-3,-2,-1,0,2,4,5,3,0,-1,0});
        BUILT_INS.put("Acoustic", new double[]{3,2,2,1,0,1,2,3,2,1,0});
        BUILT_INS.put("Loudness", new double[]{6,5,3,0,-1,-1,0,2,4,5,0});
    }

    private final SharedPreferences store;
    final Map<String,double[]> custom = new TreeMap<>(String.CASE_INSENSITIVE_ORDER);
    boolean enabled, musicOnly;
    String preset;
    double[] levels;

    EqualizerSettings(SharedPreferences store) {
        this.store = store;
        enabled = store.getBoolean("enabled", true);
        musicOnly = store.getBoolean("musicOnly", false);
        preset = store.getString("preset", "Flat");
        levels = decode(store.getString("levels", "[]"));
        store.getAll().forEach((key, value) -> {
            if (key.startsWith("saved:") && value instanceof String s)
                custom.put(key.substring(6), decode(s));
        });
    }

    private static double[] decode(String encoded) {
        double[] levels = EqualizerDsp.FLAT.clone();
        try {
            JSONArray values = new JSONArray(encoded);
            for (int i = 0; i < levels.length; i++) {
                double db = values.optDouble(i, 0);
                if (Double.isFinite(db)) levels[i] = Math.rint(Math.max(-12, Math.min(12, db)) * 2) / 2;
            }
        } catch (JSONException ignored) { /* Start flat if stored data is unreadable. */ }
        return levels;
    }

    void persist() {
        store.edit().putBoolean("enabled", enabled).putBoolean("musicOnly", musicOnly)
                .putString("preset", preset).putString("levels", Arrays.toString(levels)).apply();
    }

    void select(String name) {
        preset = name;
        levels = BUILT_INS.getOrDefault(name, custom.get(name)).clone();
    }

    void save(String name, double[] gains) {
        custom.put(name, gains.clone());
        store.edit().putString("saved:" + name, Arrays.toString(gains)).apply();
    }

    void delete(String name) {
        custom.remove(name);
        store.edit().remove("saved:" + name).apply();
        if (preset.equals(name)) preset = "Custom";
    }

    double[] forPlayback(boolean video) {
        return enabled && !(musicOnly && video) ? levels : EqualizerDsp.FLAT;
    }
}
