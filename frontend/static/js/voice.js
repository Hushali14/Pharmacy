export class Voice {
  constructor() {
    this.rec = null; this.listening = false;
    this.lmap = { en:"en-IN", hi:"hi-IN", hinglish:"hi-IN" };
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SR) { this.rec = new SR(); }
    this._queue = [];
    this._speaking = false;
    // Chrome bug workaround: speechSynthesis silently auto-pauses after ~15s
    // and never resumes on its own. A periodic resume() keeps long replies alive.
    if (window.speechSynthesis) {
      setInterval(() => {
        if (window.speechSynthesis.speaking) window.speechSynthesis.resume();
      }, 5000);
    }

    // Server-side STT (Groq Whisper via /api/voice/transcribe) — more
    // accurate on Hindi/Hinglish and works in any browser that can record
    // audio, not just Chrome/Edge. Falls back to the browser's Web Speech
    // API permanently for the rest of the session if a server attempt
    // fails once (no GROQ key configured, network issue, mic permission
    // denied, etc.) so the user isn't stuck retrying a broken path.
    this._sttMode = (navigator.mediaDevices?.getUserMedia && window.MediaRecorder) ? "server" : "browser";
    this._mediaRecorder = null;
    this._audioChunks = [];
    this._mediaStream = null;
  }

  listen(lang="en") {
    return new Promise(res => {
      if (!this.rec) return res(null);
      this.rec.lang = this.lmap[lang]||"en-IN";
      this.rec.continuous = true;       // keep listening across natural pauses in speech
      this.rec.interimResults = true;   // stream partial results so we can accumulate them
      this.listening = true;
      let transcript = "";
      this.rec.onresult = e => {
        transcript = "";
        for (let i = 0; i < e.results.length; i++) transcript += e.results[i][0].transcript;
      };
      this.rec.onerror = () => { this.listening=false; res(transcript || null); };
      this.rec.onend    = () => { this.listening=false; res(transcript || null); };
      try { this.rec.start(); } catch { res(null); }
    });
  }

  stop() { if (this.rec && this.listening) { this.rec.stop(); this.listening=false; } }

  // ── Preferred entry point: tap-to-start / tap-to-stop recording,
  // transcribed server-side via Groq Whisper (see /api/voice/transcribe).
  // Falls back to the browser's Web Speech API (this.listen()) if
  // MediaRecorder/getUserMedia isn't available, or permanently for the
  // rest of the session after one server-side failure.
  //
  // Usage mirrors listen(): first call starts recording and returns a
  // promise; call stopSmart() to end it, which resolves that promise
  // with the transcript (or null).
  async startSmart(lang = "en") {
    if (this._sttMode === "browser") return this.listen(lang);

    try {
      this._mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      this._sttMode = "browser";
      return this.listen(lang);
    }

    this._audioChunks = [];
    this._mediaRecorder = new MediaRecorder(this._mediaStream, { mimeType: this._pickMimeType() });
    this._mediaRecorder.ondataavailable = e => { if (e.data.size > 0) this._audioChunks.push(e.data); };
    this.listening = true;

    return new Promise(resolve => {
      this._resolveSmart = resolve;
      this._mediaRecorder.onstop = async () => {
        this.listening = false;
        this._mediaStream?.getTracks().forEach(t => t.stop());
        const blob = new Blob(this._audioChunks, { type: this._mediaRecorder.mimeType });
        if (blob.size < 1000) { resolve(null); return; }  // essentially silent — nothing to send

        try {
          const fd = new FormData();
          fd.append("file", blob, "speech.webm");
          fd.append("lang", lang);
          const base = (window.API_BASE) || (["localhost","127.0.0.1"].includes(location.hostname)
            ? "http://localhost:8000/api" : `${location.origin}/api`);
          const res = await fetch(`${base}/voice/transcribe`, { method: "POST", body: fd });
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          const { transcript } = await res.json();
          resolve(transcript || null);
        } catch (e) {
          console.warn("Server-side transcription failed, switching to browser speech recognition:", e);
          this._sttMode = "browser";  // don't keep trying a broken server path this session
          resolve(null);
        }
      };
      // Safety cap — never record forever if the user forgets to tap stop.
      this._autoStopTimer = setTimeout(() => this.stopSmart(), 60_000);
      this._mediaRecorder.start();
    });
  }

  stopSmart() {
    clearTimeout(this._autoStopTimer);
    if (this._sttMode === "browser") { this.stop(); return; }
    if (this._mediaRecorder && this.listening) this._mediaRecorder.stop();
  }

  _pickMimeType() {
    const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];
    return candidates.find(t => window.MediaRecorder?.isTypeSupported?.(t)) || "";
  }

  // Queued instead of cancel+speak: calling speechSynthesis.cancel() immediately
  // followed by speak() repeatedly (which happens whenever multiple assistant
  // messages fire in quick succession, e.g. right after registration) is a
  // well-known Chrome bug that permanently breaks all future speech in the tab.
  // Queuing and only starting the next utterance once the previous one has
  // genuinely finished avoids triggering that bug entirely.
  speak(text, lang="en") {
    return new Promise(res => {
      if (!window.speechSynthesis) return res();
      this._queue.push({ text, lang, res });
      this._drain();
    });
  }

  _drain() {
    if (this._speaking || this._queue.length === 0) return;
    const { text, lang, res } = this._queue.shift();
    this._speaking = true;
    const u = new SpeechSynthesisUtterance(text);
    u.lang = this.lmap[lang]||"en-IN";
    u.rate = 0.88; u.pitch = 1; u.volume = 1;
    const vs = window.speechSynthesis.getVoices();
    const v = vs.find(v => v.lang.startsWith(u.lang.split("-")[0]));
    if (v) u.voice = v;
    const done = () => { this._speaking = false; res(); this._drain(); };
    u.onend = done; u.onerror = done;
    window.speechSynthesis.speak(u);
  }

  // Speak using free Microsoft Edge neural TTS via our backend proxy (/api/tts).
  // No API key or account needed on the backend side, so the app keeps
  // working either way.
  async speakCloud(text, lang = "en") {
    try {
      const res = await fetch("/api/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, lang }),
      });
      if (!res.ok) throw new Error(`TTS request failed: ${res.status}`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      await new Promise((resolve) => {
        audio.onended = resolve;
        audio.onerror = resolve;
        audio.play().catch(resolve);
      });
      URL.revokeObjectURL(url);
    } catch (e) {
      console.warn("Google TTS unavailable, falling back to browser voice:", e);
      return this.speak(text, lang);
    }
  }

  // Clears anything queued/speaking — use this instead of calling
  // speechSynthesis.cancel() directly (e.g. when the user picks a language
  // on the welcome screen), so our internal queue state stays consistent.
  stopSpeaking() {
    this._queue = [];
    this._speaking = false;
    window.speechSynthesis?.cancel();
  }

  get ok() { return !!this.rec || this._sttMode === "server"; }
}
