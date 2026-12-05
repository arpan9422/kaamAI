"""Browser <-> Gemini Live bridge.

Browser -> server:  binary frames = 16 kHz mono PCM16 mic audio
                    (?resume=<session_id> reconnects into a dropped session)
                    text frames   = {"type": "text", "text": ...} | {"type": "stop"}
                                    | {"type": "frame", "jpeg": <base64>}  (camera on, ~1 a second)
                                    | {"type": "camera", "on": false}
Server -> browser:  binary frames = 24 kHz mono PCM16 agent speech
                    text frames   = JSON events (transcript, tool_result, pending_action,
                                    interrupted, turn_complete, error, ready)

The API key and tools stay on the server; the model only acts through
app.tools.execute. Each finished turn is recorded in the worker's LangGraph
memory (app.agent.memory), which also keeps the Live resumption handle so a
dropped connection continues the same conversation."""

import asyncio
import base64
import binascii
import contextlib
import json
import logging
import time
import uuid
from pathlib import Path

from fastapi import WebSocket, WebSocketDisconnect
from google import genai
from google.genai import types

from app import credits, events
from app.agent import memory
from app.config import get_settings
from app.db import SessionLocal
from app.permissions import Member, describe
from app.session_state import SessionState
from app.tools import ToolContext, declarations, execute
from app.tools.vision import set_frame

log = logging.getLogger(__name__)
PROMPT_FILE = Path(__file__).resolve().parent.parent / "agent" / "system_prompt.md"
MIC_MIME = "audio/pcm;rate=16000"
MAX_FRAME = 400_000  # bytes of JPEG; the phone sends about 768 px at 0.6 quality
JPEG_START = bytes([0xFF, 0xD8])


LANGUAGE_NAMES = {"marathi": "Marathi", "hindi": "Hindi", "english": "English", "hinglish": "Hinglish (Hindi-English mix)"}


def language_name(employee: Member | None) -> str:
    return LANGUAGE_NAMES.get((employee.language if employee else "") or "", "Hinglish (Hindi-English mix)")


def position_note(m: Member | None) -> str:
    if m is None:
        return "employee"
    can = ", ".join(describe(m.permissions)) or "look things up"
    return f"{m.position} at {m.store_name}; may: {can}"


def live_config(employee: Member | None, briefing: str | None = None,
                handle: str | None = None) -> types.LiveConnectConfig:
    s = get_settings()
    # Read per session so prompt edits apply to the next conversation without a restart.
    prompt = PROMPT_FILE.read_text(encoding="utf-8").format(employee_name=employee.name if employee else "a warehouse employee",
                           employee_role=position_note(employee),
                           employee_language=language_name(employee))
    if briefing:
        prompt += "\n\n" + briefing
    return types.LiveConnectConfig(
        # Always on, so the server hands us resumption handles; with a handle, continue that session.
        session_resumption=types.SessionResumptionConfig(handle=handle),
        response_modalities=[types.Modality.AUDIO],
        system_instruction=prompt,
        tools=[types.Tool(function_declarations=declarations())],
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=s.gemini_voice))),
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        context_window_compression=types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()),
        realtime_input_config=types.RealtimeInputConfig(automatic_activity_detection=types.AutomaticActivityDetection(
            start_of_speech_sensitivity=(getattr(types.StartSensitivity, f"START_SENSITIVITY_{s.voice_start_sensitivity.upper()}")
                                         if s.voice_start_sensitivity else None),
            end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_HIGH,
            silence_duration_ms=s.voice_silence_ms,
        )),
        thinking_config=(types.ThinkingConfig(thinking_level=s.gemini_live_thinking.upper())
                         if s.gemini_live_thinking else None),
    )


