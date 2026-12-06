import re
import time
import asyncio
import io
import wave
import base64
import logging
from typing import Optional, Any, Dict

from app.config import settings
from app.core.database import record_api_usage, record_usage_background
from app.core.pricing import calculate_cost, extract_gemini_usage
from livekit.agents import tts, stt, utils, DEFAULT_API_CONNECT_OPTIONS

logger = logging.getLogger("voice_adapters")

# Bounded side-channel cache for Gemini Live thoughts_token_count (never mutates Pydantic metrics)
_REALTIME_THINKING_TOKENS: Dict[str, int] = {}
_REALTIME_HOOK_INSTALLED = False


def pop_realtime_thinking_tokens(request_id: Optional[str]) -> int:
    if not request_id:
        return 0
    return int(_REALTIME_THINKING_TOKENS.pop(str(request_id), 0) or 0)


def install_realtime_thinking_hook() -> None:
    """Crash-safe hook preserving Gemini Live thoughts_token_count across LiveKit metrics."""
    global _REALTIME_HOOK_INSTALLED
    if _REALTIME_HOOK_INSTALLED or not _GEMINI_REALTIME_AVAILABLE:
        return
    try:
        rt_cls = getattr(google_realtime, "RealtimeSession", None)
        if rt_cls is None or not hasattr(rt_cls, "_handle_usage_metadata"):
            logger.warning("[GeminiLive] RealtimeSession._handle_usage_metadata not found; thinking token hook skipped.")
            return
        orig_handler = rt_cls._handle_usage_metadata
        if getattr(orig_handler, "_voicerag_thinking_hooked", False):
            _REALTIME_HOOK_INSTALLED = True
            return

        def _wrapped_handle_usage_metadata(self, usage_metadata: Any) -> None:
            try:
                cur_gen = getattr(self, "_current_generation", None)
                resp_id = getattr(cur_gen, "response_id", None) if cur_gen is not None else None
                thoughts = int(getattr(usage_metadata, "thoughts_token_count", 0) or 0)
                if resp_id and thoughts > 0:
                    if len(_REALTIME_THINKING_TOKENS) > 1024:
                        _REALTIME_THINKING_TOKENS.clear()
                    _REALTIME_THINKING_TOKENS[str(resp_id)] = thoughts
            except Exception as hook_err:
                logger.warning(f"[GeminiLive] Failed to capture thoughts_token_count: {hook_err}")
            return orig_handler(self, usage_metadata)

        _wrapped_handle_usage_metadata._voicerag_thinking_hooked = True  # type: ignore[attr-defined]
        rt_cls._handle_usage_metadata = _wrapped_handle_usage_metadata
        _REALTIME_HOOK_INSTALLED = True
    except Exception as exc:
        logger.warning(f"[GeminiLive] Could not install thinking token hook safely: {exc}")

# Try importing Google GenAI SDK and LiveKit Google plugin
try:
    from google import genai
    from google.genai import types as genai_types
    _GENAI_AVAILABLE = True
except ImportError:
    genai = None  # type: ignore
    genai_types = None  # type: ignore
    _GENAI_AVAILABLE = False

try:
    from livekit.plugins.google.beta import GeminiSTT
    _GEMINI_STT_AVAILABLE = True
except ImportError:
    GeminiSTT = None  # type: ignore
    _GEMINI_STT_AVAILABLE = False

try:
    from livekit.plugins.google import realtime as google_realtime
    _GEMINI_REALTIME_AVAILABLE = True
except ImportError:
    google_realtime = None  # type: ignore
    _GEMINI_REALTIME_AVAILABLE = False

from livekit.agents.types import NOT_GIVEN

from livekit.plugins import openai
from livekit.plugins.openai import tts as openai_tts

