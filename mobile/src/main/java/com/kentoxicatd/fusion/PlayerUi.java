package com.kentoxicatd.fusion;

import android.content.*;
import android.content.res.Configuration;
import android.graphics.Color;

import android.os.*;
import android.view.*;
import android.widget.*;
import androidx.core.view.*;
import androidx.media3.common.*;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.ui.PlayerView;
import java.util.*;

@androidx.annotation.OptIn(markerClass = androidx.media3.common.util.UnstableApi.class)
abstract class PlayerUi extends FusionUi implements Player.Listener {
    PlaybackService service;
    ExoPlayer player;
    LinearLayout root;
    boolean expanded, full, dragging;
    private PlayerView screen;
    private ImageView play, shuffle, repeat;
    private SeekBar seek;
    private TextView elapsed, total;
    private ProgressBar miniProgress;
    private final Runnable clock = new Runnable() {
        @Override public void run() { tick(); main.postDelayed(this, 500); }
    };

    abstract void render();
    abstract void queue();
    abstract void options(Track t);
    abstract void libraryPage();

    private final ServiceConnection connection = new ServiceConnection() {
        @Override public void onServiceConnected(ComponentName n, IBinder b) {
            service = ((PlaybackService.LocalBinder) b).service();
            player = service.player;
            player.addListener(PlayerUi.this);
            render();
        }
        @Override public void onServiceDisconnected(ComponentName n) {
            service = null; player = null;
            render();
        }
    };

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        prefs = getSharedPreferences("fusion", MODE_PRIVATE);
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        root = box(true);
        setContentView(root);
        ViewCompat.setOnApplyWindowInsetsListener(root, (v, wi) -> {
            androidx.core.graphics.Insets bars = wi.getInsets(WindowInsetsCompat.Type.systemBars()
                    | WindowInsetsCompat.Type.displayCutout() | WindowInsetsCompat.Type.ime());
            if (full) v.setPadding(0, 0, 0, 0);
            else v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return wi;
        });
        bindService(new Intent(this, PlaybackService.class).setAction(PlaybackService.BIND),
                connection, BIND_AUTO_CREATE);
    }

    @Override protected void onStart() { super.onStart(); clock.run(); }
    @Override protected void onStop() { main.removeCallbacks(clock); super.onStop(); }
    @Override protected void onDestroy() {
        if (screen != null) screen.setPlayer(null);
        if (player != null) player.removeListener(this);
        unbindService(connection);
        images.shutdownNow();
        main.removeCallbacksAndMessages(null);
        super.onDestroy();
    }

    @Override public void onConfigurationChanged(Configuration config) {
        super.onConfigurationChanged(config);
        if (expanded && current() != null && current().video())
            full = config.orientation == Configuration.ORIENTATION_LANDSCAPE;
        render();
    }

    Track current() { return service == null ? null : service.current(); }

    @Override public void onMediaItemTransition(MediaItem item, int reason) {
        main.post(() -> { if (!isDestroyed()) render(); });
    }

    @Override public void onPlayerError(PlaybackException error) {
        toast("Can't play this file. Check access and codec support.");
    }

    @Override public void onEvents(Player p, Player.Events events) { tick(); }

    void frame() {
        if (screen != null) screen.setPlayer(null);
        screen = null; play = shuffle = repeat = null;
        miniProgress = null; seek = null; dragging = false;
        root.removeAllViews();
        palette();
        Track t = current();
        if (t == null) expanded = false;
        if (!expanded || !t.video()) full = false;
        root.setBackgroundColor(full ? Color.BLACK : bg);
        WindowInsetsControllerCompat bars = WindowCompat.getInsetsController(getWindow(), root);
        bars.setAppearanceLightStatusBars(light && !full);
        bars.setAppearanceLightNavigationBars(light && !full);
        if (full) {
            bars.setSystemBarsBehavior(WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            bars.hide(WindowInsetsCompat.Type.systemBars());
        } else bars.show(WindowInsetsCompat.Type.systemBars());
        ViewCompat.requestApplyInsets(root);
        if (expanded) nowPlaying(t); else libraryPage();
        tick();
    }

    private void tick() {
        if (player == null) return;
        boolean running = player.getPlayWhenReady() && player.getPlaybackState() != Player.STATE_ENDED
                && player.getPlayerError() == null;
        root.setKeepScreenOn(expanded && current() != null && current().video() && running);
        if (play != null) {
            play.setImageResource(running ? R.drawable.ic_pause : R.drawable.ic_play);
            play.setContentDescription(running ? "Pause" : "Play");
        }
        long duration = Math.max(0, player.getDuration());
        long position = player.getCurrentPosition();
        int progress = duration == 0 ? 0 : (int) (position * 10000L / duration);
        if (miniProgress != null) miniProgress.setProgress(progress);
        if (seek != null && !dragging) {
            seek.setProgress(progress);
            elapsed.setText(Track.time(position));
            total.setText(Track.time(duration));
        }
        if (shuffle != null) {
            shuffle.setColorFilter(player.getShuffleModeEnabled() ? accent : muted);
            int mode = player.getRepeatMode();
            repeat.setImageResource(mode == Player.REPEAT_MODE_ONE ? R.drawable.ic_repeat_one : R.drawable.ic_repeat);
            repeat.setColorFilter(mode == Player.REPEAT_MODE_OFF ? muted : accent);
        }
    }

    void begin(List<Track> items, int index) {
        if (service == null) { toast("Player is starting"); return; }
        Track t = items.get(index);
        long saved = t.video() ? prefs.getLong("pos:" + t.id(), 0) : 0;
        if (saved > 2000) {
            dialog("Resume at " + Track.time(saved) + "?").setMessage(t.title())
                    .setPositiveButton("Resume", (d, i) -> startAt(items, index, saved))
                    .setNegativeButton("Start over", (d, i) -> startAt(items, index, 0)).show();
        } else startAt(items, index, 0);
    }

    private void startAt(List<Track> items, int index, long pos) {
        expanded = true;
        full = items.get(index).video() && getResources().getConfiguration().orientation == 2;
        service.start(items, index, pos);
    }

    String subtitle(Track t) {
        if (t.video()) return t.folder();
        if (t.artist().isEmpty()) return t.album().isEmpty() ? t.folder() : t.album();
        return t.artist() + (t.album().isEmpty() ? "" : "  ·  " + t.album());
    }

    void mini() {
        Track t = current();
        if (t == null) return;
        LinearLayout row = put(root, box(false), MATCH, 68, 0);
        touch(row, tint, 16, () -> { expanded = true; render(); });
        pad(row, 10, 0);
        cover(put(row, art(9), 46, 46, 0), t, false);
        gap(row, 12);
        LinearLayout info = put(row, box(true), 0, MATCH, 1);
        put(info, label(t.title(), 15, ink, true), MATCH, 23, 0);
        put(info, label(subtitle(t), 12, muted, false), MATCH, 20, 0);
        play = button(row, R.drawable.ic_play, "Play", service::toggle);
        button(row, R.drawable.ic_next, "Next", player::seekToNextMediaItem);
        miniProgress = put(root, new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal),
                MATCH, 3, 0);
        miniProgress.setMax(10000);
        miniProgress.setProgressTintList(android.content.res.ColorStateList.valueOf(accent));
    }

    private void nowPlaying(Track t) {
        if (!full) {
            LinearLayout header = put(root, box(false), MATCH, 60, 0);
            pad(header, 8, 0);
            button(header, R.drawable.ic_chevron, "Minimize", () -> { expanded = false; render(); });
            TextView title = put(header, label("Now playing", 16, ink, true), 0, MATCH, 1);
            title.setGravity(Gravity.CENTER);
            button(header, R.drawable.ic_dots, "More", () -> options(t));
        }
        boolean landscape = getResources().getConfiguration().orientation == Configuration.ORIENTATION_LANDSCAPE;
        LinearLayout body = put(root, box(!landscape), MATCH, 0, 1);
        if (t.video()) {
            screen = put(body, new PlayerView(this), landscape ? 0 : MATCH, landscape ? MATCH : 0, 1);
            screen.setShowSubtitleButton(true);
            // Media3 also invokes the listener when restoring the button state.
            screen.setFullscreenButtonState(full);
            screen.setFullscreenButtonClickListener(value -> {
                if (full != value) { full = value; render(); }
            });
            screen.setPlayer(player);
            if (full) return;
        }
        if (!t.video()) pad(body, 22, 8);
        if (!t.video()) {
            FrameLayout area = put(body, new FrameLayout(this), landscape ? 0 : MATCH, landscape ? MATCH : 0, 1);
            ImageView image = art(26);
            area.addView(image, new FrameLayout.LayoutParams(1, 1, Gravity.CENTER));
            area.addOnLayoutChangeListener((v,l,top,r,b,ol,ot,or,ob) -> {
                int side = Math.min(Math.min(r-l, b-top), dp(490));
                if (side > 0) image.setLayoutParams(new FrameLayout.LayoutParams(side, side, Gravity.CENTER));
            });
            cover(image, t, true);
            gap(body, 18);
        }
        LinearLayout controls = put(body, box(true), landscape ? 0 : MATCH, WRAP, landscape ? (t.video() ? .85f : 1.4f) : 0);
        if (t.video()) pad(controls, landscape ? 8 : 22, 8);
        put(controls, label(t.title(), 23, ink, true), MATCH, 36, 0);
        put(controls, label(subtitle(t), 15, muted, false), MATCH, 24, 0);
        if (!t.video()) timeline(controls);
        LinearLayout transport = put(controls, box(false), MATCH, 80, 0);
        transport.setGravity(Gravity.CENTER);
        shuffle = button(transport, R.drawable.ic_shuffle, "Shuffle", () ->
                player.setShuffleModeEnabled(!player.getShuffleModeEnabled()));
        put(transport, new Space(this), 0, 1, 1);
        button(transport, R.drawable.ic_previous, "Previous", player::seekToPrevious);
        gap(transport, 6);
        play = put(transport, icon(R.drawable.ic_play, onAccent, "Play"), 66, 66, 0);
        touch(play, accent, 36, service::toggle);
        pad(play, 16, 16);
        gap(transport, 6);
        button(transport, R.drawable.ic_next, "Next", player::seekToNextMediaItem);
        put(transport, new Space(this), 0, 1, 1);
        repeat = button(transport, R.drawable.ic_repeat, "Repeat", () ->
                player.setRepeatMode((player.getRepeatMode() + 2) % 3));
        LinearLayout tools = put(controls, box(false), MATCH, 56, 0);
        button(tools, R.drawable.ic_eq, "Equalizer", this::equalizer);
        float speed = player.getPlaybackParameters().speed;
        TextView rate = put(tools, label(getString(R.string.rate, String.valueOf(speed)), 15, accent, true), 0, 48, 1);
        rate.setGravity(Gravity.CENTER);
        touch(rate, 0, 22, () -> dialog("Playback speed").setItems(
                new String[]{"0.5×","0.75×","1×","1.25×","1.5×","1.75×","2×"}, (d,i) -> {
                    player.setPlaybackSpeed(.5f + i * .25f);
                    rate.setText(getString(R.string.rate, String.valueOf(player.getPlaybackParameters().speed)));
                }).show());
        button(tools, R.drawable.ic_queue, "Queue", this::queue);
    }

    private void timeline(LinearLayout controls) {
        seek = put(controls, new SeekBar(this), MATCH, 46, 0);
        seek.setMax(10000);
        seek.setProgressTintList(android.content.res.ColorStateList.valueOf(accent));
        seek.setThumbTintList(android.content.res.ColorStateList.valueOf(accent));
        LinearLayout time = put(controls, box(false), MATCH, 20, 0);
        elapsed = put(time, label("", 12, muted, false), 0, MATCH, 1);
        total = put(time, label("", 12, muted, false), WRAP, MATCH, 0);
        seek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            public void onStartTrackingTouch(SeekBar s) { dragging = true; }
            public void onStopTrackingTouch(SeekBar s) {
                if (player.getDuration() > 0) player.seekTo(s.getProgress() * player.getDuration() / 10000);
                dragging = false;
            }
            public void onProgressChanged(SeekBar s, int n, boolean user) {
                if (user) elapsed.setText(Track.time(n * Math.max(0, player.getDuration()) / 10000));
            }
        });
    }

    void equalizer() {
        if (service != null) new EqualizerPanel(this, service).show();
        else toast("Player is starting");
    }
}
