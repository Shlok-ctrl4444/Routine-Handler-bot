const RATE = 16000;

/** Records until `stop` is called, which returns 16-bit mono sound at 16 kHz. */
export async function record() {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const release = () => stream.getTracks().forEach((track) => track.stop());
  const recorder = new MediaRecorder(stream);
  const parts: Blob[] = [];
  recorder.ondataavailable = (event) => parts.push(event.data);
  const stopped = new Promise<void>((resolve) => (recorder.onstop = () => resolve()));
  recorder.start();

  return {
    cancel: release,
    async stop(): Promise<ArrayBuffer> {
      if (recorder.state !== 'inactive') recorder.stop();
      await stopped;
      release();
      const sound = await new Blob(parts).arrayBuffer();
      const audio = await new OfflineAudioContext(1, 1, RATE).decodeAudioData(sound);
      return Int16Array.from(audio.getChannelData(0), (v) => Math.max(-1, Math.min(1, v)) * 32767).buffer;
    },
  };
}