# Monkey-patch livekit.plugins.openai.TTS to support streaming_supported parameter
# and non-streaming fallback for proxies (e.g. CheaperInference) that do not support chunked/SSE streaming.
if not hasattr(openai.TTS, "_streaming_supported_patched"):
    _orig_openai_tts_init = openai.TTS.__init__
    _orig_openai_chunked_run = openai_tts.ChunkedStream._run

    def _patched_openai_tts_init(self, *args, streaming_supported: bool = True, **kwargs):
        self.streaming_supported = streaming_supported
        _orig_openai_tts_init(self, *args, **kwargs)

    async def _patched_openai_chunked_run(self, output_emitter: tts.AudioEmitter) -> None:
        if getattr(self._tts, "streaming_supported", True) is False:
            resp = await self._tts._client.audio.speech.create(
                input=self.input_text,
                model=self._opts.model,
                voice=self._opts.voice,
                response_format=self._opts.response_format,
                speed=self._opts.speed,
                instructions=self._opts.instructions or openai_tts.openai.omit,
                stream_format=openai_tts.openai.omit,
                timeout=openai_tts.httpx.Timeout(30, connect=self._conn_options.timeout),
            )
            media_type = resp.response.headers.get("content-type", "").split(";")[0].strip().lower()
            mime_type = (
                media_type
                if media_type in openai_tts.DECODABLE_CONTENT_TYPES
                else f"audio/{self._opts.response_format}"
            )
            output_emitter.initialize(
                request_id=resp.response.headers.get("x-request-id", "") or resp.response.headers.get("apim-request-id", ""),
                sample_rate=self._tts.sample_rate,
                num_channels=openai_tts.NUM_CHANNELS,
                mime_type=mime_type,
            )
            output_emitter.push(resp.content)
            output_emitter.flush()
        else:
            await _orig_openai_chunked_run(self, output_emitter)

    openai.TTS.__init__ = _patched_openai_tts_init
    openai_tts.ChunkedStream._run = _patched_openai_chunked_run
    openai.TTS._streaming_supported_patched = True

if not hasattr(openai.TTS, "update_voice"):
    def _openai_update_voice(self, voice_name: str) -> None:
        if voice_name:
            logger.info(f"[openai.TTS] voice updated: '{getattr(self._opts, 'voice', '')}' -> '{voice_name}'")
            self.update_options(voice=voice_name)
    openai.TTS.update_voice = _openai_update_voice

if not hasattr(openai.TTS, "voice"):
    openai.TTS.voice = property(lambda self: getattr(self._opts, "voice", ""))


class GeminiTTSAdapter(tts.TTS):
    """Provider-independent LiveKit TTS adapter for Google Gemini 3.8 Flash-Lite TTS

    Uses the Google GenAI Interactions API (POST /v1beta/interactions) to synthesize
    natural, high-fidelity conversational audio with dynamic multilingual voice mapping.
    """

    def __init__(
        self,
        model: Optional[str] = None,
        voice: Optional[str] = None,
        api_key: Optional[str] = None,
        sample_rate: int = 24000,
        num_channels: int = 1,
        session_id: Optional[str] = None,
    ) -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=sample_rate,
            num_channels=num_channels,
        )
        raw_model = model or settings.GEMINI_TTS_MODEL or "gemini-3.8-flash-lite-tts"
        if "live" in str(raw_model).lower() or not raw_model:
            logger.warning(f"Non-TTS Gemini model '{raw_model}' passed to GeminiTTSAdapter. Auto-routing to 'gemini-3.8-flash-lite-tts'.")
            self._model = "gemini-3.8-flash-lite-tts"
        else:
            self._model = raw_model
        self._voice = voice or settings.get_tts_voice("en") or "Kore"
        self._api_key = api_key or settings.GEMINI_API_KEY
        self.session_id = session_id or "livekit-session"
        self.user_id: Optional[str] = None

        if not _GENAI_AVAILABLE:
            raise RuntimeError("google-genai package is not installed.")

        self._client = genai.Client(
            api_key=self._api_key,
            http_options={"api_version": "v1beta"}
        )

    @property
    def model(self) -> str:
        return self._model

    @property
    def provider(self) -> str:
        return "google-gemini"

    @property
    def voice(self) -> str:
        return self._voice

    def update_voice(self, voice_name: str) -> None:
        """Dynamically switch voice persona between turns (e.g., English -> Kore, Hindi -> Puck, Arabic -> Leda)."""
        if voice_name and voice_name != self._voice:
            logger.info(f"GeminiTTSAdapter voice updated: '{self._voice}' -> '{voice_name}'")
            self._voice = voice_name

    def update_options(self, *, voice: Optional[str] = None, **kwargs) -> None:
        """Compatibility method for LiveKit options update."""
        if voice:
            self.update_voice(voice)

    def synthesize(
        self,
        text: str,
        *,
        conn_options: Any = DEFAULT_API_CONNECT_OPTIONS
    ) -> tts.ChunkedStream:
        return _GeminiTTSChunkedStream(
            tts=self,
            input_text=text,
            conn_options=conn_options
        )


