"""HEXED — real-time voice AI that hears, sees and controls your computer.

Built on MARK XXXIX-OR by FatihMakes (CC BY-NC 4.0, non-commercial). See README.
"""
import asyncio
import json
import sys
import threading
import traceback
from pathlib import Path

import numpy as np
import sounddevice as sd
from google import genai
from google.genai import types

from actions import registry
from actions.declarations import TOOL_DECLARATIONS
from memory.memory_manager import (
    load_memory, update_memory, format_memory_for_prompt,
    should_extract_memory, extract_memory,
)
from ui import HexedUI


def get_base_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent


BASE_DIR        = get_base_dir()
API_CONFIG_PATH = BASE_DIR / "config" / "api_keys.json"
PROMPT_PATH     = BASE_DIR / "core" / "prompt.txt"

# Google keeps retiring Live preview models. Tried in order until one connects; override
# with "live_model" (string or list) in config/api_keys.json.
DEFAULT_LIVE_MODELS = [
    "gemini-3.8-live",
    "gemini-3.1-flash-live-preview",
    "gemini-2.5-flash-native-audio-preview-12-2025",
]
DEFAULT_VOICE       = "Charon"
CHANNELS            = 1
SEND_SAMPLE_RATE    = 16000
RECEIVE_SAMPLE_RATE = 24000
CHUNK_SIZE          = 1024


