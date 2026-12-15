package com.kentoxicatd.fusion;

import android.app.Dialog;
import android.content.res.ColorStateList;
import android.graphics.*;
import android.view.*;
import android.widget.*;
import androidx.core.view.*;
import java.util.*;
import static com.kentoxicatd.fusion.FusionUi.MATCH;
import static com.kentoxicatd.fusion.FusionUi.WRAP;
import static com.kentoxicatd.fusion.EqualizerDsp.*;

final class EqualizerPanel extends Dialog {
    private final FusionUi ui;
    private final PlaybackService service;
    private final EqualizerSettings settings;
    private final SeekBar[] sliders = new SeekBar[PREAMP + 1];
    private final TextView[] values = new TextView[PREAMP + 1];
    private final Switch enabled;
    private final TextView preset;
    private final Curve graph;
    private boolean syncing;

    EqualizerPanel(FusionUi ui, PlaybackService service) {
        super(ui, ui.light ? android.R.style.Theme_Material_Light_NoActionBar
                : android.R.style.Theme_Material_NoActionBar);
        this.ui = ui;
        this.service = service;
        settings = service.eq;
        LinearLayout root = ui.box(true);
        root.setBackgroundColor(ui.bg);
        Window window = getWindow();
        WindowCompat.setDecorFitsSystemWindows(window, false);
        ViewCompat.setOnApplyWindowInsetsListener(root, (v, wi) -> {
            androidx.core.graphics.Insets bars = wi.getInsets(WindowInsetsCompat.Type.systemBars()
                    | WindowInsetsCompat.Type.displayCutout());
            v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return wi;
        });
        setContentView(root);
        WindowInsetsControllerCompat system = WindowCompat.getInsetsController(window, root);
        system.setAppearanceLightStatusBars(ui.light);
        system.setAppearanceLightNavigationBars(ui.light);
        LinearLayout header = ui.put(root, ui.box(false), MATCH, 54, 0);
        ui.pad(header, 8, 0);
        ui.button(header, R.drawable.ic_back, "Done", this::dismiss);
        ui.put(header, ui.label("Equalizer", 21, ui.ink, true), 0, MATCH, 1);
        enabled = ui.put(header, toggle(ui.getString(R.string.enable_equalizer), settings.enabled), WRAP, 48, 0);
        ui.gap(header, 12);

        ScrollView scroll = ui.put(root, new ScrollView(ui), MATCH, 0, 1);
        scroll.setFillViewport(true);
        LinearLayout body = ui.box(true);
        ui.pad(body, 16, 4);
        scroll.addView(body);
        graph = ui.put(body, new Curve(ui), MATCH, 96, 3);
        graph.setBackground(ui.round(ui.panel, 16));
        LinearLayout actions = ui.put(body, ui.box(false), MATCH, 54, 0);
        preset = ui.put(actions, ui.chip("", false, this::choose), 0, 42, 1);
        preset.setGravity(Gravity.CENTER_VERTICAL);
        android.graphics.drawable.Drawable arrow = ui.getDrawable(R.drawable.ic_chevron);
        arrow.setTint(ui.accent);
        preset.setCompoundDrawablesWithIntrinsicBounds(null, null, arrow, null);
        ui.gap(actions, 8);
        ui.put(actions, ui.chip("Reset", false, () -> select("Flat")), WRAP, 42, 0);
        ui.button(actions, R.drawable.ic_dots, "Manage presets", this::manage);

        LinearLayout scope = ui.put(body, ui.box(false), MATCH, 40, 0);
        Switch music = ui.put(scope, toggle("Music only", settings.musicOnly), WRAP, MATCH, 0);
        ui.gap(scope, 8);
        ui.put(scope, ui.label("Music only", 14, ui.ink, false), 0, MATCH, 1);
        ui.put(scope, ui.label("Gain (dB)", 12, ui.muted, false), WRAP, MATCH, 0);
        scope.setOnClickListener(v -> music.toggle());
        music.setOnCheckedChangeListener((v, checked) -> {
            settings.musicOnly = checked;
            commit();
        });
        enabled.setOnCheckedChangeListener((v, checked) -> {
            if (syncing) return;
            settings.enabled = checked;
            commit();
        });

        addSlider(body, PREAMP, "Preamp");
        for (int i = 0; i < PREAMP; i++) {
            String name = HZ[i] < 1000 ? HZ[i] + " Hz" : HZ[i] / 1000 + " kHz";
            addSlider(body, i, name);
        }
        ui.gap(body, 8);
        refresh();
    }