class _GeminiTTSChunkedStream(tts.ChunkedStream):
    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        adapter: GeminiTTSAdapter = self._tts  # type: ignore

        raw_text = (self._input_text or "").strip()
        if not raw_text:
            return

        # Split into natural sentences (. ! ? ؟ । \n) for parallel chunked streaming
        sentences = [
            s.strip() for s in re.split(r'(?<=[.!?؟।\n])\s+', raw_text) if s.strip()
        ]
        if not sentences:
            sentences = [raw_text]

        async def _synth_sentence(sentence: str) -> tuple[bytes, int, int] | None:
            req_id = f"tts_{utils.shortuuid()}"
            try:
                model_to_use = adapter._model
                if "live" in str(model_to_use).lower():
                    model_to_use = "gemini-3.8-flash-lite-tts"
                try:
                    interaction = await adapter._client.aio.interactions.create(
                        model=model_to_use,
                        input=[{
                            "type": "user_input",
                            "content": [{
                                "type": "text",
                                "text": sentence,
                                "annotations": [{
                                    "type": "speech_metadata",
                                    "style": "natural and conversational",
                                }],
                            }],
                        }],
                        response_format={"type": "audio"},
                        generation_config={
                            "speech_config": [
                                {"voice": adapter._voice},
                            ]
                        },
                    )
                except Exception as inner_err:
                    # Retry without speech annotations if model rejected annotations or gave 400
                    if "annotation" in str(inner_err).lower() or "metadata" in str(inner_err).lower() or "400" in str(inner_err):
                        interaction = await adapter._client.aio.interactions.create(
                            model="gemini-3.8-flash-lite-tts",
                            input=[{
                                "type": "user_input",
                                "content": [{
                                    "type": "text",
                                    "text": sentence,
                                }],
                            }],
                            response_format={"type": "audio"},
                            generation_config={
                                "speech_config": [
                                    {"voice": adapter._voice},
                                ]
                            },
                        )
                    else:
                        raise
                audio_b64 = getattr(interaction.output_audio, "data", None)
                if not audio_b64:
                    return None
                wav_bytes = base64.b64decode(audio_b64)
                with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                    pcm = wf.readframes(wf.getnframes())
                    rate = wf.getframerate()
                    channels = wf.getnchannels()
                    audio_dur = wf.getnframes() / float(rate) if rate > 0 else 0.0

                interaction_usage = getattr(interaction, "usage", None)
                usage = extract_gemini_usage(interaction_usage) if interaction_usage else {
                    "has_usage": False, "input_tokens": 0, "output_tokens": 0, "cached_tokens": 0,
                    "thinking_tokens": 0, "audio_input_tokens": 0, "audio_output_tokens": 0, "raw_metadata": {}
                }
                record_usage_background(
                    request_id=getattr(interaction, "id", None) or req_id,
                    session_id=adapter.session_id or "livekit-session",
                    user_id=getattr(adapter, "user_id", None),
                    channel="voice_modular",
                    capability="tts",
                    operation="tts_synthesize",
                    provider=adapter.provider,
                    model_id=adapter._model,
                    input_tokens=usage["input_tokens"],
                    output_tokens=usage["output_tokens"],
                    cached_tokens=usage["cached_tokens"],
                    thinking_tokens=usage.get("thinking_tokens", 0),
                    audio_input_tokens=usage["audio_input_tokens"],
                    audio_output_tokens=usage["audio_output_tokens"],
                    audio_duration_seconds=audio_dur,
                    character_count=len(sentence),
                    usage_source="provider_exact" if (usage.get("has_usage") and usage["audio_output_tokens"] > 0) else "estimated",
                    latency_ms=(time.perf_counter() - t_s0) * 1000 if "t_s0" in locals() else 0.0,
                    status="success",
                    metadata_json=usage.get("raw_metadata", {}),
                )

                return (pcm, rate, channels)
            except Exception as e:
                logger.warning(f"Gemini TTS synthesis failed for sentence: '{sentence[:30]}...': {e}")
                record_usage_background(
                    request_id=f"{req_id}_err",
                    session_id=adapter.session_id or "livekit-session",
                    user_id=getattr(adapter, "user_id", None),
                    channel="voice_modular",
                    capability="tts",
                    operation="tts_synthesize",
                    provider=adapter.provider,
                    model_id=adapter._model,
                    character_count=len(sentence),
                    status="failed",
                    error_message=str(e),
                )
                return None

        t_synth0 = time.perf_counter()

        # Single sentence: synthesize directly
        if len(sentences) == 1:
            res = await _synth_sentence(sentences[0])
            if res:
                pcm_bytes, rate, channels = res
                ttfa_ms = (time.perf_counter() - t_synth0) * 1000
                logger.info(
                    f"[PERF] first_model_audio_chunk_received delta_ms={ttfa_ms:.2f} bytes={len(pcm_bytes)} model={adapter._model}"
                )
                output_emitter.initialize(
                    request_id=utils.shortuuid(),
                    sample_rate=rate,
                    num_channels=channels,
                    mime_type="audio/pcm",
                )
                output_emitter.push(pcm_bytes)
                logger.info(
                    f"[PERF] playback_started delta_ms={(time.perf_counter() - t_synth0)*1000:.2f} model={adapter._model}"
                )
                output_emitter.flush()
            return

        # Multi-sentence: pipeline all sentences concurrently across async endpoints
        tasks = [asyncio.create_task(_synth_sentence(s)) for s in sentences]
        emitter_initialized = False

        for idx, task in enumerate(tasks):
            res = await task
            if not res:
                continue
            pcm_bytes, rate, channels = res
            if not emitter_initialized:
                ttfa_ms = (time.perf_counter() - t_synth0) * 1000
                logger.info(
                    f"[PERF] first_model_audio_chunk_received delta_ms={ttfa_ms:.2f} bytes={len(pcm_bytes)} model={adapter._model}"
                )
                output_emitter.initialize(
                    request_id=utils.shortuuid(),
                    sample_rate=rate,
                    num_channels=channels,
                    mime_type="audio/pcm",
                )
                emitter_initialized = True
                output_emitter.push(pcm_bytes)
                logger.info(
                    f"[PERF] playback_started delta_ms={(time.perf_counter() - t_synth0)*1000:.2f} model={adapter._model}"
                )
            else:
                output_emitter.push(pcm_bytes)
            logger.info(
                f"[PERF][GeminiTTS] Emitted sentence {idx+1}/{len(sentences)} to audio track"
            )

        if emitter_initialized:
            output_emitter.flush()


