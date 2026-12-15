package com.kentoxicatd.fusion;

import android.app.PendingIntent;
import android.content.*;
import android.os.*;
import androidx.media3.common.*;
import androidx.media3.common.audio.AudioProcessor;
import androidx.media3.exoplayer.DefaultRenderersFactory;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.exoplayer.audio.*;
import androidx.media3.session.*;
import java.util.*;

@androidx.annotation.OptIn(markerClass = androidx.media3.common.util.UnstableApi.class)
public final class PlaybackService extends MediaSessionService implements Player.Listener {
    static final String BIND = "com.kentoxicatd.fusion.LOCAL";
    final class LocalBinder extends Binder {
        PlaybackService service() { return PlaybackService.this; }
    }

    ExoPlayer player;
    EqualizerSettings eq;
    final EqualizerProcessor processor = new EqualizerProcessor();
    final Map<String,Track> queued = new HashMap<>();
    private MediaSession session;
    private SharedPreferences prefs;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable checkpoint = new Runnable() {
        @Override public void run() {
            save(player.getCurrentMediaItem(), player.getCurrentPosition());
            handler.postDelayed(this, 5000);
        }
    };

    @Override public void onCreate() {
        super.onCreate();
        prefs = getSharedPreferences("fusion", MODE_PRIVATE);
        eq = new EqualizerSettings(getSharedPreferences("equalizer10", MODE_PRIVATE));
        DefaultRenderersFactory renderers = new DefaultRenderersFactory(this) {
            @Override protected AudioSink buildAudioSink(Context context, boolean floats, boolean params) {
                // Compressed passthrough and hardware offload bypass application PCM filters.
                DefaultAudioSink output = new DefaultAudioSink.Builder(context)
                        .setEnableFloatOutput(false)
                        .setAudioProcessors(new AudioProcessor[]{processor}).build();
                return new ForwardingAudioSink(output) {
                    @Override public int getFormatSupport(Format format) {
                        return MimeTypes.AUDIO_RAW.equals(format.sampleMimeType)
                                ? super.getFormatSupport(format) : SINK_FORMAT_UNSUPPORTED;
                    }
                    @Override public boolean supportsFormat(Format format) {
                        return getFormatSupport(format) != SINK_FORMAT_UNSUPPORTED;
                    }
                    @Override public AudioOffloadSupport getFormatOffloadSupport(Format format) {
                        return AudioOffloadSupport.DEFAULT_UNSUPPORTED;
                    }
                };
            }
        };
        player = new ExoPlayer.Builder(this, renderers)
                .setAudioAttributes(AudioAttributes.DEFAULT, true)
                .setHandleAudioBecomingNoisy(true).setWakeMode(C.WAKE_MODE_LOCAL)
                .build();
        player.addListener(this);
        PendingIntent activity = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        session = new MediaSession.Builder(this, player).setSessionActivity(activity).build();
    }

    @Override public IBinder onBind(Intent intent) {
        if (BIND.equals(intent.getAction())) return new LocalBinder();
        return super.onBind(intent);
    }

    @Override public MediaSession onGetSession(MediaSession.ControllerInfo info) { return session; }

    Track current() {
        MediaItem m = player.getCurrentMediaItem();
        return m == null ? null : queued.get(m.mediaId);
    }

    void start(List<Track> list, int index, long position) {
        List<MediaItem> items = new ArrayList<>();
        for (Track t : list) items.add(t.item());
        save(player.getCurrentMediaItem(), player.getCurrentPosition());
        queued.clear();
        for (Track t : list) queued.put(t.id(), t);
        player.setMediaItems(items, index, position);
        player.prepare();
        player.play();
    }

    void toggle() {
        if (player.getPlaybackState() == Player.STATE_ENDED) player.seekToDefaultPosition();
        else if (player.getPlayWhenReady() && player.getPlayerError() == null) {
            player.pause();
            return;
        }
        if (player.getPlaybackState() == Player.STATE_IDLE) player.prepare();
        player.play();
    }

    private void save(MediaItem item, long position) {
        if (item == null) return;
        Track t = queued.get(item.mediaId);
        if (t == null || !t.video()) return;
        boolean done = t.duration() > 0 && position >= t.duration() - 1000;
        prefs.edit().putLong("pos:" + t.id(), done ? 0 : position).apply();
    }

    @Override public void onPositionDiscontinuity(Player.PositionInfo old, Player.PositionInfo next, int reason) {
        if (reason != Player.DISCONTINUITY_REASON_REMOVE && old.mediaItemIndex != next.mediaItemIndex) {
            save(old.mediaItem, old.positionMs);
        }
    }

    @Override public void onIsPlayingChanged(boolean playing) {
        handler.removeCallbacks(checkpoint);
        if (playing) handler.postDelayed(checkpoint, 5000);
        else save(player.getCurrentMediaItem(), player.getCurrentPosition());
    }

    @Override public void onMediaItemTransition(MediaItem item, int reason) {
        applyEqualizer();
    }

    void applyEqualizer() {
        Track t = current();
        processor.setLevels(eq.forPlayback(t != null && t.video()));
    }

    @Override public void onDestroy() {
        handler.removeCallbacks(checkpoint);
        save(player.getCurrentMediaItem(), player.getCurrentPosition());
        player.removeListener(this);
        session.release();
        player.release();
        super.onDestroy();
    }
}
