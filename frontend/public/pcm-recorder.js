// Mic capture: Float32 at the AudioContext rate (16 kHz) -> Int16 PCM chunks of 40 ms.
class PcmRecorder extends AudioWorkletProcessor {
  constructor() {
    super()
    this.buf = new Int16Array(640) // 40 ms at 16 kHz: small chunks keep speech-to-text streaming tight
    this.len = 0
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0]
    if (!ch) return true
    for (let i = 0; i < ch.length; i++) {
      const s = Math.max(-1, Math.min(1, ch[i]))
      this.buf[this.len++] = s < 0 ? s * 0x8000 : s * 0x7fff
      if (this.len === this.buf.length) {
        this.port.postMessage(this.buf.buffer.slice(0))
        this.len = 0
      }
    }
    return true
  }
}
registerProcessor('pcm-recorder', PcmRecorder)