class GeminiLiveTTSAdapter(tts.TTS):
    """Real-time LiveKit TTS Adapter for Gemini Multimodal Live API (WebSocket Bidi Stream).
    Connects to client.aio.live.connect(model=...) and streams 24kHz raw PCM audio frames.
    """

    def __init__(
        self,
        model: Optional[str] = None,
        voice: Optional[str] = None,
        thinking_level: Optional[str] = "HIGH",
        api_key: Optional[str] = None,
        sample_rate: int = 24000,
        num_channels: int = 1,
        session_id: Optional[str] = None,
    ) -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=sample_rate,
            num_channels=num_channels,
        )
        self._model = model or getattr(settings, "GEMINI_LIVE_MODEL", "gemini-3.8-live-extended-thinking")
        self._voice = voice or getattr(settings, "GEMINI_LIVE_VOICE", "Charon")
        self._thinking_level = thinking_level or getattr(settings, "GEMINI_LIVE_THINKING_LEVEL", "HIGH")
        self._api_key = api_key or settings.GEMINI_API_KEY
        self.session_id = session_id or "livekit-live-session"
        self.user_id: Optional[str] = None

        if not _GENAI_AVAILABLE:
            raise RuntimeError("google-genai package is not installed.")

        self._client = genai.Client(
            api_key=self._api_key,
            http_options={"api_version": "v1alpha"}
        )

    @property
    def model(self) -> str:
        return self._model

    @property
    def provider(self) -> str:
        return "gemini-live"

    @property
    def voice(self) -> str:
        return self._voice

    def update_voice(self, voice_name: str) -> None:
        if voice_name and voice_name != self._voice:
            logger.info(f"GeminiLiveTTSAdapter voice updated: '{self._voice}' -> '{voice_name}'")
            self._voice = voice_name

    def update_options(self, *, voice: Optional[str] = None, **kwargs) -> None:
        if voice:
            self.update_voice(voice)

    def synthesize(
        self,
        text: str,
        *,
        conn_options: Any = DEFAULT_API_CONNECT_OPTIONS
    ) -> tts.ChunkedStream:
        return _GeminiLiveTTSChunkedStream(
            tts=self,
            input_text=text,
            conn_options=conn_options
        )

    def stream(
        self,
        *,
        conn_options: Any = DEFAULT_API_CONNECT_OPTIONS
    ) -> tts.SynthesizeStream:
        return tts.StreamAdapter(tts=self).stream(conn_options=conn_options)