class Conversation:
    """Tracks what the employee said in their latest utterance. A new utterance
    starts when they speak after the agent has spoken; each one is a new turn."""

    def __init__(self, state: SessionState):
        self.state = state
        self.user_text = ""
        self.agent_spoke = True
        # Streaming stats for the current reply.
        self.last_input_at: float | None = None
        self.first_audio_at: float | None = None
        self.audio_chunks = 0
        self.transcript_chunks = 0
        # The turn being built for memory: worker words, tool calls, reply text.
        self.agent_text = ""
        self.tools: list[tuple[str, str, dict, dict]] = []
        self.user_recorded = False
        self.handle: str | None = None
        # Tokens Gemini billed for the current reply, by modality (for cost per shipment).
        self.usage: dict[str, int] = {}
        # The same, summed over the whole turn: kept with the turn's credit charge.
        self.turn_usage: dict[str, int] = {}

    def add_usage(self, um) -> None:
        def add(key: str, n: int | None) -> None:
            if n:
                self.usage[key] = self.usage.get(key, 0) + n
        for side, details in (("in", um.prompt_tokens_details), ("out", um.response_tokens_details)):
            for d in details or []:
                add(f"{side}_{str(d.modality).split('.')[-1].lower()}", d.token_count)
        add("in_total", um.prompt_token_count)
        add("out_total", um.response_token_count)
        add("thoughts", um.thoughts_token_count)
        add("tool_prompt", um.tool_use_prompt_token_count)
        add("cached", um.cached_content_token_count)

    def take_turn(self) -> dict:
        """What to record for the turn that just finished, then start a fresh one."""
        turn = {"user": "" if self.user_recorded else self.user_text, "agent": self.agent_text,
                "tools": self.tools, "handle": self.handle}
        self.user_recorded = True
        self.agent_text, self.tools = "", []
        return turn

    async def heard(self, chunk: str) -> None:
        if self.agent_spoke:
            self.user_text = ""
            self.agent_spoke = False
            self.user_recorded = False
            await self.state.next_turn()
        self.user_text += chunk
        self.last_input_at = time.monotonic()
        self.transcript_chunks += 1

    def agent_output(self) -> None:
        self.agent_spoke = True

    def audio_out(self) -> float | None:
        """Count a reply audio chunk; on the first one, return ms since the employee stopped."""
        self.audio_chunks += 1
        if self.first_audio_at is None:
            self.first_audio_at = time.monotonic()
            if self.last_input_at is not None:
                return (self.first_audio_at - self.last_input_at) * 1000
        return None

    def turn_stats(self) -> dict:
        stats = {"audio_chunks": self.audio_chunks, "input_transcript_chunks": self.transcript_chunks,
                 "usage": self.usage}
        self.usage = {}
        if self.first_audio_at and self.last_input_at and self.first_audio_at > self.last_input_at:
            stats["first_audio_ms"] = round((self.first_audio_at - self.last_input_at) * 1000)
        self.first_audio_at, self.audio_chunks, self.transcript_chunks = None, 0, 0
        return stats


async def _safe(coro, what: str, default=None, timeout: float = 4.0):
    """Memory helps the agent but must never stop (or stall) a conversation."""
    try:
        return await asyncio.wait_for(coro, timeout)
    except Exception:  # noqa: BLE001
        log.warning("memory: %s failed", what, exc_info=True)
        return default


