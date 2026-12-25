"""The voice loop against a fake SDK and fake server (no network, no microphone)."""
import asyncio
from types import SimpleNamespace as NS

from maya.live import LiveSession, declarations


class Anything:
    """Stands in for google.genai.types: records constructor arguments."""
    def __getattr__(self, name):
        if name in ("Type", "Behavior"):
            return type("E", (), {"__getattr__": lambda s, n: n})()
        return lambda **kw: NS(kind=name, **kw)


def msg(**kw):
    base = dict(tool_call=None, server_content=None, session_resumption_update=None, go_away=None,
                tool_call_cancellation=None)
    base.update(kw)
    return NS(**base)


def content(**kw):
    base = dict(interrupted=False, input_transcription=None, output_transcription=None, model_turn=None,
                turn_complete=False)
    base.update(kw)
    return msg(server_content=NS(**base))


class Session:
    def __init__(self, script):
        self.script, self.sent, self.responses = list(script), [], []

    async def send_realtime_input(self, **kw):
        self.sent.append(kw)

    async def send_tool_response(self, function_responses):
        self.responses += function_responses

    async def receive(self):
        if not self.script:
            await asyncio.sleep(30)
        for item in self.script.pop(0):
            yield item
            await asyncio.sleep(0.05)


class Client:
    def __init__(self, sessions):
        self.sessions, self.configs, self.models = list(sessions), [], []
        self.aio = NS(live=self)

    def connect(self, model, config):
        self.models.append(model)
        self.configs.append(config)
        item = self.sessions.pop(0)

        class Ctx:
            async def __aenter__(_):
                if isinstance(item, Exception):
                    raise item
                return item

            async def __aexit__(_, *a):
                return False

        return Ctx()


def test_declarations(env):
    tools = declarations(env.maya.registry, Anything(), "gemini-3.8-live")[0].function_declarations
    by_name = {t.name: t for t in tools}
    assert len(by_name) == len(env.maya.registry.tools)
    assert by_name["think_deep"].behavior == "NON_BLOCKING" and by_name["type_text"].behavior == "BLOCKING"
    old = declarations(env.maya.registry, Anything(), "gemini-3.1-flash-live-preview")[0].function_declarations
    assert not hasattr(old[0], "behavior")


def test_tool_call_resume_and_model_fallback(env):
    call = NS(id="1", name="get_time", args={})
    first = Session([[msg(session_resumption_update=NS(resumable=True, new_handle="H1")),
                      msg(tool_call=NS(function_calls=[call]))],
                     [msg(go_away=NS(time_left="5s"))]])
    second = Session([])
    client = Client([RuntimeError("model not found"), first, second])
    env.maya.cfg = env.cfg.__class__(**{**env.cfg.__dict__, "live_models": ("gone", "gemini-3.8-live")})

    async def go():
        live = LiveSession(env.maya, client, Anything(), say=lambda *a, **k: None)
        task = asyncio.create_task(live.run())
        for _ in range(300):
            if len(client.configs) == 3:
                break
            await asyncio.sleep(0.02)
        live.command("hello typed")
        await asyncio.sleep(0.2)
        live.command("/quit")
        await asyncio.wait_for(task, 5)

    asyncio.run(go())
    assert client.models == ["gone", "gemini-3.8-live", "gemini-3.8-live"]
    assert client.configs[2].session_resumption.handle == "H1"
    assert first.responses[0].response["result"]["timezone"] == "Asia/Kolkata"
    assert {"text": "hello typed"} in second.sent
    assert not any("Hi Maya" in str(s) for s in second.sent)  # no second greeting


def test_spoken_confirmation_through_the_session(env):
    live = LiveSession(env.maya, None, Anything(), say=lambda *a, **k: None)

    async def go():
        held = await env.maya.registry.execute("press_hotkey", {"keys": ["alt", "f4"]})
        text = lambda t: NS(text=t)
        live.on_content(content(input_transcription=text("band kar do")).server_content)
        live.on_content(content(output_transcription=text("Pakka band karu?")).server_content)
        live.on_content(content(turn_complete=True).server_content)
        live.on_content(content(input_transcription=text("ha")).server_content)
        live.on_content(content(input_transcription=text("an")).server_content)  # fragments
        return await env.maya.registry.execute("confirm_action", {"confirmation_id": held["confirmation_id"]})

    assert "status" in asyncio.run(go())


def test_mic_is_closed_while_maya_talks(env):
    live = LiveSession(env.maya, None, Anything(), mic=object(), say=print)
    assert live.mic_open()
    live.speaking = True
    assert not live.mic_open()
    live.headphones = True
    assert live.mic_open()
    live.command("/mute")
    assert not live.mic_open()