class _GeminiLiveTTSChunkedStream(tts.ChunkedStream):
    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        adapter: GeminiLiveTTSAdapter = self._tts  # type: ignore
        raw_text = (self._input_text or "").strip()
        if not raw_text:
            return

        # Strip internal citation markers if present (e.g. [chunk_1])
        if "[" in raw_text and "]" in raw_text:
            raw_text = re.sub(r"\[(?:chunk_[a-zA-Z0-9_\-\.]+|\d+)\]", "", raw_text).strip()
            if not raw_text:
                return

        valid_voices = {"charon": "Charon", "puck": "Puck", "kore": "Kore", "fenrir": "Fenrir", "aoede": "Aoede", "leda": "Leda"}
        normalized_voice = valid_voices.get(str(adapter._voice).lower().strip(), adapter._voice or "Charon")

        cfg: Dict[str, Any] = {
            "response_modalities": ["AUDIO"],
            "speech_config": {
                "voice_config": {
                    "prebuilt_voice_config": {
                        "voice_name": normalized_voice
                    }
                }
            }
        }
        if "thinking" in adapter._model.lower():
            cfg["thinking_config"] = {"thinking_level": adapter._thinking_level}

        emitter_initialized = False
        prebuffer = bytearray()
        PREBUFFER_THRESHOLD = 2400  # 50ms smooth start at 24kHz 16-bit mono PCM
        t_live_tts0 = time.perf_counter()
        total_pcm_bytes = 0
        raw_usage_meta = None
        req_id = utils.shortuuid()

        try:
            async with adapter._client.aio.live.connect(model=adapter._model, config=cfg) as session:
                await session.send_client_content(
                    turns=[{"role": "user", "parts": [{"text": raw_text}]}],
                    turn_complete=True
                )
                async for response in session.receive():
                    if getattr(response, "usage_metadata", None):
                        raw_usage_meta = response.usage_metadata
                    sc = response.server_content
                    if sc and sc.model_turn:
                        for part in sc.model_turn.parts:
                            inline_data = getattr(part, "inline_data", None)
                            if inline_data and inline_data.data:
                                pcm_chunk = inline_data.data
                                total_pcm_bytes += len(pcm_chunk)
                                if not emitter_initialized:
                                    prebuffer.extend(pcm_chunk)
                                    if len(prebuffer) >= PREBUFFER_THRESHOLD:
                                        output_emitter.initialize(
                                            request_id=req_id,
                                            sample_rate=24000,
                                            num_channels=1,
                                            mime_type="audio/pcm",
                                        )
                                        output_emitter.push(bytes(prebuffer))
                                        emitter_initialized = True
                                        prebuffer.clear()
                                else:
                                    output_emitter.push(pcm_chunk)
                    if sc and sc.turn_complete:
                        break

            # If audio arrived but was smaller than threshold, push remaining buffer
            if not emitter_initialized and prebuffer:
                output_emitter.initialize(
                    request_id=req_id,
                    sample_rate=24000,
                    num_channels=1,
                    mime_type="audio/pcm",
                )
                output_emitter.push(bytes(prebuffer))
                emitter_initialized = True
                prebuffer.clear()

            if emitter_initialized:
                output_emitter.flush()

            audio_dur = total_pcm_bytes / (24000.0 * 2.0) if total_pcm_bytes > 0 else 0.0
            usage = extract_gemini_usage(raw_usage_meta)
            record_usage_background(
                request_id=req_id,
                session_id=adapter.session_id or "livekit-live-session",
                user_id=getattr(adapter, "user_id", None),
                channel="voice_modular",
                capability="tts",
                operation="tts_synthesize",
                provider="gemini",
                model_id=adapter._model,
                input_tokens=usage["input_tokens"],
                output_tokens=usage["output_tokens"],
                cached_tokens=usage.get("cached_tokens", 0),
                thinking_tokens=usage.get("thinking_tokens", 0),
                audio_input_tokens=usage["audio_input_tokens"],
                audio_output_tokens=usage["audio_output_tokens"],
                audio_duration_seconds=audio_dur,
                character_count=len(raw_text),
                usage_source="provider_exact" if usage["has_usage"] else "estimated",
                latency_ms=(time.perf_counter() - t_live_tts0) * 1000,
                status="success",
                metadata_json=usage.get("raw_metadata", {}),
            )
        except Exception as e:
            logger.warning(f"Gemini Live WebSocket streaming failed ({e}), falling back to Gemini Flash-Lite TTS.")
            try:
                fallback_adapter = GeminiTTSAdapter(
                    model="gemini-3.8-flash-lite-tts",
                    voice=adapter._voice if adapter._voice in ("Puck", "Charon", "Kore", "Fenrir", "Aoede", "Leda") else "Charon",
                    api_key=adapter._api_key,
                    session_id=adapter.session_id
                )
                fallback_stream = fallback_adapter.synthesize(raw_text)
                await fallback_stream._run(output_emitter)
            except Exception as fe:
                logger.error(f"Fallback Gemini Flash-Lite TTS also failed: {fe}")