async def voice_session(ws: WebSocket, member: Member, greet: bool = True,
                        resume: str | None = None) -> None:
    """One voice conversation, inside the caller's store (set by auth) and position."""
    employee_id = member.employee_id
    await ws.accept()
    send_lock = asyncio.Lock()

    async def emit(event: dict) -> None:
        async with send_lock:
            await ws.send_text(json.dumps(event, default=str, ensure_ascii=False))

    async def send_audio(data: bytes) -> None:
        async with send_lock:
            await ws.send_bytes(data)

    settings = get_settings()
    if not settings.gemini_api_key:
        await emit({"type": "error", "error": "GEMINI_API_KEY is not set in backend/.env"})
        await ws.close()
        return

    try:  # a store whose AI credits are used up does not open a call
        await credits.ensure(member.store_id)
    except credits.CreditsPaused as e:
        await emit({"type": "credits_paused", "error": str(e)})
        await ws.close(code=4402, reason="AI credits used up")
        return

    employee = member
    use_memory = settings.memory_enabled

    # Reconnecting? Keep the same session (its drafts and "isko" pointers) if it is this person's.
    session_id, handle = None, None
    if resume and employee_id:
        old = SessionState(resume)
        if await old.get_int("employee_id") == employee_id and await old.get_int("store_id") == member.store_id:
            session_id, state = resume, old
            if use_memory:
                handle = await _safe(memory.resume_handle(employee_id, resume), "resume lookup")
    if session_id is None:
        session_id = uuid.uuid4().hex
        state = SessionState(session_id)
        await state.init(employee_id)
        await state.set(store_id=member.store_id)
    reconnected = session_id == resume
    brief = await _safe(memory.briefing(employee, session_id), "briefing") if use_memory else None

    convo = Conversation(state)
    ctx = ToolContext(session_id=session_id, employee_id=employee_id, state=state,
                      user_utterance=lambda: convo.user_text, emit=emit, member=member)
    background: set[asyncio.Task] = set()

    def record(turn: dict) -> None:
        if not use_memory or not (turn["user"] or turn["agent"] or turn["tools"] or turn["handle"]):
            return
        task = asyncio.create_task(_safe(memory.record_turn(employee_id, session_id, **turn), "record turn", timeout=20))
        background.add(task)
        task.add_done_callback(background.discard)

    # The Live (BidiGenerateContent) endpoint exists on v1beta, not on the SDK's default v1.
    client = genai.Client(api_key=settings.gemini_api_key,
                          http_options=types.HttpOptions(api_version="v1beta"))

    async def converse(live, resumed: bool) -> None:
        await emit({"type": "ready", "session_id": session_id, "model": settings.gemini_live_model,
                    "resumed": resumed, "reconnected": reconnected})

        async def say(note: str) -> None:
            await live.send_realtime_input(text=note)

        async def close(why: str) -> None:
            await emit({"type": "error", "error": why, "fatal": True})
            await ws.close(code=4403, reason="access removed")

        await events.register_session(session_id, events.LiveSession(emit=emit, say=say, employee_id=employee_id,
                                                                     store_id=member.store_id, close=close))

        async def upstream() -> None:
            while True:
                msg = await ws.receive()
                if msg["type"] == "websocket.disconnect":
                    return
                if msg.get("bytes"):
                    await live.send_realtime_input(audio=types.Blob(data=msg["bytes"], mime_type=MIC_MIME))
                elif msg.get("text"):
                    data = json.loads(msg["text"])
                    if data.get("type") == "stop":
                        return
                    if data.get("type") == "frame" and data.get("jpeg"):
                        try:
                            jpeg = base64.b64decode(data["jpeg"], validate=True)
                        except (binascii.Error, ValueError):
                            continue
                        if 0 < len(jpeg) <= MAX_FRAME and jpeg.startswith(JPEG_START):
                            set_frame(ctx, jpeg)  # kept for look_and_count / report_damage
                            await live.send_realtime_input(video=types.Blob(data=jpeg, mime_type="image/jpeg"))
                        continue
                    if data.get("type") == "camera" and not data.get("on"):
                        ctx.extra.pop("frame", None)
                        continue
                    if data.get("type") == "audio_end":
                        await live.send_realtime_input(audio_stream_end=True)
                        continue
                    if data.get("type") == "text" and data.get("text"):
                        await convo.heard(data["text"])
                        await emit({"type": "transcript", "role": "user", "text": data["text"]})
                        await live.send_realtime_input(text=data["text"])

        ending = False  # credits ran out: one last spoken line, then the call closes

        async def charge_turn() -> bool:
            """Charge the finished turn. True once the call should end (credits ran out)."""
            nonlocal ending
            usage, convo.turn_usage = convo.turn_usage, {}
            if ending:  # the closing line has been said
                await ws.close(code=4402, reason="AI credits used up")
                return True
            try:
                b = await credits.spend(member.store_id, "voice_turn", employee_id=employee_id,
                                        meta={"session": session_id, "tokens": usage})
            except Exception:  # noqa: BLE001  never let accounting break a live call
                log.warning("credits: could not charge a voice turn", exc_info=True)
                return False
            if b and b.paused:
                ending = True
                await emit({"type": "credits_paused", "error": credits.PAUSED_MESSAGE})
                await live.send_realtime_input(text=(
                    f"(The store's AI credits are used up. In one short sentence in {language_name(employee)}, tell "
                    "the employee: AI credits are finished, ask the owner to recharge; entries by hand on the "
                    "screen still work. Say nothing else and call no tools.)"))
            return False

        async def downstream() -> None:
            while True:
                async for msg in live.receive():
                    sc = msg.server_content
                    if sc:
                        if sc.input_transcription and sc.input_transcription.text:
                            await convo.heard(sc.input_transcription.text)
                            await emit({"type": "transcript", "role": "user",
                                        "text": sc.input_transcription.text})
                        if sc.output_transcription and sc.output_transcription.text:
                            convo.agent_output()
                            convo.agent_text += sc.output_transcription.text
                            await emit({"type": "transcript", "role": "agent",
                                        "text": sc.output_transcription.text})
                        if sc.model_turn:
                            for part in sc.model_turn.parts or []:
                                if part.inline_data and part.inline_data.data:
                                    convo.agent_output()
                                    waited = convo.audio_out()
                                    await send_audio(part.inline_data.data)
                                    if waited is not None:
                                        await emit({"type": "latency", "first_audio_ms": round(waited)})
                        if sc.interrupted:
                            await emit({"type": "interrupted"})
                        if sc.turn_complete:
                            await emit({"type": "turn_complete", **convo.turn_stats()})
                            record(convo.take_turn())
                            if await charge_turn():
                                return
                    if msg.tool_call:
                        responses = []
                        for fc in msg.tool_call.function_calls or []:
                            await emit({"type": "tool_call", "tool": fc.name, "args": fc.args})
                            result = await execute(ctx, fc.name, fc.args)
                            convo.tools.append((fc.id or uuid.uuid4().hex[:12], fc.name, dict(fc.args or {}), result))
                            responses.append(types.FunctionResponse(id=fc.id, name=fc.name, response=result))
                        await live.send_tool_response(function_responses=responses)
                    # Gemini heard the worker start/stop talking. The browser uses "start" to cut
                    # its own playback at once (barge-in), even for reply audio already queued.
                    va = msg.voice_activity
                    if va and va.voice_activity_type:
                        kind = str(va.voice_activity_type).split(".")[-1]
                        await emit({"type": "vad", "state": "start" if kind.endswith("START") else "end"})
                    sig = msg.voice_activity_detection_signal
                    if sig and sig.vad_signal_type:
                        kind = str(sig.vad_signal_type).split(".")[-1]
                        await emit({"type": "vad", "state": "start" if kind.endswith("SOS") else "end"})
                    if msg.usage_metadata:
                        convo.add_usage(msg.usage_metadata)
                        for k, v in convo.usage.items():
                            convo.turn_usage[k] = convo.turn_usage.get(k, 0) + v
                        # Billing data (tokens by modality) for cost tracking.
                        await emit({"type": "usage", **convo.usage})
                        convo.usage = {}
                    update = msg.session_resumption_update
                    if update and update.resumable and update.new_handle:
                        convo.handle = update.new_handle
                    if msg.go_away:
                        # The client reconnects with ?resume=, continuing this conversation.
                        await emit({"type": "notice", "text": "Voice session ending soon; reconnecting."})

        if resumed:
            pass  # Gemini still has the whole conversation: carry on silently.
        elif reconnected:
            await live.send_realtime_input(text="(The connection dropped and is back. Do not greet again; "
                                                "if a draft was waiting for a yes, ask for it in one short sentence.)")
        elif greet:  # skipped when the session was opened to answer a typed question
            name = employee.name.split()[0] if employee else ""
            await live.send_realtime_input(text=f"(Session started. Greet {name} in one short sentence in {language_name(employee)}; "
                                                "if the context says an approval came through, mention it.)")

        tasks = [asyncio.create_task(upstream()), asyncio.create_task(downstream())]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()
        for t in done:
            if t.exception() and not isinstance(t.exception(), WebSocketDisconnect):
                raise t.exception()

    try:
        # With a handle, try to resume; if Gemini no longer has that session, start fresh with the briefing.
        for attempt in ([handle, None] if handle else [None]):
            started = False
            try:
                connecting = client.aio.live.connect(model=settings.gemini_live_model,
                                                     config=live_config(employee, brief, attempt))
                # A Gemini connect that hangs must fail visibly (the browser then retries).
                live = await asyncio.wait_for(connecting.__aenter__(), timeout=20)
                try:
                    started = True
                    await converse(live, resumed=attempt is not None)
                finally:
                    with contextlib.suppress(Exception):
                        await asyncio.wait_for(connecting.__aexit__(None, None, None), timeout=5)
                break
            except WebSocketDisconnect:
                raise
            except Exception:
                if started or attempt is None:
                    raise
                log.info("could not resume Live session %s; starting fresh", session_id)
    except WebSocketDisconnect:
        pass
    except Exception as e:  # noqa: BLE001
        log.exception("voice session failed")
        with contextlib.suppress(Exception):
            await emit({"type": "error", "error": str(e)})
    finally:
        await events.unregister_session(session_id)
        # Keep the last partial turn and the newest handle, so a reconnect can resume.
        record(convo.take_turn())
        if background:
            await asyncio.gather(*background, return_exceptions=True)
        with contextlib.suppress(Exception):
            await ws.close()