def _resample16k(x: "np.ndarray", src: int) -> "np.ndarray":
    """int16 mono at `src` Hz -> int16 mono at 16 kHz (used when a mic refuses 16 kHz)."""
    if src == SEND_SAMPLE_RATE or len(x) == 0:
        return x
    if src % SEND_SAMPLE_RATE == 0:
        f = src // SEND_SAMPLE_RATE
        n = (len(x) // f) * f
        return x[:n].astype(np.float32).reshape(-1, f).mean(axis=1).astype(np.int16)
    n_out = max(1, int(len(x) * SEND_SAMPLE_RATE / src))
    return np.interp(np.linspace(0, len(x) - 1, n_out), np.arange(len(x)), x).astype(np.int16)


def _config() -> dict:
    try:
        with open(API_CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _get_api_key() -> str:
    return _config()["gemini_api_key"]


def _live_models() -> list:
    cfg = _config().get("live_model")
    if isinstance(cfg, str) and cfg:
        return [cfg]
    if isinstance(cfg, list) and cfg:
        return cfg
    return DEFAULT_LIVE_MODELS


def _load_system_prompt() -> str:
    try:
        return PROMPT_PATH.read_text(encoding="utf-8")
    except Exception:
        return (
            "You are HEXED, the user's personal AI. Be concise and direct, and always use the "
            "provided tools to complete tasks. Never simulate or guess results."
        )


_last_memory_input = ""


def _update_memory_async(user_text: str, hexed_text: str) -> None:
    global _last_memory_input

    user_text  = (user_text or "").strip()
    hexed_text = (hexed_text or "").strip()

    if len(user_text) < 5 or user_text == _last_memory_input:
        return
    _last_memory_input = user_text

    try:
        api_key = _get_api_key()
        if not should_extract_memory(user_text, hexed_text, api_key):
            return
        data = extract_memory(user_text, hexed_text, api_key)
        if data:
            update_memory(data)
            print(f"[Memory] ✅ {list(data.keys())}")
    except Exception as e:
        if "429" not in str(e):
            print(f"[Memory] ⚠️ {e}")


class HexedLive:

    def __init__(self, ui: HexedUI):
        self.ui             = ui
        self.session        = None
        self.audio_in_queue = None
        self.out_queue      = None
        self._loop          = None
        self._model         = None      # model that last connected successfully
        self._is_speaking   = False
        self._speaking_lock = threading.Lock()
        self._mic_device    = _config().get("mic_device")   # None = system default
        self._mic_dirty     = False                         # set when the user picks another mic
        self._mic_stats     = {"peak": 0, "sent": 0}
        self._greeted       = False
        self.ui.on_text_command = self.speak
        self.ui.on_mic_change   = self._on_mic_change
        registry.startup(self.ui, self.speak)

    # ── text → model ─────────────────────────────────────────────────────────
    async def _send_text(self, text: str):
        # 3.x Live models take mid-session text through realtime input; the 2.5 native
        # audio model uses client content.
        if self._model and "3." in self._model:
            await self.session.send_realtime_input(text=text)
        else:
            await self.session.send_client_content(
                turns={"parts": [{"text": text}]}, turn_complete=True
            )

    async def _greet(self):
        await asyncio.sleep(1.5)
        await self._send_text(
            "[SYSTEM EVENT] You have just come online. Greet the user in one short, warm, slightly dry line "
            "that suits the time of day. Do not mention this message."
        )

    def speak(self, text: str):
        """Inject text as if the user (or the system) just said it. Thread-safe."""
        if not self._loop or not self.session:
            return
        asyncio.run_coroutine_threadsafe(self._send_text(text), self._loop)

    def set_speaking(self, value: bool):
        with self._speaking_lock:
            self._is_speaking = value
        if value:
            self.ui.set_state("SPEAKING")
        elif not self.ui.muted:
            self.ui.set_state("LISTENING")

    def speak_error(self, tool_name: str, error: str):
        short = str(error)[:120]
        self.ui.write_log(f"ERR: {tool_name} — {short}")
        self.speak(f"[SYSTEM] The {tool_name} tool hit an error: {short}. Tell the user briefly what failed.")

    # ── session config ───────────────────────────────────────────────────────
    def _build_config(self) -> types.LiveConnectConfig:
        from datetime import datetime
        import platform

        memory     = load_memory()
        mem_str    = format_memory_for_prompt(memory)
        sys_prompt = _load_system_prompt()

        now      = datetime.now()
        time_str = now.strftime("%A, %B %d, %Y — %I:%M %p")
        time_ctx = (
            f"[CURRENT DATE & TIME]\n"
            f"Right now it is: {time_str}\n"
            f"Use this to calculate exact times for reminders.\n"
            f"The user's computer runs {platform.system()}.\n\n"
        )

        addr = str(_config().get("call_me", "sir")).strip()
        parts = [time_ctx]
        if addr:
            parts.append(f'[ADDRESS]\nAddress the user as "{addr}" unless memory gives a name they prefer.\n')
        if mem_str:
            parts.append(mem_str)
        parts.append(sys_prompt)

        voice = _config().get("voice") or DEFAULT_VOICE
        return types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            output_audio_transcription={},
            input_audio_transcription={},
            system_instruction="\n".join(parts),
            tools=[{"function_declarations": TOOL_DECLARATIONS}],
            session_resumption=types.SessionResumptionConfig(),
            context_window_compression=types.ContextWindowCompressionConfig(
                sliding_window=types.SlidingWindow()
            ),
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
                )
            ),
        )

    # ── tools ────────────────────────────────────────────────────────────────
    async def _execute_tool(self, fc) -> types.FunctionResponse:
        name = fc.name
        args = dict(fc.args or {})

        print(f"[HEXED] 🔧 {name}  {args}")
        self.ui.set_state("THINKING")

        if name == "save_memory":
            category = args.get("category", "notes")
            key      = args.get("key", "")
            value    = args.get("value", "")
            if key and value:
                update_memory({category: {key: {"value": value}}})
                print(f"[Memory] 💾 save_memory: {category}/{key} = {value}")
            if not self.ui.muted:
                self.ui.set_state("LISTENING")
            return types.FunctionResponse(
                id=fc.id, name=name, response={"result": "ok", "silent": True}
            )

        loop   = asyncio.get_event_loop()
        result = "Done."

        try:
            if name == "shutdown_hexed":
                self.ui.write_log("SYS: Shutdown requested.")
                self.speak("Say a very brief goodbye.")

                def _shutdown():
                    import time, os
                    time.sleep(3)
                    os._exit(0)

                threading.Thread(target=_shutdown, daemon=True).start()
                result = "Shutting down."

            elif name == "agent_task":
                from agent.task_queue import get_queue, TaskPriority
                priority_map = {"low": TaskPriority.LOW, "normal": TaskPriority.NORMAL, "high": TaskPriority.HIGH}
                priority = priority_map.get(str(args.get("priority", "normal")).lower(), TaskPriority.NORMAL)
                task_id  = get_queue().submit(goal=args.get("goal", ""), priority=priority,
                                              speak=self.speak, player=self.ui)
                result   = f"Task started (ID: {task_id}). The result will arrive when it finishes."

            else:
                result = await loop.run_in_executor(
                    None, lambda: registry.run_tool(name, args, self.ui, self.speak)
                )

        except Exception as e:
            result = f"Tool '{name}' failed: {e}"
            traceback.print_exc()
            self.speak_error(name, e)

        if not self.ui.muted:
            self.ui.set_state("LISTENING")

        print(f"[HEXED] 📤 {name} → {str(result)[:80]}")
        return types.FunctionResponse(id=fc.id, name=name, response={"result": result})

    # ── audio plumbing ───────────────────────────────────────────────────────
    async def _send_realtime(self):
        while True:
            msg = await self.out_queue.get()
            await self.session.send_realtime_input(
                audio=types.Blob(data=msg["data"], mime_type=msg["mime_type"])
            )

    def _on_mic_change(self, device):
        """Called from the UI thread when the user picks another input device."""
        self._mic_device = device
        self._mic_dirty  = True

    def _make_mic_callback(self, loop, src_rate: int, gain: float):
        stats = self._mic_stats
        mime  = f"audio/pcm;rate={SEND_SAMPLE_RATE}"

        def _put(item):
            try:
                self.out_queue.put_nowait(item)
            except (asyncio.QueueFull, AttributeError):
                pass  # drop a chunk rather than lag behind real time

        def callback(indata, frames, time_info, status):
            x = indata[:, 0]
            if gain != 1.0:
                x = np.clip(x.astype(np.float32) * gain, -32768, 32767).astype(np.int16)
            pk = int(np.abs(x.astype(np.int32)).max()) if len(x) else 0
            stats["peak"] = max(stats["peak"], pk)
            with self._speaking_lock:
                gated = self._is_speaking
            self.ui.push_mic(pk / 32768.0, gated)          # drives the UI mic meter
            if not gated and not self.ui.muted:
                chunk = _resample16k(x, src_rate) if src_rate != SEND_SAMPLE_RATE else x
                stats["sent"] += 1
                loop.call_soon_threadsafe(_put, {"data": chunk.tobytes(), "mime_type": mime})

        return callback

    def _open_mic(self, device, loop):
        """Open the mic, falling back: chosen device -> system default, 16 kHz -> device's own rate."""
        try:
            gain = float(_config().get("mic_gain", 1.0))
        except Exception:
            gain = 1.0
        errors = []
        for dev in ([device, None] if device is not None else [None]):
            for native in (False, True):
                try:
                    info = sd.query_devices(dev, "input") if dev is not None else sd.query_devices(kind="input")
                    rate = int(info["default_samplerate"]) if native else SEND_SAMPLE_RATE
                    block = int(CHUNK_SIZE * rate / SEND_SAMPLE_RATE)
                    st = sd.InputStream(
                        samplerate=rate, channels=1, dtype="int16", blocksize=block, device=dev,
                        callback=self._make_mic_callback(loop, rate, gain),
                    )
                    st.start()
                    return st, rate, info["name"]
                except Exception as e:
                    errors.append(f"device={dev} rate={'native' if native else SEND_SAMPLE_RATE}: {e}")
        for line in errors:
            print(f"[HEXED] ❌ Mic open failed -> {line}")
        self.ui.write_log("ERR: cannot open a microphone: " + (errors[-1] if errors else "no input device"))
        return None, 0, ""

    async def _listen_audio(self):
        print("[HEXED] 🎤 Mic task started")
        loop = asyncio.get_event_loop()
        stats = self._mic_stats

        while True:
            self._mic_dirty = False
            stream, rate, name = self._open_mic(self._mic_device, loop)
            if stream is None:
                await asyncio.sleep(3)      # retry; the user can also pick a device in the UI
                continue
            note = "" if rate == SEND_SAMPLE_RATE else f" (resampled from {rate} Hz)"
            print(f"[HEXED] 🎤 Mic stream open: {name}{note}")
            self.ui.write_log(f"SYS: mic = {name}{note}")
            ticks = silent = 0
            try:
                while not self._mic_dirty and stream.active:
                    await asyncio.sleep(0.1)
                    ticks += 1
                    if ticks % 100:
                        continue
                    with self._speaking_lock:
                        gated = self._is_speaking
                    print(f"[HEXED] 🎤 peak={stats['peak']}/32767 sent_chunks={stats['sent']} "
                          f"gated_by_speaking={gated} muted={self.ui.muted}")
                    if stats["peak"] == 0 and not gated and not self.ui.muted:
                        silent += 1
                        if silent == 2:
                            self.ui.write_log("ERR: the mic is delivering pure silence — pick another "
                                              "input in MIC INPUT, or check Windows Settings > Privacy > Microphone")
                    else:
                        silent = 0
                    stats["peak"] = 0
            finally:
                try:
                    stream.stop(); stream.close()
                except Exception:
                    pass
            if not self._mic_dirty:
                print("[HEXED] ⚠️ Mic stream stopped, reopening…")
                await asyncio.sleep(1)

    async def _receive_audio(self):
        print("[HEXED] 👂 Recv started")
        out_buf, in_buf = [], []

        try:
            while True:
                async for response in self.session.receive():

                    if response.data:
                        self.audio_in_queue.put_nowait(response.data)

                    if response.server_content:
                        sc = response.server_content

                        if getattr(sc, "interrupted", False):
                            while not self.audio_in_queue.empty():
                                self.audio_in_queue.get_nowait()

                        if sc.output_transcription and sc.output_transcription.text:
                            self.set_speaking(True)
                            txt = sc.output_transcription.text.strip()
                            if txt:
                                out_buf.append(txt)

                        if sc.input_transcription and sc.input_transcription.text:
                            txt = sc.input_transcription.text.strip()
                            if txt:
                                in_buf.append(txt)

                        if sc.turn_complete:
                            self.set_speaking(False)

                            full_in = " ".join(in_buf).strip()
                            if full_in:
                                self.ui.write_log(f"You: {full_in}")
                            in_buf = []

                            full_out = " ".join(out_buf).strip()
                            if full_out:
                                self.ui.write_log(f"Hexed: {full_out}")
                            out_buf = []

                            if full_in and len(full_in) > 5:
                                threading.Thread(
                                    target=_update_memory_async,
                                    args=(full_in, full_out),
                                    daemon=True
                                ).start()

                    if response.tool_call:
                        fn_responses = []
                        for fc in response.tool_call.function_calls:
                            print(f"[HEXED] 📞 {fc.name}")
                            fr = await self._execute_tool(fc)
                            fn_responses.append(fr)
                        await self.session.send_tool_response(function_responses=fn_responses)

        except Exception as e:
            print(f"[HEXED] ❌ Recv: {e}")
            traceback.print_exc()
            raise

    async def _play_audio(self):
        print("[HEXED] 🔊 Play started")

        stream = sd.RawOutputStream(
            samplerate=RECEIVE_SAMPLE_RATE,
            channels=CHANNELS,
            dtype="int16",
            blocksize=CHUNK_SIZE,
        )
        stream.start()
        try:
            while True:
                try:
                    chunk = await asyncio.wait_for(self.audio_in_queue.get(), timeout=0.6)
                except asyncio.TimeoutError:
                    # Nothing left to play: release the mic. (Without this the mic stayed
                    # gated forever whenever audio arrived after turn_complete.)
                    with self._speaking_lock:
                        was = self._is_speaking
                    if was:
                        self.set_speaking(False)
                    continue
                self.set_speaking(True)
                await asyncio.to_thread(stream.write, chunk)
        except Exception as e:
            print(f"[HEXED] ❌ Play: {e}")
            raise
        finally:
            self.set_speaking(False)
            stream.stop()
            stream.close()

    # ── main loop ────────────────────────────────────────────────────────────
    async def run(self):
        client = genai.Client(
            api_key=_get_api_key(),
            http_options={"api_version": "v1beta"}
        )
        models = _live_models()
        idx = 0

        while True:
            model = self._model or models[idx % len(models)]
            connected = False
            try:
                print(f"[HEXED] 🔌 Connecting ({model})...")
                self.ui.set_state("THINKING")
                self.ui.set_subsystem("LINK", "processing", f"Connecting ({model})")
                config = self._build_config()

                async with (
                    client.aio.live.connect(model=model, config=config) as session,
                    asyncio.TaskGroup() as tg,
                ):
                    self.session        = session
                    self._loop          = asyncio.get_event_loop()
                    self._model         = model
                    self.audio_in_queue = asyncio.Queue()
                    self.out_queue      = asyncio.Queue(maxsize=10)
                    connected           = True

                    print("[HEXED] ✅ Connected.")
                    self.ui.set_subsystem("LINK", "active", f"Gemini Live: {model}")
                    self.ui.set_state("LISTENING")
                    self.ui.write_log(f"SYS: HEXED online. ({model})")

                    tg.create_task(self._send_realtime())
                    tg.create_task(self._listen_audio())
                    tg.create_task(self._receive_audio())
                    tg.create_task(self._play_audio())
                    if not self._greeted:
                        self._greeted = True
                        tg.create_task(self._greet())

            except Exception as e:
                print(f"[HEXED] ⚠️ {e}")
                traceback.print_exc()
                self.ui.set_subsystem("LINK", "critical" if not connected else "warning", str(e)[:120])
                if not connected:
                    # this model refused us (retired / not enabled): try the next one
                    self._model = None
                    idx += 1
                    self.ui.write_log(f"ERR: could not connect with {model}")

            self.session = None
            self.set_speaking(False)
            self.ui.set_state("THINKING")
            print("[HEXED] 🔄 Reconnecting in 3s...")
            await asyncio.sleep(3)