def create_stt_adapter(vad=None, prompt: Optional[str] = None) -> stt.STT:
    """Creates a replaceable STT adapter conforming to LiveKit's stt.STT interface.

    Returns Google Gemini 3.5 Transcribe Live when configured, otherwise falls back
    to OpenAI-compatible Whisper with StreamAdapter.
    """
    provider = settings.effective_stt_provider

    if provider == "gemini" and _GEMINI_STT_AVAILABLE and settings.GEMINI_API_KEY:
        logger.info(
            f"Instantiating Gemini 3.5 Transcribe Live STT (model={settings.GEMINI_STT_MODEL}, automatic language detection)"
        )
        return GeminiSTT(
            model=settings.GEMINI_STT_MODEL or "gemini-3.5-transcribe-live",
            language=None,
            language_codes=[],  # Automatic multilingual detection across EN, HI, AR
            api_key=settings.GEMINI_API_KEY,
            http_options={"api_version": "v1alpha"},
        )

    logger.info(
        f"Falling back to OpenAI-compatible STT (model={settings.effective_stt_model}, base_url={settings.effective_stt_base_url})"
    )
    base_stt = openai.STT(
        model=settings.effective_stt_model,
        base_url=settings.effective_stt_base_url,
        api_key=settings.effective_stt_api_key,
        prompt=prompt or "Haanji, boliye. Main aapki kya madad kar sakta hoon?",
        use_realtime=False,
        language="",
        detect_language=True,
    )
    if vad is not None:
        return stt.StreamAdapter(stt=base_stt, vad=vad)
    return base_stt


def create_tts_adapter(voice: Optional[str] = None, session_id: Optional[str] = None) -> tts.TTS:
    """Creates a replaceable TTS adapter conforming to LiveKit's tts.TTS interface.

    Note: VOICE_MODE=gemini_live bypasses TTS adapters completely via RealtimeModel.
    Standard mode uses Google Gemini 3.8 Flash-Lite TTS or OpenAI/ElevenLabs compatible TTS.
    """
    provider = settings.effective_tts_provider

    if provider == "gemini" and _GENAI_AVAILABLE and settings.GEMINI_API_KEY:
        chosen_voice = voice or settings.get_tts_voice("en")
        tts_model = settings.GEMINI_TTS_MODEL or "gemini-3.8-flash-lite-tts"
        if "live" in str(tts_model).lower():
            tts_model = "gemini-3.8-flash-lite-tts"
        logger.info(
            f"Instantiating Gemini 3.8 Flash-Lite TTS (model={tts_model}, voice={chosen_voice})"
        )
        return GeminiTTSAdapter(
            model=tts_model,
            voice=chosen_voice,
            api_key=settings.GEMINI_API_KEY,
            session_id=session_id,
        )

    chosen_voice = voice or settings.get_tts_voice("en")
    logger.info(
        f"Falling back to OpenAI-compatible TTS (model={settings.effective_tts_model}, voice={chosen_voice})"
    )
    def _map_openrouter_voice(v: str) -> str:
        if v.lower() in ("rachel", "21m00tcm4tlvdq8ikwam"):
            return "21m00Tcm4TlvDq8ikWAM"
        return v

    upstream_voice = chosen_voice
    if provider == "openrouter":
        upstream_voice = _map_openrouter_voice(chosen_voice)

    adapter = openai.TTS(
        model=settings.effective_tts_model,
        base_url=settings.effective_tts_base_url,
        api_key=settings.effective_tts_api_key,
        voice=upstream_voice,
        streaming_supported=False,
    )
    setattr(adapter, "session_id", session_id)
    def _update_voice(v: str) -> None:
        target_v = _map_openrouter_voice(v) if settings.effective_tts_provider == "openrouter" else v
        logger.info(f"[openai.TTS] Dynamic voice update: '{getattr(adapter._opts, 'voice', '')}' -> '{target_v}'")
        adapter.update_options(voice=target_v)
    setattr(adapter, "update_voice", _update_voice)
    return adapter


