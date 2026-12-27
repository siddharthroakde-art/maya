"""The voice session: Gemini Live, microphone, speaker, keyboard and reminders.

Survives the server's ~10 minute connection limit by resuming the same session.
"""
from __future__ import annotations

import asyncio
import array
import math
import sys
import threading
import time

IN_RATE, OUT_RATE, CHUNK = 16000, 24000, 1024
ECHO_TAIL = 0.35


def rms(pcm: bytes) -> float:
    samples = array.array("h", pcm[: len(pcm) // 2 * 2])
    return math.sqrt(sum(s * s for s in samples) / len(samples)) if samples else 0.0


def declarations(registry, types, model: str) -> list:
    """Turn registry tools into SDK objects."""
    def schema(spec):
        kw = {"type": getattr(types.Type, spec["type"].upper())}
        if spec.get("description"):
            kw["description"] = spec["description"]
        if "items" in spec:
            kw["items"] = schema(spec["items"])
        return types.Schema(**kw)

    out = []
    for t in registry.tools.values():
        kw = {"name": t.name, "description": t.description}
        if t.params:
            kw["parameters"] = types.Schema(type=types.Type.OBJECT, required=list(t.required),
                                            properties={k: schema(v) for k, v in t.params.items()})
        if supports_async(model):  # 3.1 has no async tools; newer models default to async
            kw["behavior"] = types.Behavior.NON_BLOCKING if t.background else types.Behavior.BLOCKING
        out.append(types.FunctionDeclaration(**kw))
    return [types.Tool(function_declarations=out)]


def supports_async(model: str) -> bool:
    return "3.1" not in model


class LiveSession:
    def __init__(self, maya, client, types, mic=None, speaker=None, headphones=False, say=print) -> None:
        self.maya, self.client, self.types = maya, client, types
        self.mic, self.speaker, self.headphones, self.say = mic, speaker, headphones, say
        self.handle: str | None = None
        self.stop = asyncio.Event()
        self.reconnect = asyncio.Event()
        self.audio: asyncio.Queue = asyncio.Queue()
        self.outbox: asyncio.Queue = asyncio.Queue()  # typed lines and reminders
        self.speaking = False
        self.spoke_at = 0.0
        self.mic_on = mic is not None
        self.model = maya.cfg.live_models[0]
        self.session = None
        self.tasks: dict[str, asyncio.Task] = {}
        self.transcript: list[str] = []
        self._user_line = ""

    # ---- connection ------------------------------------------------------
    def config(self):
        t = self.types
        return t.LiveConnectConfig(
            response_modalities=["AUDIO"],
            system_instruction=self.maya.system_instruction(),
            tools=declarations(self.maya.registry, t, self.model),
            speech_config=t.SpeechConfig(voice_config=t.VoiceConfig(
                prebuilt_voice_config=t.PrebuiltVoiceConfig(voice_name=self.maya.cfg.voice))),
            input_audio_transcription=t.AudioTranscriptionConfig(),
            output_audio_transcription=t.AudioTranscriptionConfig(),
            session_resumption=t.SessionResumptionConfig(handle=self.handle),
            context_window_compression=t.ContextWindowCompressionConfig(sliding_window=t.SlidingWindow()),
        )

    async def run(self) -> None:
        models = list(self.maya.cfg.live_models)
        helpers = [asyncio.create_task(c) for c in
                   (self.mic_loop(), self.playback_loop(), self.reminder_loop(), self.outbox_loop())]
        failures, greeted, index = 0, False, 0
        try:
            while not self.stop.is_set():
                self.model = models[index % len(models)]
                connected_at = None
                try:
                    async with self.client.aio.live.connect(model=self.model, config=self.config()) as session:
                        connected_at = time.monotonic()
                        self.session = session
                        self.reconnect.clear()
                        self.say(f"[Maya connected: {self.model}]")
                        if not greeted:
                            greeted = True
                            await session.send_realtime_input(text="Hi Maya, ek chhota sa energetic hello bolo.")
                        await self._serve(session)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self.say(f"\n[Connection problem] {exc}")
                    if connected_at is None:
                        if self.handle:
                            self.handle = None   # stale resume handle
                        else:
                            index += 1           # try the next model
                finally:
                    self.session = None
                    self._cancel_tools()
                if self.stop.is_set():
                    break
                healthy = connected_at is not None and time.monotonic() - connected_at > 30
                failures = 0 if healthy or self.reconnect.is_set() else failures + 1
                if failures >= 2 and self.handle:
                    self.handle = None
                if failures >= 6:
                    self.say("Giving up. Check your internet and GEMINI_API_KEY, then run: python main.py --doctor")
                    break
                await asyncio.sleep(min(2 ** failures, 20) if failures else 0.2)
        finally:
            self.stop.set()
            for task in helpers:
                task.cancel()
            await asyncio.gather(*helpers, return_exceptions=True)

    async def _serve(self, session) -> None:
        receiver = asyncio.create_task(self.receive_loop(session))
        waiters = [asyncio.create_task(self.stop.wait()), asyncio.create_task(self.reconnect.wait())]
        try:
            done, _ = await asyncio.wait([receiver, *waiters], return_when=asyncio.FIRST_COMPLETED)
            if receiver in done:
                receiver.result()
        finally:
            for task in (receiver, *waiters):
                task.cancel()
            await asyncio.gather(receiver, *waiters, return_exceptions=True)

    # ---- receiving -------------------------------------------------------
    async def receive_loop(self, session) -> None:
        go_away = False
        while True:
            got = False
            async for msg in session.receive():  # ends after each turn
                got = True
                update = getattr(msg, "session_resumption_update", None)
                if update and update.resumable and update.new_handle:
                    self.handle = update.new_handle
                if getattr(msg, "go_away", None):
                    go_away = True
                if getattr(msg, "tool_call", None):
                    for fc in msg.tool_call.function_calls:
                        task = asyncio.create_task(self.run_tool(session, fc))
                        self.tasks[fc.id] = task
                        task.add_done_callback(lambda _, i=fc.id: self.tasks.pop(i, None))
                cancel = getattr(msg, "tool_call_cancellation", None)
                if cancel:
                    for call_id in cancel.ids or []:
                        if call_id in self.tasks:
                            self.tasks[call_id].cancel()
                if msg.server_content:
                    self.on_content(msg.server_content)
                if go_away and not self.tasks and (not msg.server_content or msg.server_content.turn_complete):
                    break
            if go_away and not self.tasks:
                self.reconnect.set()
                return
            if not got:
                raise ConnectionError("The server closed the connection.")

    def on_content(self, content) -> None:
        if getattr(content, "interrupted", False):
            self.flush_audio()
        heard = content.input_transcription
        if heard and heard.text:
            self.maya.gate.hear(heard.text)
            self._user_line += heard.text
        said = content.output_transcription
        if said and said.text:
            self.maya.gate.maya_spoke()
            self._end_user_line()
            self.say(said.text, end="", flush=True)
            self._record(said.text)
        turn = content.model_turn
        for part in (turn.parts if turn and turn.parts else []):
            data = getattr(part, "inline_data", None)
            if data and data.data:
                self.audio.put_nowait(data.data)
        if content.turn_complete:
            self._end_user_line()
            self.maya.gate.end_utterance()
            self.say("")

    def _end_user_line(self) -> None:
        if self._user_line.strip():
            self.say(f"\nYou: {self._user_line.strip()}\nMaya: ", end="")
            self._record(f"\nUser: {self._user_line.strip()}\nMaya: ")
        self._user_line = ""

    def _record(self, text: str) -> None:
        if not self.maya.memory.private:  # private talk never reaches the exit summary
            self.transcript.append(text)

    async def run_tool(self, session, fc) -> None:
        args = dict(fc.args or {})
        self.say(f"\n[Tool] {fc.name}")
        result = await self.maya.registry.execute(fc.name, args)
        response = {"result": result}
        tool = self.maya.registry.tools.get(fc.name)
        if tool and tool.background and supports_async(self.model):
            response["scheduling"] = "WHEN_IDLE"
        try:
            await session.send_tool_response(function_responses=[
                self.types.FunctionResponse(id=fc.id, name=fc.name, response=response)])
        except Exception as exc:
            self.say(f"\n[Could not send result of {fc.name}] {exc}")

    def _cancel_tools(self) -> None:
        for task in list(self.tasks.values()):
            task.cancel()

    # ---- audio -----------------------------------------------------------
    def flush_audio(self) -> None:
        while not self.audio.empty():
            self.audio.get_nowait()

    def mic_open(self) -> bool:
        if not self.mic_on:
            return False
        return self.headphones or (not self.speaking and self.audio.empty()
                                   and time.monotonic() - self.spoke_at >= ECHO_TAIL)

    async def mic_loop(self) -> None:
        if not self.mic:
            return
        streaming = False
        while not self.stop.is_set():
            read = asyncio.ensure_future(asyncio.to_thread(self.mic.read, CHUNK, exception_on_overflow=False))
            try:
                pcm = await asyncio.shield(read)
            except asyncio.CancelledError:
                await asyncio.wait([read])  # never close a stream while a thread is reading it
                raise
            except Exception as exc:
                self.say(f"\n[Mic error] {exc}")
                await asyncio.sleep(1)
                continue
            session = self.session
            if not session:
                continue
            try:
                if self.mic_open():
                    await session.send_realtime_input(
                        audio=self.types.Blob(data=pcm, mime_type=f"audio/pcm;rate={IN_RATE}"))
                    streaming = True
                elif streaming:
                    streaming = False
                    await session.send_realtime_input(audio_stream_end=True)
            except Exception:
                await asyncio.sleep(0.2)  # reconnecting

    async def playback_loop(self) -> None:
        while True:
            chunk = await self.audio.get()
            if not self.speaker:
                continue
            self.speaking = True
            try:
                for i in range(0, len(chunk), 4800):  # 0.1 s pieces, so interrupting is quick
                    write = asyncio.ensure_future(asyncio.to_thread(self.speaker.write, chunk[i:i + 4800]))
                    try:
                        await asyncio.shield(write)
                    except asyncio.CancelledError:
                        await asyncio.wait([write])
                        raise
            except Exception as exc:
                self.say(f"\n[Speaker error] {exc}")
            finally:
                self.spoke_at = time.monotonic()
                self.speaking = False

    # ---- typed input and reminders --------------------------------------
    def command(self, line: str) -> None:
        line = line.strip()
        if not line:
            return
        low = line.lower()
        gate = self.maya.gate
        if low in ("/quit", "/exit"):
            self.stop.set()
        elif low.split()[0] in ("/yes", "/no"):
            word, p = low.split()[0], gate.pending
            if not p:
                self.say("Nothing is waiting for confirmation.")
            elif word == "/yes" and low.split()[1:] != [p.code]:
                self.say(f"To approve, type: /yes {p.code}")
            else:
                gate.decide(word == "/yes")
                self.outbox.put_nowait(f"[Console] User typed {word[1:]}. Call confirm_action with "
                                       f"confirmation_id {p.id} now.")
        elif low == "/mute":
            self.mic_on = not self.mic_on and self.mic is not None
            self.say("Mic on" if self.mic_on else "Mic muted")
        else:
            gate.hear(line)
            self._record(f"\nUser: {line}\nMaya: ")
            self.outbox.put_nowait(line)

    def start_keyboard(self) -> None:
        loop = asyncio.get_running_loop()

        def reader():
            for line in sys.stdin:
                loop.call_soon_threadsafe(self.command, line)

        threading.Thread(target=reader, daemon=True).start()

    async def outbox_loop(self) -> None:
        while True:
            text = await self.outbox.get()
            while not self.session:
                await asyncio.sleep(0.3)
            try:
                await self.session.send_realtime_input(text=text)
            except Exception as exc:
                self.say(f"\n[Send failed, will retry] {exc}")
                await asyncio.sleep(1)
                self.outbox.put_nowait(text)

    async def reminder_loop(self) -> None:
        unspoken: list[str] = []
        while True:
            for text in self.maya.reminders.pop_due():
                self.say(f"\n[REMINDER] {text}")  # shown even while disconnected
                unspoken.append(text)
            if self.session and not self.speaking:
                while unspoken:
                    text = unspoken.pop(0)
                    self.outbox.put_nowait(f"[Reminder due now] Tell the user warmly: {text}")
            await asyncio.sleep(1)

    def summarize(self) -> None:
        """Save one useful line about this chat (not 'a session happened')."""
        talk = "".join(self.transcript).strip()
        if self.maya.memory.private or talk.count("User:") < 3:
            return
        try:
            from .brain import parse_json
            text, _ = self.maya.brain.generate(
                self.maya.cfg.fast_models,
                'Summarise this chat for future memory as JSON {"topic":"","summary":"one sentence","mood":""}. '
                "Leave out secrets and anything the user asked you not to remember.\n" + talk[-8000:], as_json=True)
            data = parse_json(text)
            self.maya.memory.add_interaction(str(data["topic"]), str(data["summary"]), str(data.get("mood", "")))
        except Exception as exc:
            self.say(f"[Memory summary skipped] {exc}")