    private Switch toggle(String name, boolean checked) {
        Switch toggle = new Switch(ui);
        toggle.setContentDescription(name);
        int[][] states = {{android.R.attr.state_checked}, {}};
        toggle.setThumbTintList(new ColorStateList(states, new int[]{ui.accent, ui.muted}));
        toggle.setTrackTintList(new ColorStateList(states, new int[]{ui.tint, ui.panel}));
        toggle.setChecked(checked);
        return toggle;
    }

    private void addSlider(LinearLayout body, int index, String name) {
        LinearLayout row = ui.put(body, ui.box(false), MATCH, 40, 1);
        ui.put(row, ui.label(name, 13, index == PREAMP ? ui.accent : ui.ink, true), 62, MATCH, 0);
        SeekBar slider = sliders[index] = ui.put(row, new SeekBar(ui) {
            @Override protected synchronized void onDraw(Canvas canvas) {
                super.onDraw(canvas);
                if (getProgress() != 24) {
                    float x = getWidth() / 2f;
                    canvas.drawLine(x, getHeight()/2f - ui.dp(5), x, getHeight()/2f + ui.dp(5), center);
                }
            }
            private final Paint center = new Paint();
            {
                center.setColor(ui.muted);
                center.setStrokeWidth(ui.dp(1));
            }
        }, 0, MATCH, 1);
        slider.setMax(48);
        slider.setThumbTintList(ColorStateList.valueOf(ui.accent));
        slider.setProgressTintList(ColorStateList.valueOf(ui.accent));
        slider.setProgressBackgroundTintList(ColorStateList.valueOf(ui.tint));
        values[index] = ui.put(row, ui.label("", 13, ui.muted, true), 48, MATCH, 0);
        values[index].setGravity(Gravity.END | Gravity.CENTER_VERTICAL);
        values[index].setOnClickListener(v -> edit(index, 0));
        slider.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            public void onStartTrackingTouch(SeekBar bar) {}
            public void onStopTrackingTouch(SeekBar bar) {}
            public void onProgressChanged(SeekBar bar, int n, boolean user) {
                if (!syncing && user) edit(index, (n - 24) / 2.0);
            }
        });
    }

    private void edit(int index, double db) {
        settings.levels[index] = db;
        settings.preset = "Custom";
        settings.enabled = true;
        service.applyEqualizer();
        ui.main.removeCallbacks(save);
        ui.main.postDelayed(save, 150);
        enabled.setChecked(true);
        preset.setText(settings.preset);
        showLevel(index);
        graph.invalidate();
    }

    private final Runnable save = this::saveChanges;
    private void saveChanges() { settings.persist(); }

    @Override protected void onStop() {
        ui.main.removeCallbacks(save);
        settings.persist();
        super.onStop();
    }

    private void select(String name) {
        settings.select(name);
        settings.enabled = true;
        commit();
    }

    private void commit() {
        service.applyEqualizer();
        settings.persist();
        refresh();
    }

    private void refresh() {
        syncing = true;
        enabled.setChecked(settings.enabled);
        preset.setText(settings.preset);
        for (int i = 0; i <= PREAMP; i++) showLevel(i);
        graph.invalidate();
        syncing = false;
    }

    private void showLevel(int i) {
        double gain = settings.levels[i];
        sliders[i].setProgress(24 + (int) (gain * 2));
        String number = gain == 0 ? "0.0" : String.format(Locale.ROOT, "%+.1f", gain);
        String name = i == PREAMP ? "Preamp" : HZ[i] + " Hz";
        sliders[i].setContentDescription(name + ", " + number + " dB");
        values[i].setText(number);
        values[i].setTextColor(gain == 0 ? ui.muted : ui.accent);
        values[i].setContentDescription("Reset " + name + " to zero");
    }

    private void choose() {
        List<String> names = new ArrayList<>(EqualizerSettings.BUILT_INS.keySet());
        names.addAll(settings.custom.keySet());
        ui.dialog("Presets").setSingleChoiceItems(names.toArray(new String[0]), names.indexOf(settings.preset),
                (d, i) -> { d.dismiss(); select(names.get(i)); }).show();
    }

    private void manage() {
        String[] actions = {"Save current preset", "Rename preset", "Delete preset"};
        ui.dialog("Custom presets").setItems(actions, (d, action) -> {
            if (action == 0) { askName(null); return; }
            String[] names = settings.custom.keySet().toArray(new String[0]);
            if (names.length == 0) { ui.toast("Save a custom preset first"); return; }
            ui.dialog(actions[action]).setItems(names, (v, i) -> {
                String name = names[i];
                if (action == 1) askName(name);
                else ui.dialog("Delete “" + name + "”?").setNegativeButton("Cancel", null)
                        .setPositiveButton("Delete", (confirm, index) -> {
                            settings.delete(name);
                            commit();
                        }).show();
            }).show();
        }).show();
    }

    private void askName(String old) {
        EditText text = new EditText(ui);
        text.setSingleLine();
        text.setHint("Preset name");
        text.setHintTextColor(ui.muted);
        text.setTextColor(ui.ink);
        text.setText(old);
        ui.pad(text, 22, 12);
        ui.dialog(old == null ? "Save preset" : "Rename preset").setView(text)
                .setNegativeButton("Cancel", null).setPositiveButton("Save", (d, i) -> {
                    String name = text.getText().toString().trim();
                    if (name.isEmpty() || name.equalsIgnoreCase("Custom") || settings.custom.containsKey(name)
                            || EqualizerSettings.BUILT_INS.keySet().stream().anyMatch(name::equalsIgnoreCase)) {
                        ui.toast("Choose a unique preset name");
                        return;
                    }
                    settings.save(name, old == null ? settings.levels : settings.custom.get(old));
                    if (old == null || old.equals(settings.preset)) settings.preset = name;
                    if (old != null) settings.delete(old);
                    commit();
                }).show();
    }

    private final class Curve extends View {
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path path = new Path();

        Curve(FusionUi ui) {
            super(ui);
            setContentDescription("Frequency response");
        }

        @Override protected void onDraw(Canvas canvas) {
            float left = ui.dp(36), right = getWidth() - ui.dp(14);
            float bottom = getHeight() - ui.dp(23), top = ui.dp(10);
            float mid = (top + bottom) / 2;
            int rate = service.processor.rate;
            double upper = Math.min(20000, rate * .5);
            double span = Math.log(upper / 20);
            double[] gains = settings.enabled ? settings.levels : FLAT;
            double extent = 15;
            for (int i = 0; i <= 160; i++) {
                double hz = 20 * Math.exp(i * span / 160);
                samples[i] = response(gains, hz, rate);
                if (Math.abs(samples[i]) > 15) extent = 30;
            }
            float scale = (float) ((bottom - top) / (2 * extent));
            paint.setStyle(Paint.Style.FILL);
            paint.setTextSize(ui.dp(10));
            paint.setStrokeWidth(1);
            for (int i = -1; i <= 1; i++) {
                int db = i * (extent == 15 ? 12 : 24);
                float y = mid - db * scale;
                paint.setColor(ui.muted);
                paint.setAlpha(i == 0 ? 120 : 60);
                canvas.drawLine(left, y, right, y, paint);
                paint.setColor(ui.muted);
                canvas.drawText(db > 0 ? "+" + db : String.valueOf(db), ui.dp(9), y + ui.dp(3), paint);
            }
            for (int i = 0; i < PREAMP && HZ[i] < upper; i += 2) {
                float x = left + (right - left) * (float) (Math.log(HZ[i] / 20.0) / span);
                paint.setAlpha(45);
                canvas.drawLine(x, top, x, bottom, paint);
                paint.setColor(ui.muted);
                canvas.drawText(HZ[i] < 1000 ? String.valueOf(HZ[i]) : HZ[i] / 1000 + "k",
                        x - ui.dp(7), bottom + ui.dp(15), paint);
            }
            path.reset();
            for (int i = 0; i <= 160; i++) {
                float x = left + (right - left) * i / 160;
                float y = mid - (float) samples[i] * scale;
                if (i == 0) path.moveTo(x, y); else path.lineTo(x, y);
            }
            paint.setStyle(Paint.Style.STROKE);
            paint.setColor(settings.enabled ? ui.accent : ui.muted);
            paint.setStrokeWidth(ui.dp(2));
            canvas.drawPath(path, paint);
            path.lineTo(right, mid); path.lineTo(left, mid); path.close();
            paint.setStyle(Paint.Style.FILL);
            paint.setAlpha(50);
            canvas.drawPath(path, paint);
        }
        private final double[] samples = new double[161];
    }
}
