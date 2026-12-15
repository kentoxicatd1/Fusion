package com.kentoxicatd.fusion;

import java.nio.ByteBuffer;
import java.util.Arrays;

/** Per-stream filter history. Owned exclusively by the audio thread. */
final class EqualizerDsp {
    static final int[] HZ = {31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000};
    static final int PREAMP = HZ.length;
    static final double[] FLAT = new double[PREAMP + 1];
    private static final double Q = Math.sqrt(2);
    private final Band[] filters = new Band[PREAMP];
    private final double[] frame;
    private final int rampLength;
    private final double release;
    private double[] target;
    private int remaining;
    private double preamp, targetPreamp, limiter = 1;
    private boolean bypass;

    /** A peaking biquad expressed as a bandpass delta added to the dry sample. */
    private static final class Band {
        final double alpha, cosine;
        final double[] x1, x2, d1, d2;
        double k, a1, a2, nextK, nextA1, nextA2;

        Band(int hz, int rate, int channels) {
            double omega = 2 * Math.PI * hz / rate;
            // No samples above Nyquist exist. Never fold a high band down onto lower frequencies.
            alpha = 2 * hz < rate ? Math.sin(omega) / (2 * Q) : 0;
            cosine = Math.cos(omega);
            x1 = new double[channels]; x2 = new double[channels];
            d1 = new double[channels]; d2 = new double[channels];
        }

        void set(double db) {
            double a = Math.pow(10, db / 40);
            double norm = 1 / (1 + alpha / a);
            nextK = alpha * (a - 1 / a) * norm;
            nextA1 = -2 * cosine * norm;
            nextA2 = (1 - alpha / a) * norm;
        }

        void step(double fraction) {
            k += (nextK - k) * fraction;
            a1 += (nextA1 - a1) * fraction;
            a2 += (nextA2 - a2) * fraction;
        }

        double filter(double x, int c) {
            double d = k * (x - x2[c]) - a1 * d1[c] - a2 * d2[c];
            x2[c] = x1[c]; x1[c] = x;
            d2[c] = d1[c]; d1[c] = d;
            return x + d;
        }

        void clear() {
            Arrays.fill(x1, 0); Arrays.fill(x2, 0);
            Arrays.fill(d1, 0); Arrays.fill(d2, 0);
        }
    }

    EqualizerDsp(int rate, int channels) {
        frame = new double[channels];
        rampLength = Math.max(1, rate / 100); // Ten milliseconds for live adjustments.
        release = 1 - Math.exp(-1.0 / (rate * .05));
        for (int i = 0; i < PREAMP; i++) filters[i] = new Band(HZ[i], rate, channels);
    }

    private void update(double[] gains) {
        remaining = target == null ? 1 : rampLength;
        target = gains;
        for (int i = 0; i < PREAMP; i++) filters[i].set(gains[i]);
        targetPreamp = Math.pow(10, gains[PREAMP] / 20);
        bypass = false;
    }

    void process(ByteBuffer in, ByteBuffer out, double[] gains) {
        if (gains != target) update(gains);
        while (in.hasRemaining()) {
            if (remaining > 0) {
                double step = 1.0 / remaining--;
                preamp += (targetPreamp - preamp) * step;
                for (Band filter : filters) filter.step(step);
                if (remaining == 0 && Arrays.equals(target, FLAT)) {
                    bypass = true;
                    limiter = 1;
                    for (Band filter : filters) filter.clear();
                }
            }
            if (bypass) {
                out.put(in);
                return;
            }
            // Preserve headroom until after the full chain. Link limiter gain across channels.
            double peak = 0;
            for (int c = 0; c < frame.length; c++) {
                double sample = in.getShort() * preamp;
                for (Band filter : filters) sample = filter.filter(sample, c);
                frame[c] = sample;
                peak = Math.max(peak, Math.abs(sample));
            }
            limiter += release * (1 - limiter);
            if (peak * limiter > 32767) limiter = 32767 / peak;
            for (double sample : frame) out.putShort((short) Math.round(sample * limiter));
        }
    }

    // Magnitude of the same transfer function, for the live graph.
    static double response(double[] gains, double hz, int rate) {
        double angle = 2 * Math.PI * hz / rate;
        double db = gains[PREAMP];
        for (int i = 0; i < PREAMP; i++) {
            if (gains[i] == 0 || HZ[i] * 2 >= rate) continue;
            double center = 2 * Math.PI * HZ[i] / rate;
            double delta = Math.cos(angle) - Math.cos(center);
            double slope = Math.sin(angle) * Math.sin(center) / (2 * Q);
            double gain = Math.pow(10, gains[i] / 20);
            db += 10 * Math.log10((delta * delta + slope * slope * gain)
                    / (delta * delta + slope * slope / gain));
        }
        return db;
    }
}
