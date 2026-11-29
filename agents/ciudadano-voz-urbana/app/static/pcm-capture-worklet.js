/**
 * AudioWorkletProcessor capturing microphone Float32 audio, downsampling to
 * 16 kHz mono signed 16-bit little-endian PCM, and posting ~80 ms chunks.
 */
class PcmCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.targetSampleRate = 16000;
    this.chunkSamples = 1280; // 80 ms at 16 kHz (2560 bytes PCM16 LE)
    this.ratio = sampleRate / this.targetSampleRate;
    this.buffer = new Int16Array(this.chunkSamples);
    this.offset = 0;
    this.fractionalIndex = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0] || input[0].length === 0) {
      return true;
    }

    const channel = input[0];
    let pos = this.fractionalIndex;
    while (pos < channel.length) {
      const idx = Math.floor(pos);
      const sample = Math.max(-1, Math.min(1, channel[idx]));
      this.buffer[this.offset++] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;

      if (this.offset >= this.chunkSamples) {
        const out = this.buffer.slice(0);
        this.port.postMessage(out.buffer, [out.buffer]);
        this.offset = 0;
      }
      pos += this.ratio;
    }
    this.fractionalIndex = pos - channel.length;
    return true;
  }
}

registerProcessor("pcm-capture-processor", PcmCaptureProcessor);
