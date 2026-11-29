/**
 * AudioWorkletProcessor implementing a 24 kHz mono PCM16 LE ring buffer with
 * instant (<10 ms) flush on Gemini Live barge-in (`interrupted`) events.
 */
class PcmPlaybackProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.sourceRate = 24000;
    this.step = this.sourceRate / sampleRate;
    // 10 seconds ring buffer at 24 kHz
    this.capacity = 240000;
    this.ring = new Float32Array(this.capacity);
    this.readPos = 0;
    this.writePos = 0;
    this.available = 0;
    this.phase = 0;

    this.port.onmessage = (event) => {
      const data = event.data;
      if (data && typeof data === "object" && data.type === "flush") {
        // Immediate barge-in clear (<10 ms on next 128-frame audio quantum).
        this.readPos = 0;
        this.writePos = 0;
        this.available = 0;
        this.phase = 0;
        return;
      }
      if (data instanceof ArrayBuffer) {
        this._enqueuePcm16(new Int16Array(data));
      } else if (ArrayBuffer.isView(data)) {
        this._enqueuePcm16(
          new Int16Array(data.buffer, data.byteOffset, Math.floor(data.byteLength / 2))
        );
      }
    };
  }

  _enqueuePcm16(int16View) {
    for (let i = 0; i < int16View.length; i++) {
      if (this.available >= this.capacity) {
        // Drop oldest sample if ring buffer overflows.
        this.readPos = (this.readPos + 1) % this.capacity;
        this.available--;
      }
      this.ring[this.writePos] = int16View[i] / 0x8000;
      this.writePos = (this.writePos + 1) % this.capacity;
      this.available++;
    }
  }

  process(_inputs, outputs) {
    const output = outputs[0];
    if (!output || !output[0]) {
      return true;
    }
    const channel = output[0];

    for (let i = 0; i < channel.length; i++) {
      if (this.available <= 0) {
        channel[i] = 0;
        continue;
      }
      const sample = this.ring[this.readPos];
      channel[i] = sample;

      this.phase += this.step;
      const advance = Math.floor(this.phase);
      if (advance > 0) {
        const steps = Math.min(advance, this.available);
        this.readPos = (this.readPos + steps) % this.capacity;
        this.available -= steps;
        this.phase -= advance;
      }
    }
    return true;
  }
}

registerProcessor("pcm-playback-processor", PcmPlaybackProcessor);
