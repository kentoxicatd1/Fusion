package com.kentoxicatd.fusion;

import android.app.AlertDialog;
import android.content.*;
import android.content.res.ColorStateList;
import android.graphics.*;
import android.graphics.drawable.*;
import android.media.MediaMetadataRetriever;
import android.net.Uri;
import android.os.*;
import android.text.TextUtils;
import android.util.LruCache;
import android.view.*;
import android.widget.*;
import androidx.activity.ComponentActivity;
import java.util.concurrent.*;

abstract class FusionUi extends ComponentActivity {
    static final int MATCH = -1, WRAP = -2;
    int bg, panel, ink, muted, accent, tint, onAccent;
    boolean light;
    SharedPreferences prefs;
    final Handler main = new Handler(Looper.getMainLooper());
    final ExecutorService images = Executors.newFixedThreadPool(2);
    final LruCache<String, Bitmap> covers = new LruCache<>(12 * 1024) {
        @Override protected int sizeOf(String k, Bitmap b) { return 1 + b.getByteCount() / 1024; }
    };

    void palette() {
        light = prefs.getBoolean("light", false);
        bg = light ? 0xfff7f6fb : 0xff12131a;
        panel = light ? 0xffffffff : 0xff1d202b;
        ink = light ? 0xff242037 : 0xfff2effc;
        muted = light ? 0xff635c7a : 0xffa1a5ba;
        accent = light ? 0xff6644cc : 0xffb29aff;
        tint = light ? 0xffe9e1fb : 0xff30274b;
        onAccent = light ? Color.WHITE : 0xff19132b;
    }

    int dp(int n) { return Math.round(n * getResources().getDisplayMetrics().density); }

    <T extends View> T put(ViewGroup parent, T child, int w, int h, float weight) {
        parent.addView(child, new LinearLayout.LayoutParams(w < 0 ? w : dp(w), h < 0 ? h : dp(h), weight));
        return child;
    }

    void pad(View v, int x, int y) { v.setPadding(dp(x), dp(y), dp(x), dp(y)); }

    LinearLayout box(boolean vertical) {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(vertical ? LinearLayout.VERTICAL : LinearLayout.HORIZONTAL);
        l.setGravity(Gravity.CENTER_VERTICAL);
        return l;
    }

    TextView label(String s, int size, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(size);
        t.setTextColor(color);
        t.setGravity(Gravity.CENTER_VERTICAL);
        if (bold) t.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        t.setSingleLine(true);
        t.setEllipsize(TextUtils.TruncateAt.END);
        return t;
    }

    GradientDrawable round(int color, int radius) {
        GradientDrawable d = new GradientDrawable();
        d.setCornerRadius(dp(radius));
        d.setColor(color);
        return d;
    }

    void touch(View v, int color, int radius, Runnable click) {
        v.setBackground(new RippleDrawable(ColorStateList.valueOf(0x448e7be1), round(color, radius),
                round(Color.WHITE, radius)));
        v.setOnClickListener(x -> click.run());
    }

    TextView chip(String s, boolean active, Runnable click) {
        TextView t = label(s, 14, active ? onAccent : ink, true);
        t.setGravity(Gravity.CENTER);
        touch(t, active ? accent : panel, 24, click);
        pad(t, 16, 0);
        return t;
    }

    ImageView icon(int res, int color, String desc) {
        ImageView v = new ImageView(this);
        v.setImageResource(res);
        v.setColorFilter(color);
        v.setContentDescription(desc);
        v.setScaleType(ImageView.ScaleType.FIT_CENTER);
        return v;
    }

    ImageView button(LinearLayout row, int res, String desc, Runnable click) {
        ImageView v = put(row, icon(res, ink, desc), 48, 48, 0);
        touch(v, 0, 28, click);
        pad(v, 12, 12);
        return v;
    }

    void gap(LinearLayout row, int size) { put(row, new Space(this), size, size, 0); }

