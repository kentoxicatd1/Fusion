package com.kentoxicatd.fusion;

import android.app.AlertDialog;
import android.content.*;
import android.net.Uri;
import android.os.*;
import android.provider.DocumentsContract;
import android.text.*;
import android.view.*;
import android.view.inputmethod.InputMethodManager;
import android.widget.*;
import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import org.json.*;
import java.util.*;
import java.util.concurrent.*;

public final class MainActivity extends PlayerUi {
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private Library library;
    private Map<String,Track> tracks = new LinkedHashMap<>();
    private final Map<String,List<String>> playlists = new LinkedHashMap<>();
    private static final String[] TABS = {"Music", "Videos", "Playlists"};
    private static final String[] GROUPS = {"Songs", "Albums", "Artists", "Folders"};
    private static final String[] SORTS = {"Title", "Artist", "Album", "Duration", "Newest first"};
    private int tab, group, sort, scanCount;
    private String detail, query = "";
    private boolean searching, scanning;
    private LinearLayout content;
    private ListView list;
    private int first, offset;
    private final ActivityResultLauncher<Uri> tree = registerForActivityResult(
            new ActivityResultContracts.OpenDocumentTree(), uri -> {
                if (uri != null) addSources(Collections.singletonList(uri));
            });
    private final ActivityResultLauncher<String[]> files = registerForActivityResult(
            new ActivityResultContracts.OpenMultipleDocuments(), uris -> {
                if (!uris.isEmpty()) addSources(uris);
            });

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        library = new Library(getApplicationContext());
        sort = prefs.getInt("sort", 0);
        readPlaylists();
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override public void handleOnBackPressed() {
                if (full) full = false;
                else if (expanded) expanded = false;
                else if (searching) clearSearch();
                else if (detail != null) { detail = null; resetPosition(); }
                else if (tab != 0 || group != 0) { switchTab(0); return; }
                else { moveTaskToBack(true); return; }
                render();
            }
        });
        render();
        worker.execute(() -> {
            Map<String,Track> cached = library.load();
            main.post(() -> {
                if (isDestroyed()) return;
                tracks = cached;
                if (!expanded) render();
                if (!cached.isEmpty() || !getContentResolver().getPersistedUriPermissions().isEmpty()) scan();
            });
        });
    }

    @Override protected void onDestroy() { worker.shutdownNow(); super.onDestroy(); }

    private void addSources(List<Uri> uris) {
        int failed = 0;
        for (Uri uri : uris) {
            try { getContentResolver().takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION); }
            catch (SecurityException e) { failed++; }
        }
        if (failed > 0) toast("Some files could not be saved. Try adding their folder.");
        if (tab == 2) switchTab(0);
        scan();
    }

    private void scan() {
        if (scanning) { rescan = true; return; }
        scanning = true;
        scanCount = 0;
        render();
        Map<String, Track> old = tracks;
        worker.execute(() -> {
            Library.Result r = library.scan(old, n -> main.post(() -> {
                scanCount = n;
                if (progress != null) progress.setText(getString(R.string.scanning, n));
            }));
            main.post(() -> {
                if (isDestroyed()) return;
                scanning = false;
                tracks = r.tracks();
                if (r.errors() > 0) toast("Some files were inaccessible. Check Library sources.");
                if (rescan) { rescan = false; scan(); return; }
                if (old.isEmpty() && !tracks.isEmpty() && tab == 0
                        && tracks.values().stream().allMatch(Track::video)) tab = 1;
                if (!expanded) render();
            });
        });
    }

    private boolean rescan;
    private TextView progress;

    private void add() {
        dialog("Add to library").setItems(new String[]{"Add folder", "Choose files"}, (d, i) -> {
            if (i == 0) tree.launch(null);
            else files.launch(new String[]{"audio/*", "video/*"});
        }).show();
    }

    private void settings() {
        dialog("Fusion settings").setItems(new String[]{"Library sources", "Rescan library",
                light ? "Use dark theme" : "Use light theme", "Equalizer", "About Fusion"}, (d,i) -> {
            switch (i) {
                case 0 -> sources();
                case 1 -> scan();
                case 2 -> { prefs.edit().putBoolean("light", !light).apply(); render(); }
                case 3 -> equalizer();
                case 4 -> dialog("Fusion 1.1.0").setMessage("Local music and video for Android\n\n"
                        + "Fusion is licensed under GPLv3. Playback uses AndroidX Media3 (Apache 2.0).")
                        .setPositiveButton("OK", null).show();
            }
        }).show();
    }

    private void sources() {
        List<UriPermission> permissions = getContentResolver().getPersistedUriPermissions();
        List<String> items = new ArrayList<>();
        for (UriPermission grant : permissions) {
            Uri uri = grant.getUri();
            items.add((DocumentsContract.isTreeUri(uri) ? "Folder  ·  " : "File  ·  ") + Library.name(uri));
        }
        dialog("Library sources").setItems(items.toArray(new String[0]), (d,i) ->
                dialog("Remove " + items.get(i) + "?").setMessage("Your files will stay on the device.")
                        .setPositiveButton("Remove", (v,j) -> {
                            try {
                                getContentResolver().releasePersistableUriPermission(
                                        permissions.get(i).getUri(), Intent.FLAG_GRANT_READ_URI_PERMISSION);
                            } catch (SecurityException ignored) {}
                            scan();
                        }).setNegativeButton("Cancel", null).show())
                .setPositiveButton("Add", (d,i) -> add()).setNegativeButton("Close", null).show();
    }

    void render() {
        if (list != null && list.getChildCount() > 0) {
            first = list.getFirstVisiblePosition();
            offset = list.getChildAt(0).getTop();
        }
        list = null;
        progress = null;
        frame();
    }

    private void resetPosition() { list = null; first = offset = 0; }

    private void clearSearch() {
        getSystemService(InputMethodManager.class).hideSoftInputFromWindow(root.getWindowToken(), 0);
        query = ""; searching = false; resetPosition();
    }

    private void switchTab(int t) {
        tab = t; group = 0; detail = null;
        clearSearch();
        render();
    }

    void libraryPage() {
        LinearLayout header = put(root, box(false), MATCH, 64, 0);
        pad(header, 12, 0);
        if (searching) {
            button(header, R.drawable.ic_back, "Back", () -> { clearSearch(); render(); });
            EditText search = put(header, new EditText(this), 0, 50, 1);
            search.setSingleLine();
            search.setHint("Search library");
            search.setHintTextColor(muted);
            search.setTextColor(ink);
            search.setText(query);
            search.setSelection(query.length());
            search.setBackground(null);
            search.addTextChangedListener(new TextWatcher() {
                public void beforeTextChanged(CharSequence s, int a, int b, int c) {}
                public void onTextChanged(CharSequence s, int a, int b, int c) {}
                public void afterTextChanged(Editable s) {
                    query = s.toString(); resetPosition(); populate();
                }
            });
            button(header, R.drawable.ic_close, "Clear", () -> search.setText(""));
            search.requestFocus();
            search.post(() -> getSystemService(InputMethodManager.class).showSoftInput(search, 0));
        } else {
            if (detail == null) {
                gap(header, 6);
                ImageView logo = new ImageView(this);
                logo.setImageResource(R.drawable.fusion);
                put(header, logo, 38, 38, 0);
                gap(header, 9);
            } else button(header, R.drawable.ic_back, "Back", () -> { detail = null; resetPosition(); render(); });
            put(header, label(detail == null ? "Fusion" : detail, 22, ink, true), 0, MATCH, 1);
            button(header, R.drawable.ic_search, "Search", () -> { searching = true; render(); });
            button(header, R.drawable.ic_plus, "Add", () -> {
                if (tab == 2 && detail == null) createPlaylist(null); else add();
            });
            button(header, R.drawable.ic_settings, "Settings", this::settings);
        }
        if (scanning) {
            progress = put(root, label(getString(R.string.scanning, scanCount), 12, accent, false), MATCH, 24, 0);
            pad(progress, 20, 0);
        }
        content = put(root, box(true), MATCH, 0, 1);
        populate();
        mini();
        LinearLayout bottom = put(root, box(false), MATCH, 72, 0);
        bottom.setBackgroundColor(panel);
        int[] ids = {R.drawable.ic_music, R.drawable.ic_video, R.drawable.ic_playlist};
        for (int i = 0; i < 3; i++) {
            final int page = i;
            int color = tab == i ? accent : muted;
            LinearLayout nav = put(bottom, box(true), 0, MATCH, 1);
            nav.setGravity(Gravity.CENTER);
            touch(nav, 0, 10, () -> switchTab(page));
            ImageView image = put(nav, icon(ids[i], color, null), 62, 32, 0);
            if (tab == i) image.setBackground(round(tint, 18));
            pad(image, 0, 4);
            put(nav, label(TABS[i], 12, color, true), WRAP, 22, 0);
        }
    }

    private String groupName(Track t) {
        String s = switch(group) {
            case 1 -> t.album();
            case 2 -> t.artist();
            default -> t.folder();
        };
        return s.isEmpty() ? (group == 1 ? "Unknown album" : "Unknown artist") : s;
    }

    private Comparator<Track> order() {
        Comparator<Track> byTitle = Comparator.comparing(Track::title, String.CASE_INSENSITIVE_ORDER);
        Comparator<Track> by = switch(sort) {
            case 1 -> Comparator.comparing(Track::artist, String.CASE_INSENSITIVE_ORDER);
            case 2 -> Comparator.comparing(Track::album, String.CASE_INSENSITIVE_ORDER);
            case 3 -> Comparator.comparingLong(Track::duration);
            case 4 -> Comparator.comparingLong(Track::modified).reversed();
            default -> byTitle;
        };
        return by.thenComparing(byTitle);
    }

    private void populate() {
        content.removeAllViews();
        if (tab == 0 && detail == null && !searching) {
            HorizontalScrollView scroll = put(content, new HorizontalScrollView(this), MATCH, 54, 0);
            scroll.setHorizontalScrollBarEnabled(false);
            LinearLayout chips = box(false);
            scroll.addView(chips);
            pad(chips, 16, 6);
            for (int i = 0; i < GROUPS.length; i++) {
                int g = i;
                put(chips, chip(GROUPS[i], group == i, () -> {
                    group = g; resetPosition(); populate();
                }), WRAP, 40, 0);
                gap(chips, 8);
            }
        }
        List<Track> shown = new ArrayList<>();
        if (tab == 2 && detail != null) {
            for (String id : playlists.get(detail)) {
                Track t = tracks.get(id);
                if (t != null && t.matches(query)) shown.add(t);
            }
        } else {
            for (Track t : tracks.values()) {
                if (t.video() != (tab == 1) || !t.matches(query)) continue;
                if (detail == null || detail.equals(groupName(t))) shown.add(t);
            }
            shown.sort(order());
        }
        boolean groups = detail == null && (tab == 2 || (tab == 0 && group > 0 && !searching));
        Map<String,List<Track>> grouped = new TreeMap<>(String.CASE_INSENSITIVE_ORDER.thenComparing(Comparator.naturalOrder()));
        if (groups && tab == 2) {
            playlists.forEach((name, ids) -> {
                if (!name.toLowerCase(Locale.ROOT).contains(query.toLowerCase(Locale.ROOT))) return;
                List<Track> entries = new ArrayList<>();
                for (String id : ids) if (tracks.containsKey(id)) entries.add(tracks.get(id));
                grouped.put(name, entries);
            });
        } else if (groups) {
            for (Track t : shown) grouped.computeIfAbsent(groupName(t), k -> new ArrayList<>()).add(t);
        }
        int count = groups ? grouped.size() : shown.size();
        if (count == 0) { empty(); return; }
        LinearLayout actions = put(content, box(false), MATCH, 56, 0);
        pad(actions, 14, 0);
        String heading = groups ? (tab == 2 ? "Playlists" : GROUPS[group])
                : (tab == 1 ? "Videos" : tab == 2 ? "Tracks" : "Songs");
        TextView countText = put(actions, label(heading + "  ·  " + count, 17, ink, true), 0, MATCH, 1);
        pad(countText, 6, 0);
        if (!groups) {
            button(actions, R.drawable.ic_play, "Play all", () -> begin(shown, 0)).setColorFilter(accent);
            if (tab != 2) button(actions, R.drawable.ic_sort, "Sort", () ->
                    dialog("Sort by").setSingleChoiceItems(SORTS, sort, (d,i) -> {
                        sort = i; prefs.edit().putInt("sort", i).apply();
                        d.dismiss(); resetPosition(); populate();
                    }).show());
        }
        List<String> names = new ArrayList<>(grouped.keySet());
        list = put(content, new ListView(this), MATCH, 0, 1);
        list.setDivider(null);
        list.setAdapter(new BaseAdapter() {
            public int getCount() { return count; }
            public Object getItem(int i) { return groups ? names.get(i) : shown.get(i); }
            public long getItemId(int i) { return i; }
            public View getView(int i, View view, ViewGroup parent) {
                Row row = view == null ? new Row() : (Row) view.getTag();
                if (groups) {
                    String name = names.get(i);
                    List<Track> members = grouped.get(name);
                    row.bind(members.isEmpty() ? null : members.get(0), name,
                            members.size() + (members.size() == 1 ? " track" : " tracks"), "",
                            tab == 2 ? () -> deletePlaylist(name) : null, false);
                } else {
                    Track t = shown.get(i);
                    row.bind(t, t.title(), subtitle(t), t.duration() > 0 ? Track.time(t.duration()) : "",
                            () -> options(t), t.equals(current()));
                }
                return row.row;
            }
        });
        list.setOnItemClickListener((parent,v,i,id) -> {
            if (groups) {
                detail = names.get(i); clearSearch(); render();
            } else {
                clearSearch(); begin(shown, i);
            }
        });
        list.setSelectionFromTop(first, offset);
    }

    private final class Row {
        final LinearLayout row = box(false);
        final ImageView image, more;
        final TextView title, sub, length;
        Row() {
            row.setTag(this);
            row.setPadding(dp(18), dp(8), dp(5), dp(8));
            image = put(row, art(11), tab == 1 ? 88 : 54, 54, 0);
            gap(row, 13);
            LinearLayout lines = put(row, box(true), 0, 54, 1);
            title = put(lines, label("", 16, ink, true), MATCH, 26, 0);
            sub = put(lines, label("", 13, muted, false), MATCH, 21, 0);
            gap(row, 8);
            length = put(row, label("", 12, muted, false), WRAP, 48, 0);
            more = button(row, R.drawable.ic_dots, "Options", () -> {});
            more.setFocusable(false);
            more.setColorFilter(muted);
        }
        void bind(Track t, String name, String info, String duration, Runnable action, boolean playing) {
            if (t != null) cover(image, t, false);
            else { image.setTag(null); image.setImageResource(R.drawable.fusion); }
            title.setText(name);
            title.setTextColor(playing ? accent : ink);
            length.setText(duration);
            sub.setText(info);
            more.setVisibility(action == null ? View.INVISIBLE : View.VISIBLE);
            more.setOnClickListener(v -> action.run());
        }
    }

    private void empty() {
        boolean find = !query.isEmpty();
        boolean playlistsPage = tab == 2;
        ScrollView scroll = put(content, new ScrollView(this), MATCH, 0, 1);
        scroll.setFillViewport(true);
        LinearLayout hero = box(true);
        hero.setGravity(Gravity.CENTER);
        scroll.addView(hero);
        pad(hero, 22, 12);
        ImageView logo = put(hero, art(32), 126, 126, 0);
        logo.setImageBitmap(waveform(360, 0));
        gap(hero, 24);
        String title = find ? "No matches" : playlistsPage ? (detail == null ? "Your playlists" : "No tracks yet")
                : scanning ? "Reading your library" : tab == 0 ? "Your music" : "Your videos";
        put(hero, label(title, 25, ink, true), WRAP, 40, 0);
        String hint = find ? "Try another search." : playlistsPage
                ? "Tap the menu beside a song or video to add it to a playlist."
                : "Choose a folder or files on your device.\nFusion keeps your library offline.";
        TextView desc = put(hero, label(hint, 15, muted, false), MATCH, WRAP, 0);
        desc.setSingleLine(false);
        desc.setGravity(Gravity.CENTER);
        desc.setLineSpacing(dp(4), 1);
        pad(desc, 2, 8);
        gap(hero, 16);
        if (find || scanning) return;
        if (playlistsPage) {
            if (detail == null) put(hero, chip("Create playlist", true, () -> createPlaylist(null)), 176, 50, 0);
            else put(hero, chip("Browse music", true, () -> switchTab(0)), 176, 50, 0);
        } else {
            put(hero, chip("Add folder", true, () -> tree.launch(null)), 176, 50, 0);
            gap(hero, 10);
            put(hero, chip("Choose files", false, () -> files.launch(new String[]{"audio/*","video/*"})), 176, 50, 0);
        }
    }

    private void readPlaylists() {
        try {
            JSONObject all = new JSONObject(prefs.getString("lists", "{}"));
            Iterator<String> keys = all.keys();
            while (keys.hasNext()) {
                String name = keys.next();
                JSONArray items = all.getJSONArray(name);
                List<String> ids = new ArrayList<>();
                for (int i = 0; i < items.length(); i++) ids.add(items.getString(i));
                playlists.put(name, ids);
            }
        } catch (JSONException e) { toast("Could not read playlists"); }
    }

    private void savePlaylists() {
        prefs.edit().putString("lists", new JSONObject(playlists).toString()).apply();
        if (!expanded) render();
    }

    private void createPlaylist(Track t) {
        EditText input = new EditText(this);
        input.setSingleLine();
        input.setHint("Playlist name");
        input.setTextColor(ink);
        input.setHintTextColor(muted);
        pad(input, 24, 12);
        dialog("New playlist").setView(input).setPositiveButton("Create", (d,i) -> {
            String name = input.getText().toString().trim();
            if (name.isEmpty() || playlists.keySet().stream().anyMatch(n -> n.equalsIgnoreCase(name))) {
                toast("Choose a unique playlist name"); return;
            }
            playlists.put(name, new ArrayList<>());
            if (t != null) playlists.get(name).add(t.id());
            savePlaylists();
            toast("Created " + name);
        }).setNegativeButton("Cancel", null).show();
    }

    private void deletePlaylist(String name) {
        dialog("Delete playlist?").setMessage(name).setNegativeButton("Cancel", null)
                .setPositiveButton("Delete", (d,i) -> { playlists.remove(name); savePlaylists(); }).show();
    }

    private void addToPlaylist(Track t) {
        List<String> names = new ArrayList<>(playlists.keySet());
        names.add("+  New playlist");
        dialog("Add to playlist").setItems(names.toArray(new String[0]), (d,i) -> {
            if (i == names.size()-1) { createPlaylist(t); return; }
            List<String> list = playlists.get(names.get(i));
            if (list.contains(t.id())) { toast("Already in " + names.get(i)); return; }
            list.add(t.id()); savePlaylists(); toast("Added to " + names.get(i));
        }).show();
    }

    void options(Track t) {
        List<String> items = new ArrayList<>(Arrays.asList("Add to playlist", "Play next", "Add to queue"));
        if (detail != null && tab == 2 && playlists.get(detail).contains(t.id())) items.add("Remove from playlist");
        dialog(t.title()).setItems(items.toArray(new String[0]), (d,i) -> {
            if (i == 0) addToPlaylist(t);
            else if (i == 3) { playlists.get(detail).remove(t.id()); savePlaylists(); }
            else if (current() == null) begin(Collections.singletonList(t), 0);
            else {
                service.queued.put(t.id(), t);
                player.addMediaItem(i == 1 ? player.getCurrentMediaItemIndex() + 1 : player.getMediaItemCount(), t.item());
                toast(i == 1 ? "Playing next" : "Added to queue");
            }
        }).show();
    }

    void queue() {
        if (current() == null) return;
        String[] titles = new String[player.getMediaItemCount()];
        for (int i = 0; i < titles.length; i++) {
            titles[i] = (i == player.getCurrentMediaItemIndex() ? "▶  " : "") + player.getMediaItemAt(i).mediaMetadata.title;
        }
        AlertDialog dialog = dialog("Play queue").setItems(titles, (d,i) -> {
            player.seekToDefaultPosition(i); player.prepare(); player.play();
        }).setPositiveButton("Close", null).show();
        dialog.getListView().setSelection(player.getCurrentMediaItemIndex());
        dialog.getListView().setOnItemLongClickListener((parent,v,i,id) -> {
            dialog.dismiss();
            dialog(titles[i]).setItems(new String[]{"Move up", "Move down", "Remove"}, (d,n) -> {
                if (n == 2) player.removeMediaItem(i);
                else player.moveMediaItem(i, Math.max(0, Math.min(titles.length-1, i + (n == 0 ? -1 : 1))));
                queue();
            }).show();
            return true;
        });
    }
}