def mic_test():
    """python main.py --mic-test [device_index]  — checks the mic without Gemini or the UI."""
    import time
    devs = sd.query_devices()
    din = sd.default.device[0]
    print("\nInput devices (default marked *):")
    for i, d in enumerate(devs):
        if d["max_input_channels"] > 0:
            print(f"  {'*' if i == din else ' '} [{i}] {d['name']}  ({int(d['default_samplerate'])} Hz, "
                  f"{sd.query_hostapis(d['hostapi'])['name']})")
    arg = next((a for a in sys.argv[sys.argv.index("--mic-test") + 1:] if a.isdigit()), None)
    dev = int(arg) if arg is not None else None
    print(f"\nRecording 6 s from {'device ' + arg if arg else 'the default input'} — speak now!\n")
    peak = {"v": 0}

    def cb(indata, frames, t, status):
        peak["v"] = max(peak["v"], int(np.abs(indata.astype(np.int32)).max()))

    try:
        with sd.InputStream(samplerate=SEND_SAMPLE_RATE, channels=1, dtype="int16", device=dev, callback=cb):
            top = 0
            for _ in range(24):
                time.sleep(0.25)
                top = max(top, peak["v"])
                bar = "█" * int(peak["v"] / 32768 * 60)
                print(f"\r  {peak['v']:>6}/32767 |{bar:<60}|", end="", flush=True)
                peak["v"] = 0
    except Exception as e:
        print(f"\n\n❌ Could not open the mic: {e}\n   Try another device index:  python main.py --mic-test <index>")
        return
    print("\n")
    if top == 0:
        print("❌ Pure silence: this device delivers nothing. Pick a different index, and check "
              "Windows Settings > Privacy & security > Microphone (allow desktop apps).")
    elif top < 1500:
        print("⚠️ Very quiet. Raise the input volume in Windows sound settings, or set "
              '"mic_gain": 3 in config/api_keys.json.')
    else:
        print("✅ Mic works. If Hexed still doesn't answer, run `python main.py` and send me the "
              "[HEXED] lines from the terminal.")


def main():
    if "--mic-test" in sys.argv:
        return mic_test()
    face = BASE_DIR / "face.png"
    ui = HexedUI(str(face))

    def runner():
        ui.wait_for_api_key()
        hexed = HexedLive(ui)
        try:
            asyncio.run(hexed.run())
        except KeyboardInterrupt:
            print("\n🔴 Shutting down...")

    threading.Thread(target=runner, daemon=True).start()
    ui.root.mainloop()


if __name__ == "__main__":
    main()
