"""Browser <-> Gemini Live bridge.

Browser -> server:  binary frames = 16 kHz mono PCM16 mic audio
                    text frames   = {"type": "text", "text": ...} | {"type": "stop"}
Server -> browser:  binary frames = 24 kHz mono PCM16 agent speech
                    text frames   = JSON events (transcript, tool_result, pending_action,
                                    interrupted, turn_complete, error, ready)

The API key and tools stay on the server; the model only acts through
app.tools.execute."""

import asyncio
import contextlib
import json
import logging
import uuid
from pathlib import Path

from fastapi import WebSocket, WebSocketDisconnect
from google import genai
from google.genai import types

from app.config import get_settings
from app.db import SessionLocal
from app.models import Employee
from app.session_state import SessionState
from app.tools import ToolContext, declarations, execute

log = logging.getLogger(__name__)
PROMPT = (Path(__file__).resolve().parent.parent / "agent" / "system_prompt.md").read_text(encoding="utf-8")
MIC_MIME = "audio/pcm;rate=16000"


def live_config(employee: Employee | None) -> types.LiveConnectConfig:
    s = get_settings()
    prompt = PROMPT.format(employee_name=employee.name if employee else "a warehouse employee",
                           employee_role=employee.role if employee else "employee")
    return types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=prompt,
        tools=[types.Tool(function_declarations=declarations())],
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=s.gemini_voice))),
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        context_window_compression=types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()),
    )


class Conversation:
    """Tracks what the employee said in their latest utterance. A new utterance
    starts when they speak after the agent has spoken; each one is a new turn."""

    def __init__(self, state: SessionState):
        self.state = state
        self.user_text = ""
        self.agent_spoke = True

    async def heard(self, chunk: str) -> None:
        if self.agent_spoke:
            self.user_text = ""
            self.agent_spoke = False
            await self.state.next_turn()
        self.user_text += chunk

    def agent_output(self) -> None:
        self.agent_spoke = True


async def voice_session(ws: WebSocket, employee_id: int | None) -> None:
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

    async with SessionLocal() as db:
        employee = await db.get(Employee, employee_id) if employee_id else None

    session_id = uuid.uuid4().hex
    state = SessionState(session_id)
    await state.init(employee_id)
    convo = Conversation(state)
    ctx = ToolContext(session_id=session_id, employee_id=employee_id, state=state,
                      user_utterance=lambda: convo.user_text, emit=emit)

    # The Live (BidiGenerateContent) endpoint exists on v1beta, not on the SDK's default v1.
    client = genai.Client(api_key=settings.gemini_api_key,
                          http_options=types.HttpOptions(api_version="v1beta"))
    try:
        async with client.aio.live.connect(model=settings.gemini_live_model,
                                           config=live_config(employee)) as live:
            await emit({"type": "ready", "session_id": session_id, "model": settings.gemini_live_model})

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
                        if data.get("type") == "text" and data.get("text"):
                            await convo.heard(data["text"])
                            await emit({"type": "transcript", "role": "user", "text": data["text"]})
                            await live.send_realtime_input(text=data["text"])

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
                                await emit({"type": "transcript", "role": "agent",
                                            "text": sc.output_transcription.text})
                            if sc.model_turn:
                                for part in sc.model_turn.parts or []:
                                    if part.inline_data and part.inline_data.data:
                                        convo.agent_output()
                                        await send_audio(part.inline_data.data)
                            if sc.interrupted:
                                await emit({"type": "interrupted"})
                            if sc.turn_complete:
                                await emit({"type": "turn_complete"})
                        if msg.tool_call:
                            responses = []
                            for fc in msg.tool_call.function_calls or []:
                                await emit({"type": "tool_call", "tool": fc.name, "args": fc.args})
                                result = await execute(ctx, fc.name, fc.args)
                                responses.append(types.FunctionResponse(id=fc.id, name=fc.name, response=result))
                            await live.send_tool_response(function_responses=responses)
                        if msg.go_away:
                            await emit({"type": "notice", "text": "Voice session ending soon; reconnect."})

            # Have the agent greet first so the employee knows it is live.
            name = employee.name.split()[0] if employee else ""
            await live.send_realtime_input(text=f"(Session started. Greet {name} in one short Hinglish sentence.)")

            tasks = [asyncio.create_task(upstream()), asyncio.create_task(downstream())]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in pending:
                t.cancel()
            for t in done:
                if t.exception() and not isinstance(t.exception(), WebSocketDisconnect):
                    raise t.exception()
    except WebSocketDisconnect:
        pass
    except Exception as e:  # noqa: BLE001
        log.exception("voice session failed")
        with contextlib.suppress(Exception):
            await emit({"type": "error", "error": str(e)})
    finally:
        with contextlib.suppress(Exception):
            await ws.close()
