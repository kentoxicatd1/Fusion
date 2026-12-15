package com.kentoxicatd.fusion;

import androidx.media3.common.C;
import androidx.media3.common.audio.AudioProcessor;
import java.nio.*;
import java.util.*;
import org.junit.Test;
import static org.junit.Assert.*;
import static com.kentoxicatd.fusion.EqualizerDsp.*;

public class EqualizerTest {
    static ByteBuffer buffer(int bytes) {
        return ByteBuffer.allocateDirect(bytes).order(ByteOrder.nativeOrder());
    }

    private double measure(int hz, int rate, double[] levels) {
        EqualizerDsp dsp = new EqualizerDsp(rate, 2);
        ByteBuffer input = buffer(4 * rate);
        for (int i = 0; i < rate; i++) {
            input.putShort((short) Math.round(3000 * Math.sin(2 * Math.PI * i * hz / rate)));
            input.putShort((short) 0);
        }
        ByteBuffer output = buffer(input.capacity());
        input.flip();
        dsp.process(input, output, levels);
        assertEquals(output.capacity(), output.position());
        double sum = 0;
        for (int i = rate / 2; i < rate; i++) {
            double sample = output.getShort(i * 4);
            sum += sample * sample;
            assertEquals(0, output.getShort(i * 4 + 2));
        }
        return 10 * Math.log10(4 * sum / rate / (3000 * 3000));
    }

    @Test public void eachBandBoostsAndCutsAtItsCenter() {
        for (int rate : new int[]{44100, 48000}) {
            for (int i = 0; i < HZ.length; i++) {
                double[] levels = FLAT.clone();
                for (double gain : new double[]{-6, 6}) {
                    levels[i] = gain;
                    assertEquals(HZ[i] + " Hz", gain, measure(HZ[i], rate, levels), .02);
                }
            }
        }
    }

    @Test public void rockMatchesDesktopWithPreamp() {
        // fusion.core.equalizer.response_db at each desktop band center, 48 kHz.
        double[] expected = {3.78715,3.2018,.43818,-3.97914,-5.1457,-2.06549,.72182,2.98226,2.92969,2.32693};
        double[] rock = EqualizerSettings.BUILT_INS.get("Rock").clone();
        rock[PREAMP] = -2;
        for (int i = 0; i < HZ.length; i++) {
            assertEquals(expected[i], response(rock, HZ[i], 48000), .00001);
            assertEquals(expected[i], measure(HZ[i], 48000, rock), .02);
        }
    }

    @Test public void limiterPreservesStereoAndPolarity() {
        EqualizerDsp dsp = new EqualizerDsp(48000, 2);
        double[] levels = FLAT.clone();
        levels[PREAMP] = 12;
        ByteBuffer input = buffer(8), output = buffer(8);
        input.putShort((short) 32000).putShort((short) 16000);
        input.putShort((short) -32000).putShort((short) -16000);
        input.flip();
        dsp.process(input, output, levels);
        assertEquals(32767, output.getShort(0));
        assertEquals(16384, output.getShort(2), 1);
        assertEquals(-32767, output.getShort(4));
        assertEquals(-16384, output.getShort(6), 1);
    }

    @Test public void liveChangesAndBitExactBypass() {
        EqualizerDsp dsp = new EqualizerDsp(48000, 1);
        ByteBuffer in = buffer(2048), out = buffer(2048);
        while (in.hasRemaining()) in.putShort((short) 1000);
        in.flip();
        dsp.process(in, out, FLAT);
        in.rewind(); out.flip();
        assertEquals(in, out);
        double[] boost = FLAT.clone();
        boost[PREAMP] = 6;
        out.clear();
        dsp.process(in, out, boost);
        assertEquals(1000, out.getShort(0), 3);
        assertEquals(1995, out.getShort(2046), 1);
        in.rewind(); out.clear();
        dsp.process(in, out, FLAT);
        assertEquals(1000, out.getShort(2046));
    }

    @Test public void highBandsDoNotAliasAtLowSampleRates() {
        double[] gains = FLAT.clone();
        gains[9] = 12;
        assertEquals(0, measure(6050, 22050, gains), .02);
    }

    @Test public void media3DeliversSamplesAndResetsAfterSeek() throws Exception {
        EqualizerProcessor processor = new EqualizerProcessor();
        processor.configure(new AudioProcessor.AudioFormat(48000, 1, C.ENCODING_PCM_16BIT));
        processor.flush(AudioProcessor.StreamMetadata.DEFAULT);
        processor.setLevels(EqualizerSettings.BUILT_INS.get("Bass Boost"));
        ByteBuffer in = buffer(512);
        in.putShort((short) 10000);
        in.rewind();
        processor.queueInput(in);
        ByteBuffer processed = processor.getOutput();
        assertEquals(512, processed.remaining());
        assertNotEquals(0, processed.getShort(2));
        processor.flush(AudioProcessor.StreamMetadata.DEFAULT);
        processor.queueInput(buffer(64));
        assertEquals(buffer(64), processor.getOutput());
        processor.reset();
    }
}