    AlertDialog.Builder dialog(String name) {
        return new AlertDialog.Builder(this, light ? android.R.style.Theme_Material_Light_Dialog_Alert
                : android.R.style.Theme_Material_Dialog_Alert).setTitle(name);
    }

    void toast(String s) { Toast.makeText(this, s, Toast.LENGTH_SHORT).show(); }

    ImageView art(int radius) {
        ImageView v = new ImageView(this);
        v.setScaleType(ImageView.ScaleType.CENTER_CROP);
        v.setBackground(round(tint, radius));
        v.setClipToOutline(true);
        return v;
    }

    void cover(ImageView v, Track t, boolean large) {
        String key = t.id() + ":" + t.modified() + ":" + large;
        v.setTag(key);
        Bitmap hit = covers.get(key);
        if (hit != null) { v.setImageBitmap(hit); return; }
        v.setImageResource(R.drawable.fusion);
        images.execute(() -> {
            if (!key.equals(v.getTag())) return;
            int size = large ? 800 : 160;
            Bitmap b = extract(t, size);
            if (b == null) b = waveform(size, t.title().hashCode());
            covers.put(key, b);
            Bitmap result = b;
            main.post(() -> { if (key.equals(v.getTag())) v.setImageBitmap(result); });
        });
    }

    private Bitmap extract(Track t, int size) {
        MediaMetadataRetriever r = new MediaMetadataRetriever();
        try {
            r.setDataSource(getApplicationContext(), Uri.parse(t.id()));
            if (t.video()) {
                if (Build.VERSION.SDK_INT >= 27)
                    return r.getScaledFrameAtTime(1000000, MediaMetadataRetriever.OPTION_CLOSEST_SYNC, size * 2, size);
                return r.getFrameAtTime();
            }
            byte[] data = r.getEmbeddedPicture();
            if (data == null) return null;
            BitmapFactory.Options opt = new BitmapFactory.Options();
            opt.inJustDecodeBounds = true;
            BitmapFactory.decodeByteArray(data, 0, data.length, opt);
            opt.inJustDecodeBounds = false;
            opt.inSampleSize = Math.max(1, Math.max(opt.outWidth, opt.outHeight) / size);
            return BitmapFactory.decodeByteArray(data, 0, data.length, opt);
        } catch (RuntimeException e) { return null; }
        finally { try { r.release(); } catch (Exception ignored) {} }
    }

    static Bitmap waveform(int size, int seed) {
        Bitmap b = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888);
        Canvas c = new Canvas(b);
        c.scale(size / 400f, size / 400f);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        float hue = seed == 0 ? 254 : 175 + Math.floorMod(seed, 145);
        int top = Color.HSVToColor(new float[]{hue, .55f, .95f});
        int bottom = Color.HSVToColor(new float[]{(hue + 55) % 360, .8f, .28f});
        p.setShader(new LinearGradient(60, 0, 340, 400, top, bottom, Shader.TileMode.CLAMP));
        c.drawRect(0, 0, 400, 400, p);
        p.setShader(null);
        p.setStyle(Paint.Style.STROKE);
        p.setColor(0x3cffffff);
        for (int i = 0; i < 24; i++) {
            Path path = new Path();
            for (int x = 0; x <= 400; x += 2) {
                float y = (float) (130 + i * 6 + 65 * Math.sin(x * .019 + i * .11 + seed % 7));
                if (x == 0) path.moveTo(x, y); else path.lineTo(x, y);
            }
            c.drawPath(path, p);
        }
        p.setColor(0xfff6efff);
        p.setStrokeWidth(14);
        p.setStrokeCap(Paint.Cap.ROUND);
        p.setStrokeJoin(Paint.Join.ROUND);
        Path pulse = new Path();
        pulse.moveTo(95, 200); pulse.lineTo(141, 200); pulse.lineTo(180, 116);
        pulse.lineTo(227, 284); pulse.lineTo(264, 200); pulse.lineTo(305, 200);
        c.drawPath(pulse, p);
        return b;
    }
}
