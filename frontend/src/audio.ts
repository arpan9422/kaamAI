// Mic capture (16 kHz PCM16) and gapless playback of agent speech (24 kHz PCM16).

export class MicStream {
  private ctx?: AudioContext
  private stream?: MediaStream
  private node?: AudioWorkletNode

  async start(onChunk: (pcm: ArrayBuffer) => void): Promise<void> {
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    })
    this.ctx = new AudioContext({ sampleRate: 16000 })
    await this.ctx.audioWorklet.addModule('/pcm-recorder.js')
    const source = this.ctx.createMediaStreamSource(this.stream)
    this.node = new AudioWorkletNode(this.ctx, 'pcm-recorder')
    this.node.port.onmessage = (e) => onChunk(e.data as ArrayBuffer)
    source.connect(this.node)
  }

  stop(): void {
    this.node?.disconnect()
    this.stream?.getTracks().forEach((t) => t.stop())
    void this.ctx?.close()
    this.ctx = this.stream = this.node = undefined
  }
}

export class Speaker {
  private ctx = new AudioContext({ sampleRate: 24000 })
  private nextTime = 0
  private sources = new Set<AudioBufferSourceNode>()
  onActivity?: (speaking: boolean) => void

  async resume(): Promise<void> {
    if (this.ctx.state === 'suspended') await this.ctx.resume()
  }

  play(pcm: ArrayBuffer): void {
    const int16 = new Int16Array(pcm)
    const buffer = this.ctx.createBuffer(1, int16.length, 24000)
    const data = buffer.getChannelData(0)
    for (let i = 0; i < int16.length; i++) data[i] = int16[i] / 0x8000
    const src = this.ctx.createBufferSource()
    src.buffer = buffer
    src.connect(this.ctx.destination)
    const at = Math.max(this.ctx.currentTime + 0.02, this.nextTime)
    src.start(at)
    this.nextTime = at + buffer.duration
    this.sources.add(src)
    this.onActivity?.(true)
    src.onended = () => {
      this.sources.delete(src)
      if (this.sources.size === 0) this.onActivity?.(false)
    }
  }

  /** Barge-in: the employee started talking, drop everything queued. */
  interrupt(): void {
    this.sources.forEach((s) => {
      try {
        s.stop()
      } catch {
        /* already stopped */
      }
    })
    this.sources.clear()
    this.nextTime = 0
    this.onActivity?.(false)
  }
}