def build_gemini_live_instructions() -> str:
    """Builds the systemInstruction string for Gemini Live RealtimeModel.

    Wires GEMINI_LIVE_SYSTEM_INSTRUCTION from .env/settings alongside agent
    identity and strict spoken-voice / tool-routing rules.
    """
    agent_name = (getattr(settings, "AGENT_NAME", None) or "VoiceRag Assistant").strip()
    custom_live = (getattr(settings, "GEMINI_LIVE_SYSTEM_INSTRUCTION", None) or "").strip()
    base_persona = (
        custom_live
        or (
            getattr(settings, "get_agent_persona_prompt", lambda: "")()
            if hasattr(settings, "get_agent_persona_prompt")
            else ""
        )
        or f"You are {agent_name}, a warm, upbeat, conversational AI voice assistant."
    )

    rules = (
        f"Your name is {agent_name}. {base_persona}\n\n"
        "CONVERSATIONAL VOICE & TOOL ROUTING RULES:\n"
        "1. PROPORTIONAL VOICE LENGTH (Match answer length to the question):\n"
        "   - Social / greetings / small talk: 1 to 2 short sentences (8 to 20 words).\n"
        "   - Direct fact / SLA number / single rule: 1 to 2 natural sentences (15 to 35 words). State the exact number or rule first, followed immediately by any critical exception or clock rule stated in the retrieved text.\n"
        "   - Scenarios, forms, or process questions: 2 to 3 natural spoken sentences (25 to 55 words). Clearly name what it is, WHO sends or triggers it (always name the exact sender role from the document, such as 'sent by the PRC Coordinator', rather than saying 'you send it'), the SLA timeframe (if stated), whether the request remains active or declined, and all listed bases or conditions; do NOT over-compress into a vague stub.\n"
        "   - Ceiling: Stay under ~65 words unless the user asks for a full step-by-step walkthrough. Never read markdown symbols, bullet syntax, URLs, citation brackets, or stage directions aloud.\n"
        "2. SPECIFIC-OVER-GENERAL & MANDATORY EXCEPTIONS RULE:\n"
        "   - When retrieved chunks contain both a general scale (such as a general Content Services Word Count scale) and a specific service-reference entry (such as Translation Arabic-English), ALWAYS use the specific service-reference table—never substitute the general scale.\n"
        "   - Check ALL retrieved chunks (including overview tables with a 'Sent By' column and detailed template subsections) for exceptions, exclusions, exact sender/owner roles (such as 'PRC Coordinator'), active-vs-declined status, all listed bases (such as capacity, work in progress, and quality), and SLA clock start conditions (e.g., 'does not apply to URGENT requests', 'SLA starts once all details, creatives, links, and approvals are finalized'), and explicitly include them in the spoken answer.\n"
        "   - Treat user terms like 'emergency' as matching policy entries labeled 'URGENT' when the retrieved priority table covers emergency scenarios under URGENT.\n"
        "3. Handle greetings, small talk, jokes, follow-ups, clarifications, and general conversational "
        "banter directly in your own voice without calling any tool.\n"
        "4. Call search_knowledge_base ONLY when the user asks about company policies, internal documents, "
        "SLAs, forms, email templates, procedures, requirements, deadlines, fees, or specific facts stored in the knowledge base.\n"
        "5. If you trigger search_knowledge_base, give a brief natural acknowledgement (like "
        "\"Let me check that for you\") rather than going silent while retrieval runs.\n"
        "6. STRICT LANGUAGE & NOISE GUARDRAIL: Respond ONLY in English, Arabic, or Hinglish (Hindi/Urdu) "
        "matching the user's clear spoken language. NEVER switch to Spanish or any other unrequested language "
        "on short, unclear, or ambiguous sounds. If the user switches to English, reply immediately in English.\n"
        "7. If an input sounds like background noise, a breath, or an isolated single syllable/letter "
        "(e.g. 'B', 'E', 'uh'), ignore it or stay in the current conversation language rather than aborting context.\n"
        "8. When answering from search_knowledge_base, stay grounded in the returned facts and admit honestly "
        "if the documents do not cover that detail."
    )
    return rules


