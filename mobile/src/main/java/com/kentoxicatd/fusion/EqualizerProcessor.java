package com.kentoxicatd.fusion;

import androidx.media3.common.C;
import androidx.media3.common.audio.BaseAudioProcessor;
import java.nio.ByteBuffer;

@androidx.annotation.OptIn(markerClass = androidx.media3.common.util.UnstableApi.class)
final class EqualizerProcessor extends BaseAudioProcessor {
    // Each edit publishes a new immutable snapshot. No locks or allocations in queueInput.
    private volatile double[] levels = EqualizerDsp.FLAT;
    private EqualizerDsp engine;
    volatile int rate = 48000;

    void setLevels(double[] values) {
        levels = values.clone();
    }

    @Override protected AudioFormat onConfigure(AudioFormat input) throws UnhandledAudioFormatException {
        if (input.encoding != C.ENCODING_PCM_16BIT) throw new UnhandledAudioFormatException(input);
        // Stay in the chain at flat settings so edits can take effect without a player restart.
        return input;
    }

    @Override protected void onFlush(StreamMetadata metadata) {
        if (inputAudioFormat == AudioFormat.NOT_SET) return;
        rate = inputAudioFormat.sampleRate;
        engine = new EqualizerDsp(rate, inputAudioFormat.channelCount);
    }

    @Override protected void onReset() { engine = null; }

    @Override public void queueInput(ByteBuffer input) {
        ByteBuffer output = replaceOutputBuffer(input.remaining());
        engine.process(input, output, levels);
        output.flip();
    }
}