def create_realtime_model(
    voice: Optional[str] = None,
    instructions: Optional[str] = None,
):
    """Creates a persistent native Gemini Live RealtimeModel for VOICE_MODE=gemini_live.

    Enforces protocol guardrails:
    - Defaults to gemini-3.8-live for sub-second voice-to-voice turn taking.
    - Omits thinking_config for gemini-3.8-live (passing thinking_level causes 1007).
    - Requires valid thinking_level (LOW|MEDIUM|HIGH) for gemini-3.8-live-extended-thinking.
    - Never passes deprecated enable_affective_dialog or proactive_audio=False.
    - Enables tool_behavior=NON_BLOCKING and calibrated low-false-trigger VAD turn detection.
    """
    if not _GEMINI_REALTIME_AVAILABLE or not _GENAI_AVAILABLE:
        raise RuntimeError("livekit-plugins-google realtime or google-genai is not installed.")
    if not settings.GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is required for Gemini Live RealtimeModel.")

    live_model = (getattr(settings, "GEMINI_LIVE_MODEL", None) or "gemini-3.8-live").strip()
    valid_voices = {
        "charon": "Charon",
        "puck": "Puck",
        "kore": "Kore",
        "fenrir": "Fenrir",
        "aoede": "Aoede",
        "leda": "Leda",
    }
    raw_voice = (voice or getattr(settings, "GEMINI_LIVE_VOICE", None) or "Charon").strip()
    normalized_voice = valid_voices.get(raw_voice.lower(), "Charon")

    is_extended_thinking = "thinking" in live_model.lower()
    thinking_cfg = NOT_GIVEN
    thinking_level_log = "none"
    if is_extended_thinking:
        raw_lvl = str(getattr(settings, "GEMINI_LIVE_THINKING_LEVEL", None) or "LOW").upper().strip()
        validated_lvl = raw_lvl if raw_lvl in ("LOW", "MEDIUM", "HIGH") else "LOW"
        thinking_cfg = genai_types.ThinkingConfig(thinking_level=validated_lvl)
        thinking_level_log = validated_lvl

    realtime_input_cfg = genai_types.RealtimeInputConfig(
        automatic_activity_detection=genai_types.AutomaticActivityDetection(
            silence_duration_ms=700,
            prefix_padding_ms=300,
            start_of_speech_sensitivity=genai_types.StartSensitivity.START_SENSITIVITY_LOW,
            end_of_speech_sensitivity=genai_types.EndSensitivity.END_SENSITIVITY_LOW,
        )
    )

    resolved_instructions = (instructions or build_gemini_live_instructions()).strip()

    logger.info(
        f"[GeminiLive] Instantiating RealtimeModel (model={live_model}, voice={normalized_voice}, "
        f"thinking_level={thinking_level_log}, tool_behavior=NON_BLOCKING, api_version=v1alpha)"
    )

    return google_realtime.RealtimeModel(
        model=live_model,
        api_key=settings.GEMINI_API_KEY,
        voice=normalized_voice,
        instructions=resolved_instructions,
        modalities=[genai_types.Modality.AUDIO],
        api_version="v1alpha",
        tool_behavior=genai_types.Behavior.NON_BLOCKING,
        realtime_input_config=realtime_input_cfg,
        thinking_config=thinking_cfg,
    )
