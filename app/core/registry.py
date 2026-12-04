"""Centralized Provider & Capability Registry for VoiceRag.

Defines supported operational providers, capability metadata, models,
dimensions, streaming flags, voices, and authentication mappings.
"""

from enum import Enum
from typing import Dict, List, Optional, Any
from pydantic import BaseModel, Field


class CapabilityType(str, Enum):
    LLM = "llm"
    STT = "stt"
    TTS = "tts"
    EMBEDDING = "embedding"


class VoicePersona(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    gender: Optional[str] = None
    language: Optional[str] = None
    provider: Optional[str] = None


class ModelSpec(BaseModel):
    id: str
    name: str
    capability: CapabilityType
    context_window: Optional[int] = None
    supports_streaming: bool = True
    dimensions: Optional[int] = None  # Specifically for embedding models (e.g. 384, 768, 1536)
    supported_languages: List[str] = Field(default_factory=lambda: ["en", "hi", "ar"])
    supported_voices: List[str] = Field(default_factory=list)
    recommended_tier: Optional[str] = None  # "primary", "fast", "default"
    description: Optional[str] = None


class CapabilitySpec(BaseModel):
    supported: bool = True
    discovery_mode: str = "curated_catalog"  # "dynamic_api" | "curated_catalog" | "offline_local"
    default_model: str
    models: List[ModelSpec] = Field(default_factory=list)
    supports_streaming: bool = True
    dimensions: Optional[int] = None
    default_voice: Optional[str] = None
    supported_voices: List[str] = Field(default_factory=list)
    voices: List[VoicePersona] = Field(default_factory=list)


class ProviderMetadata(BaseModel):
    id: str  # "gemini" | "openai" | "openrouter" | "cheaperinference" | "local"
    name: str
    capabilities: List[CapabilityType]
    auth_env: Optional[str] = None
    base_url_env: Optional[str] = None
    default_base_url: Optional[str] = None
    requires_key: bool = True
    specs: Dict[CapabilityType, CapabilitySpec] = Field(default_factory=dict)


class ProviderRegistry:
    """Central operational registry for all supported AI providers."""

    def __init__(self):
        self._providers: Dict[str, ProviderMetadata] = {}
        self._init_defaults()

    def _init_defaults(self):
        # 1. Google Gemini
        self.register(
            ProviderMetadata(
                id="gemini",
                name="Google Gemini",
                capabilities=[
                    CapabilityType.LLM,
                    CapabilityType.STT,
                    CapabilityType.TTS,
                    CapabilityType.EMBEDDING,
                ],
                auth_env="GEMINI_API_KEY",
                default_base_url="https://generativelanguage.googleapis.com",
                requires_key=True,
                specs={
                    CapabilityType.LLM: CapabilitySpec(
                        supported=True,
                        discovery_mode="dynamic_api",
                        default_model="gemini-3.1-flash-lite",
                        models=[
                            ModelSpec(id="gemini-3.1-flash-lite", name="Gemini 3.1 Flash-Lite (Primary Recommended)", capability=CapabilityType.LLM, context_window=1048576, supports_streaming=True, recommended_tier="primary"),
                            ModelSpec(id="gemini-3.6-flash", name="Gemini 3.6 Flash", capability=CapabilityType.LLM, context_window=1048576, supports_streaming=True, recommended_tier="fast"),
                            ModelSpec(id="gemini-3.7-flash", name="Gemini 3.7 Flash", capability=CapabilityType.LLM, context_window=1048576, supports_streaming=True, recommended_tier="fast"),
                            ModelSpec(id="gemini-3.8-flash", name="Gemini 3.8 Flash", capability=CapabilityType.LLM, context_window=1048576, supports_streaming=True, recommended_tier="fast"),
                            ModelSpec(id="gemini-3.5-flash", name="Gemini 3.5 Flash", capability=CapabilityType.LLM, context_window=1048576, supports_streaming=True, recommended_tier="fast"),
                            ModelSpec(id="gemini-3.5-flash-lite", name="Gemini 3.5 Flash-Lite", capability=CapabilityType.LLM, context_window=1048576, supports_streaming=True, recommended_tier="fast"),
                            ModelSpec(id="gemini-3-flash", name="Gemini 3 Flash", capability=CapabilityType.LLM, context_window=1048576, supports_streaming=True, recommended_tier="fast"),
                            ModelSpec(id="gemini-3.1-pro-preview", name="Gemini 3.1 Pro Preview", capability=CapabilityType.LLM, context_window=2097152, supports_streaming=True),
                            ModelSpec(id="gemini-2.5-flash", name="Gemini 2.5 Flash", capability=CapabilityType.LLM, context_window=1048576, supports_streaming=True, recommended_tier="fast"),
                            ModelSpec(id="gemini-2.5-flash-lite", name="Gemini 2.5 Flash-Lite", capability=CapabilityType.LLM, context_window=1048576, supports_streaming=True),
                            ModelSpec(id="gemini-2.5-pro", name="Gemini 2.5 Pro", capability=CapabilityType.LLM, context_window=2097152, supports_streaming=True),
                            ModelSpec(id="gemini-4-argon", name="Gemini 4 Argon", capability=CapabilityType.LLM, context_window=2097152, supports_streaming=True),
                            ModelSpec(id="gemini-4-carbon", name="Gemini 4 Carbon", capability=CapabilityType.LLM, context_window=2097152, supports_streaming=True),
                            ModelSpec(id="gemini-4-hydrogen", name="Gemini 4 Hydrogen", capability=CapabilityType.LLM, context_window=2097152, supports_streaming=True),
                            ModelSpec(id="gemini-4-neon", name="Gemini 4 Neon", capability=CapabilityType.LLM, context_window=2097152, supports_streaming=True),
                            ModelSpec(id="gemini-omni-1.2-flash", name="Gemini Omni 1.2 Flash", capability=CapabilityType.LLM, context_window=1048576, supports_streaming=True),
                            ModelSpec(id="gemini-omni-flash-preview", name="Gemini Omni Flash Preview", capability=CapabilityType.LLM, context_window=1048576, supports_streaming=True),
                            ModelSpec(id="gemma-4-26b-a4b-it", name="Gemma 4 26B A4B IT", capability=CapabilityType.LLM, context_window=131072, supports_streaming=True),
                            ModelSpec(id="gemma-4-31b-it", name="Gemma 4 31B IT", capability=CapabilityType.LLM, context_window=131072, supports_streaming=True),
                            ModelSpec(id="gemma-3-27b-it", name="Gemma 3 27B IT", capability=CapabilityType.LLM, context_window=131072, supports_streaming=True),
                            ModelSpec(id="gemma-3-12b-it", name="Gemma 3 12B IT", capability=CapabilityType.LLM, context_window=131072, supports_streaming=True),
                            ModelSpec(id="gemma-3-4b-it", name="Gemma 3 4B IT", capability=CapabilityType.LLM, context_window=131072, supports_streaming=True),
                            ModelSpec(id="gemini-2.5-flash-batch", name="Gemini 2.5 Flash Batch", capability=CapabilityType.LLM, context_window=1048576, supports_streaming=False),
                            ModelSpec(id="gemini-2.5-flash-lite-batch", name="Gemini 2.5 Flash-Lite Batch", capability=CapabilityType.LLM, context_window=1048576, supports_streaming=False),
                            ModelSpec(id="gemini-2.5-pro-batch", name="Gemini 2.5 Pro Batch", capability=CapabilityType.LLM, context_window=2097152, supports_streaming=False),
                            ModelSpec(id="gemini-3-flash-batch", name="Gemini 3 Flash Batch", capability=CapabilityType.LLM, context_window=1048576, supports_streaming=False),
                            ModelSpec(id="gemini-3.1-flash-lite-batch", name="Gemini 3.1 Flash-Lite Batch", capability=CapabilityType.LLM, context_window=1048576, supports_streaming=False),
                            ModelSpec(id="gemini-3.1-pro-preview-batch", name="Gemini 3.1 Pro Preview Batch", capability=CapabilityType.LLM, context_window=2097152, supports_streaming=False),
                            ModelSpec(id="gemini-3.5-flash-lite-batch", name="Gemini 3.5 Flash-Lite Batch", capability=CapabilityType.LLM, context_window=1048576, supports_streaming=False),
                            ModelSpec(id="gemini-3.6-flash-batch", name="Gemini 3.6 Flash Batch", capability=CapabilityType.LLM, context_window=1048576, supports_streaming=False),
                        ],
                    ),
                    CapabilityType.STT: CapabilitySpec(
                        supported=True,
                        discovery_mode="curated_catalog",
                        default_model="gemini-3.5-transcribe-live",
                        models=[
                            ModelSpec(
                                id="gemini-3.5-transcribe-live",
                                name="Gemini 3.5 Live Transcribe (Native Multilingual)",
                                capability=CapabilityType.STT,
                                supports_streaming=True,
                                supported_languages=["en", "hi", "ar"],
                            )
                        ],
                    ),
                    CapabilityType.TTS: CapabilitySpec(
                        supported=True,
                        discovery_mode="dynamic_api",
                        default_model="gemini-3.8-flash-lite-tts",
                        default_voice="Kore",
                        supported_voices=["Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon"],
                        voices=[
                            VoicePersona(
                                id="Kore",
                                name="Kore (Warm, Professional)",
                                description="Warm, professional tone, ideal for customer support and guidance",
                                gender="female",
                                language="multilingual",
                                provider="gemini",
                            ),
                            VoicePersona(
                                id="Puck",
                                name="Puck (Energetic, Clear)",
                                description="Energetic, youthful, clear tone",
                                gender="male",
                                language="multilingual",
                                provider="gemini",
                            ),
                            VoicePersona(
                                id="Leda",
                                name="Leda (Calm, Reassuring)",
                                description="Calm, reassuring, soft spoken",
                                gender="female",
                                language="multilingual",
                                provider="gemini",
                            ),
                            VoicePersona(
                                id="Fenrir",
                                name="Fenrir (Deep, Authoritative)",
                                description="Deep, authoritative, confident tone",
                                gender="male",
                                language="multilingual",
                                provider="gemini",
                            ),
                            VoicePersona(
                                id="Aoede",
                                name="Aoede (Narrative, Articulate)",
                                description="Narrative, articulate, expressive tone",
                                gender="female",
                                language="multilingual",
                                provider="gemini",
                            ),
                            VoicePersona(
                                id="Charon",
                                name="Charon (Authoritative, Grounded)",
                                description="Deep, grounded, authoritative masculine voice",
                                gender="male",
                                language="multilingual",
                                provider="gemini",
                            ),
                        ],
                        models=[
                            ModelSpec(
                                id="gemini-3.8-flash-lite-tts",
                                name="Gemini 3.8 Flash-Lite TTS (Default)",
                                capability=CapabilityType.TTS,
                                supports_streaming=True,
                                supported_languages=["en", "hi", "ar"],
                                supported_voices=["Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon"],
                            ),
                            ModelSpec(
                                id="gemini-3.8-flash-tts",
                                name="Gemini 3.8 Flash TTS (High Fidelity)",
                                capability=CapabilityType.TTS,
                                supports_streaming=True,
                                supported_languages=["en", "hi", "ar"],
                                supported_voices=["Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon"],
                            ),
                            ModelSpec(
                                id="gemini-2.5-flash-preview-tts",
                                name="Gemini 2.5 Flash Preview TTS",
                                capability=CapabilityType.TTS,
                                supports_streaming=True,
                                supported_languages=["en", "hi", "ar"],
                                supported_voices=["Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon"],
                            ),
                            ModelSpec(
                                id="gemini-2.5-pro-preview-tts",
                                name="Gemini 2.5 Pro Preview TTS (High Fidelity)",
                                capability=CapabilityType.TTS,
                                supports_streaming=True,
                                supported_languages=["en", "hi", "ar"],
                                supported_voices=["Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon"],
                            ),
                        ],
                    ),
                    CapabilityType.EMBEDDING: CapabilitySpec(
                        supported=True,
                        discovery_mode="curated_catalog",
                        default_model="text-embedding-004",
                        dimensions=768,
                        models=[
                            ModelSpec(
                                id="text-embedding-004",
                                name="Gemini Text Embedding 004 (768d)",
                                capability=CapabilityType.EMBEDDING,
                                dimensions=768,
                            )
                        ],
                    ),
                },
            )
        )

        # 2. OpenAI
        self.register(
            ProviderMetadata(
                id="openai",
                name="OpenAI",
                capabilities=[
                    CapabilityType.LLM,
                    CapabilityType.STT,
                    CapabilityType.TTS,
                    CapabilityType.EMBEDDING,
                ],
                auth_env="OPENAI_API_KEY",
                base_url_env="OPENAI_BASE_URL",
                default_base_url="https://api.openai.com/v1",
                requires_key=True,
                specs={
                    CapabilityType.LLM: CapabilitySpec(
                        supported=True,
                        discovery_mode="dynamic_api",
                        default_model="gpt-4o-mini",
                        models=[
                            ModelSpec(
                                id="gpt-4o-mini",
                                name="GPT-4o Mini",
                                capability=CapabilityType.LLM,
                                context_window=128000,
                                supports_streaming=True,
                                recommended_tier="primary",
                            ),
                            ModelSpec(
                                id="gpt-4o",
                                name="GPT-4o Omnimodel",
                                capability=CapabilityType.LLM,
                                context_window=128000,
                                supports_streaming=True,
                            ),
                            ModelSpec(
                                id="gpt-4-turbo",
                                name="GPT-4 Turbo",
                                capability=CapabilityType.LLM,
                                context_window=128000,
                                supports_streaming=True,
                            ),
                        ],
                    ),
                    CapabilityType.STT: CapabilitySpec(
                        supported=True,
                        discovery_mode="curated_catalog",
                        default_model="whisper-1",
                        models=[
                            ModelSpec(
                                id="whisper-1",
                                name="Whisper v2 Cloud",
                                capability=CapabilityType.STT,
                                supports_streaming=True,
                                supported_languages=["en", "hi", "ar", "es", "fr", "de"],
                            )
                        ],
                    ),
                    CapabilityType.TTS: CapabilitySpec(
                        supported=True,
                        discovery_mode="curated_catalog",
                        default_model="tts-1",
                        default_voice="alloy",
                        supported_voices=["alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"],
                        voices=[
                            VoicePersona(
                                id="alloy",
                                name="Alloy (Neutral)",
                                description="Balanced, versatile neutral voice",
                                gender="neutral",
                                language="en",
                                provider="openai",
                            ),
                            VoicePersona(
                                id="echo",
                                name="Echo (Warm, Conversational)",
                                description="Warm, rounded conversational male voice",
                                gender="male",
                                language="en",
                                provider="openai",
                            ),
                            VoicePersona(
                                id="fable",
                                name="Fable (British, Expressive)",
                                description="Expressive, slightly British accented voice",
                                gender="neutral",
                                language="en",
                                provider="openai",
                            ),
                            VoicePersona(
                                id="onyx",
                                name="Onyx (Deep, Authoritative)",
                                description="Deep, commanding, authoritative male voice",
                                gender="male",
                                language="en",
                                provider="openai",
                            ),
                            VoicePersona(
                                id="nova",
                                name="Nova (Warm, Friendly)",
                                description="Energetic, warm, friendly female voice",
                                gender="female",
                                language="en",
                                provider="openai",
                            ),
                            VoicePersona(
                                id="shimmer",
                                name="Shimmer (Clear, Expressive)",
                                description="Clear, emotive, melodic female voice",
                                gender="female",
                                language="en",
                                provider="openai",
                            ),
                            VoicePersona(
                                id="ash",
                                name="Ash (Casual, Direct)",
                                description="Casual, soft, straightforward voice",
                                gender="male",
                                language="en",
                                provider="openai",
                            ),
                            VoicePersona(
                                id="sage",
                                name="Sage (Calm, Thoughtful)",
                                description="Calm, mindful, soothing voice",
                                gender="female",
                                language="en",
                                provider="openai",
                            ),
                            VoicePersona(
                                id="coral",
                                name="Coral (Energetic, Bright)",
                                description="Bright, energetic, cheerful voice",
                                gender="female",
                                language="en",
                                provider="openai",
                            ),
                        ],
                        models=[
                            ModelSpec(
                                id="tts-1",
                                name="OpenAI TTS-1 (Standard)",
                                capability=CapabilityType.TTS,
                                supports_streaming=True,
                                supported_voices=["alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"],
                            ),
                            ModelSpec(
                                id="tts-1-hd",
                                name="OpenAI TTS-1 HD",
                                capability=CapabilityType.TTS,
                                supports_streaming=True,
                                supported_voices=["alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"],
                            ),
                            ModelSpec(
                                id="gpt-4o-mini-tts",
                                name="OpenAI GPT-4o Mini TTS",
                                capability=CapabilityType.TTS,
                                supports_streaming=True,
                                supported_voices=["alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"],
                            ),
                        ],
                    ),
                    CapabilityType.EMBEDDING: CapabilitySpec(
                        supported=True,
                        discovery_mode="curated_catalog",
                        default_model="text-embedding-3-small",
                        dimensions=1536,
                        models=[
                            ModelSpec(
                                id="text-embedding-3-small",
                                name="OpenAI text-embedding-3-small (1536d)",
                                capability=CapabilityType.EMBEDDING,
                                dimensions=1536,
                            ),
                            ModelSpec(
                                id="text-embedding-3-large",
                                name="OpenAI text-embedding-3-large (3072d)",
                                capability=CapabilityType.EMBEDDING,
                                dimensions=3072,
                            ),
                            ModelSpec(
                                id="text-embedding-ada-002",
                                name="OpenAI Ada 002 (Legacy 1536d)",
                                capability=CapabilityType.EMBEDDING,
                                dimensions=1536,
                            ),
                        ],
                    ),
                },
            )
        )

        # 3. OpenRouter
        self.register(
            ProviderMetadata(
                id="openrouter",
                name="OpenRouter",
                capabilities=[
                    CapabilityType.LLM,
                    CapabilityType.STT,
                    CapabilityType.TTS,
                ],
                auth_env="OPENROUTER_API_KEY",
                base_url_env="OPENROUTER_BASE_URL",
                default_base_url="https://openrouter.ai/api/v1",
                requires_key=True,
                specs={
                    CapabilityType.LLM: CapabilitySpec(
                        supported=True,
                        discovery_mode="dynamic_api",
                        default_model="meta-llama/llama-3.1-8b-instruct",
                        models=[
                            ModelSpec(
                                id="meta-llama/llama-3.1-8b-instruct",
                                name="Llama 3.1 8B Instruct",
                                capability=CapabilityType.LLM,
                                context_window=131072,
                                supports_streaming=True,
                                recommended_tier="primary",
                            ),
                            ModelSpec(
                                id="openai/gpt-4o-mini",
                                name="GPT-4o Mini (via OpenRouter)",
                                capability=CapabilityType.LLM,
                                context_window=128000,
                                supports_streaming=True,
                            ),
                            ModelSpec(
                                id="anthropic/claude-3.5-haiku",
                                name="Claude 3.5 Haiku",
                                capability=CapabilityType.LLM,
                                context_window=200000,
                                supports_streaming=True,
                            ),
                        ],
                    ),
                    CapabilityType.STT: CapabilitySpec(
                        supported=True,
                        discovery_mode="curated_catalog",
                        default_model="openai/gpt-4o-mini-transcribe",
                        models=[
                            ModelSpec(
                                id="openai/gpt-4o-mini-transcribe",
                                name="GPT-4o Mini Transcribe",
                                capability=CapabilityType.STT,
                                supports_streaming=True,
                            ),
                            ModelSpec(
                                id="openai/whisper-large-v3-turbo",
                                name="Whisper Large v3 Turbo",
                                capability=CapabilityType.STT,
                                supports_streaming=True,
                            ),
                        ],
                    ),
                    CapabilityType.TTS: CapabilitySpec(
                        supported=True,
                        discovery_mode="dynamic_api",
                        default_model="elevenlabs/eleven-v4-turbo",
                        default_voice="george",
                        supported_voices=["george", "rachel", "alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"],
                        voices=[
                            VoicePersona(
                                id="george",
                                name="George (Warm, British)",
                                description="Warm, articulate British voice (ElevenLabs via OpenRouter)",
                                gender="male",
                                language="en",
                                provider="openrouter",
                            ),
                            VoicePersona(
                                id="rachel",
                                name="Rachel (Calm, Professional)",
                                description="Calm, natural American voice (ElevenLabs via OpenRouter)",
                                gender="female",
                                language="en",
                                provider="openrouter",
                            ),
                            VoicePersona(
                                id="alloy",
                                name="Alloy (Neutral)",
                                description="Balanced, neutral tone (OpenAI via OpenRouter)",
                                gender="neutral",
                                language="en",
                                provider="openrouter",
                            ),
                            VoicePersona(
                                id="echo",
                                name="Echo (Warm, Conversational)",
                                description="Warm, conversational tone (OpenAI via OpenRouter)",
                                gender="male",
                                language="en",
                                provider="openrouter",
                            ),
                            VoicePersona(
                                id="fable",
                                name="Fable (British, Expressive)",
                                description="British accent, expressive tone (OpenAI via OpenRouter)",
                                gender="neutral",
                                language="en",
                                provider="openrouter",
                            ),
                            VoicePersona(
                                id="onyx",
                                name="Onyx (Deep, Authoritative)",
                                description="Deep, authoritative tone (OpenAI via OpenRouter)",
                                gender="male",
                                language="en",
                                provider="openrouter",
                            ),
                            VoicePersona(
                                id="nova",
                                name="Nova (Warm, Friendly)",
                                description="Warm, friendly tone (OpenAI via OpenRouter)",
                                gender="female",
                                language="en",
                                provider="openrouter",
                            ),
                            VoicePersona(
                                id="shimmer",
                                name="Shimmer (Clear, Expressive)",
                                description="Clear, expressive tone (OpenAI via OpenRouter)",
                                gender="female",
                                language="en",
                                provider="openrouter",
                            ),
                            VoicePersona(
                                id="ash",
                                name="Ash (Casual, Direct)",
                                description="Casual, soft, straightforward voice (OpenAI via OpenRouter)",
                                gender="male",
                                language="en",
                                provider="openrouter",
                            ),
                            VoicePersona(
                                id="sage",
                                name="Sage (Calm, Thoughtful)",
                                description="Calm, mindful voice (OpenAI via OpenRouter)",
                                gender="female",
                                language="en",
                                provider="openrouter",
                            ),
                            VoicePersona(
                                id="coral",
                                name="Coral (Energetic, Bright)",
                                description="Bright, cheerful voice (OpenAI via OpenRouter)",
                                gender="female",
                                language="en",
                                provider="openrouter",
                            ),
                        ],
                        models=[
                            ModelSpec(
                                id="elevenlabs/eleven-v4-turbo",
                                name="ElevenLabs v4 Turbo (via OpenRouter)",
                                capability=CapabilityType.TTS,
                                supports_streaming=True,
                                supported_voices=["george", "rachel"],
                            ),
                            ModelSpec(
                                id="elevenlabs/eleven-multilingual-v2",
                                name="ElevenLabs Multilingual v2 (via OpenRouter)",
                                capability=CapabilityType.TTS,
                                supports_streaming=True,
                                supported_voices=["george", "rachel"],
                            ),
                            ModelSpec(
                                id="openai/tts-1",
                                name="OpenAI TTS-1 (via OpenRouter)",
                                capability=CapabilityType.TTS,
                                supports_streaming=True,
                                supported_voices=["alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"],
                            ),
                            ModelSpec(
                                id="openai/tts-1-hd",
                                name="OpenAI TTS-1 HD (via OpenRouter)",
                                capability=CapabilityType.TTS,
                                supports_streaming=True,
                                supported_voices=["alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"],
                            ),
                        ],
                    ),
                },
            )
        )

        # 4. CheaperInference
        self.register(
            ProviderMetadata(
                id="cheaperinference",
                name="CheaperInference",
                capabilities=[
                    CapabilityType.LLM,
                    CapabilityType.STT,
                    CapabilityType.TTS,
                ],
                auth_env="CHEAPER_INFERENCE_API_KEY",
                base_url_env="CHEAPER_INFERENCE_BASE_URL",
                default_base_url="https://api.cheaperinference.com/v1",
                requires_key=True,
                specs={
                    CapabilityType.LLM: CapabilitySpec(
                        supported=True,
                        discovery_mode="dynamic_api",
                        default_model="gemini-3.1-flash-lite",
                        models=[
                            ModelSpec(
                                id="gemini-3.1-flash-lite",
                                name="Gemini 3.1 Flash Lite",
                                capability=CapabilityType.LLM,
                                context_window=1048576,
                                supports_streaming=True,
                                recommended_tier="primary",
                            ),
                            ModelSpec(
                                id="deepseek-v4-flash-0731",
                                name="DeepSeek V4 Flash 0731",
                                capability=CapabilityType.LLM,
                                context_window=64000,
                                supports_streaming=True,
                                recommended_tier="fast",
                            ),
                            ModelSpec(
                                id="gemini-3.5-flash",
                                name="Gemini 3.5 Flash",
                                capability=CapabilityType.LLM,
                                context_window=1048576,
                                supports_streaming=True,
                            ),
                            ModelSpec(
                                id="gemini-3-flash",
                                name="Gemini 3 Flash",
                                capability=CapabilityType.LLM,
                                context_window=1048576,
                                supports_streaming=True,
                            ),
                            ModelSpec(
                                id="gemini-2.5-flash",
                                name="Gemini 2.5 Flash",
                                capability=CapabilityType.LLM,
                                context_window=1048576,
                                supports_streaming=True,
                            ),
                            ModelSpec(
                                id="gpt-4o-mini",
                                name="GPT-4o Mini (CheaperInference)",
                                capability=CapabilityType.LLM,
                                context_window=128000,
                                supports_streaming=True,
                            ),
                        ],
                    ),
                    CapabilityType.STT: CapabilitySpec(
                        supported=True,
                        discovery_mode="curated_catalog",
                        default_model="whisper-1",
                        models=[
                            ModelSpec(
                                id="whisper-1",
                                name="Whisper-1 (CheaperInference)",
                                capability=CapabilityType.STT,
                                supports_streaming=True,
                            )
                        ],
                    ),
                    CapabilityType.TTS: CapabilitySpec(
                        supported=True,
                        discovery_mode="dynamic_api",
                        default_model="gemini-3.8-flash-lite-tts",
                        default_voice="Kore",
                        supported_voices=[
                            "Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon",
                            "alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"
                        ],
                        supports_streaming=False,  # CheaperInference non-streaming buffer patch
                        voices=[
                            VoicePersona(
                                id="Kore",
                                name="Kore (Warm, Professional)",
                                description="Warm, professional tone (Buffered Gemini)",
                                gender="female",
                                language="multilingual",
                                provider="cheaperinference",
                            ),
                            VoicePersona(
                                id="Puck",
                                name="Puck (Energetic, Clear)",
                                description="Energetic, youthful tone (Buffered Gemini)",
                                gender="male",
                                language="multilingual",
                                provider="cheaperinference",
                            ),
                            VoicePersona(
                                id="Leda",
                                name="Leda (Calm, Reassuring)",
                                description="Calm, reassuring tone (Buffered Gemini)",
                                gender="female",
                                language="multilingual",
                                provider="cheaperinference",
                            ),
                            VoicePersona(
                                id="Fenrir",
                                name="Fenrir (Deep, Authoritative)",
                                description="Deep, authoritative tone (Buffered Gemini)",
                                gender="male",
                                language="multilingual",
                                provider="cheaperinference",
                            ),
                            VoicePersona(
                                id="Aoede",
                                name="Aoede (Narrative, Articulate)",
                                description="Narrative, articulate tone (Buffered Gemini)",
                                gender="female",
                                language="multilingual",
                                provider="cheaperinference",
                            ),
                            VoicePersona(
                                id="Charon",
                                name="Charon (Authoritative, Grounded)",
                                description="Deep, grounded, authoritative masculine voice (Buffered Gemini)",
                                gender="male",
                                language="multilingual",
                                provider="cheaperinference",
                            ),
                            VoicePersona(
                                id="alloy",
                                name="Alloy (Neutral)",
                                description="Balanced, neutral tone (Buffered OpenAI)",
                                gender="neutral",
                                language="en",
                                provider="cheaperinference",
                            ),
                            VoicePersona(
                                id="echo",
                                name="Echo (Warm, Conversational)",
                                description="Warm, conversational tone (Buffered OpenAI)",
                                gender="male",
                                language="en",
                                provider="cheaperinference",
                            ),
                            VoicePersona(
                                id="fable",
                                name="Fable (British, Expressive)",
                                description="Expressive British tone (Buffered OpenAI)",
                                gender="neutral",
                                language="en",
                                provider="cheaperinference",
                            ),
                            VoicePersona(
                                id="onyx",
                                name="Onyx (Deep, Authoritative)",
                                description="Deep, authoritative tone (Buffered OpenAI)",
                                gender="male",
                                language="en",
                                provider="cheaperinference",
                            ),
                            VoicePersona(
                                id="nova",
                                name="Nova (Warm, Friendly)",
                                description="Warm, friendly tone (Buffered OpenAI)",
                                gender="female",
                                language="en",
                                provider="cheaperinference",
                            ),
                            VoicePersona(
                                id="shimmer",
                                name="Shimmer (Clear, Expressive)",
                                description="Clear, emotive tone (Buffered OpenAI)",
                                gender="female",
                                language="en",
                                provider="cheaperinference",
                            ),
                            VoicePersona(
                                id="ash",
                                name="Ash (Casual, Direct)",
                                description="Casual, straightforward tone (Buffered OpenAI)",
                                gender="male",
                                language="en",
                                provider="cheaperinference",
                            ),
                            VoicePersona(
                                id="sage",
                                name="Sage (Calm, Thoughtful)",
                                description="Calm, thoughtful tone (Buffered OpenAI)",
                                gender="female",
                                language="en",
                                provider="cheaperinference",
                            ),
                            VoicePersona(
                                id="coral",
                                name="Coral (Energetic, Bright)",
                                description="Bright, energetic tone (Buffered OpenAI)",
                                gender="female",
                                language="en",
                                provider="cheaperinference",
                            ),
                        ],
                        models=[
                            ModelSpec(
                                id="gemini-3.8-flash-lite-tts",
                                name="Gemini 3.8 Flash-Lite TTS (Buffered)",
                                capability=CapabilityType.TTS,
                                supports_streaming=False,
                                recommended_tier="primary",
                                supported_voices=["Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon"],
                            ),
                            ModelSpec(
                                id="gemini-3.8-flash-tts",
                                name="Gemini 3.8 Flash TTS (Buffered)",
                                capability=CapabilityType.TTS,
                                supports_streaming=False,
                                supported_voices=["Kore", "Puck", "Leda", "Fenrir", "Aoede", "Charon"],
                            ),
                            ModelSpec(
                                id="tts-1",
                                name="TTS-1 (Buffered)",
                                capability=CapabilityType.TTS,
                                supports_streaming=False,
                                recommended_tier="fast",
                                supported_voices=["alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"],
                            ),
                            ModelSpec(
                                id="tts-1-hd",
                                name="TTS-1 HD (Buffered)",
                                capability=CapabilityType.TTS,
                                supports_streaming=False,
                                supported_voices=["alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"],
                            ),
                        ],
                    ),
                },
            )
        )

        # 5. Local (Offline FastEmbed / BM25)
        self.register(
            ProviderMetadata(
                id="local",
                name="Local FastEmbed (Offline)",
                capabilities=[
                    CapabilityType.EMBEDDING,
                ],
                requires_key=False,
                specs={
                    CapabilityType.EMBEDDING: CapabilitySpec(
                        supported=True,
                        discovery_mode="offline_local",
                        default_model="BAAI/bge-small-en-v1.5",
                        dimensions=384,
                        models=[
                            ModelSpec(
                                id="BAAI/bge-small-en-v1.5",
                                name="BAAI BGE Small EN v1.5 (Local ONNX, 384d)",
                                capability=CapabilityType.EMBEDDING,
                                dimensions=384,
                                description="Fast offline dense embedding (384 dimensions). Zero cost, 0ms network latency.",
                            ),
                            ModelSpec(
                                id="sentence-transformers/all-MiniLM-L6-v2",
                                name="All-MiniLM-L6-v2 (Local ONNX, 384d)",
                                capability=CapabilityType.EMBEDDING,
                                dimensions=384,
                            ),
                        ],
                    )
                },
            )
        )

    def register(self, metadata: ProviderMetadata) -> None:
        self._providers[metadata.id.lower()] = metadata

    def get_provider(self, provider_id: str) -> Optional[ProviderMetadata]:
        pid = provider_id.lower().replace("-", "").replace("_", "")
        for key, p in self._providers.items():
            k_norm = key.replace("-", "").replace("_", "")
            if pid == k_norm:
                return p
        return None

    def list_providers(self, capability: Optional[CapabilityType] = None) -> List[ProviderMetadata]:
        if capability is None:
            return list(self._providers.values())
        return [p for p in self._providers.values() if capability in p.capabilities]

    def get_models(
        self, provider_id: str, capability: CapabilityType
    ) -> List[ModelSpec]:
        prov = self.get_provider(provider_id)
        if not prov or capability not in prov.specs:
            return []
        return prov.specs[capability].models

    def register_dynamic_tts_model(
        self,
        provider_id: str,
        model_id: str,
        name: str,
        voices: List[str],
        description: Optional[str] = None
    ) -> None:
        prov = self.get_provider(provider_id)
        if not prov or CapabilityType.TTS not in prov.specs:
            return
        tts_spec = prov.specs[CapabilityType.TTS]
        existing = next((m for m in tts_spec.models if m.id.lower() == model_id.lower()), None)
        if existing:
            if voices:
                existing.supported_voices = voices
        else:
            tts_spec.models.append(
                ModelSpec(
                    id=model_id,
                    name=name,
                    capability=CapabilityType.TTS,
                    supports_streaming=True,
                    supported_languages=["en", "hi", "ar"],
                    supported_voices=voices,
                    description=description or f"{prov.name} TTS model: {name}"
                )
            )
        known_voice_ids = {v.id.lower() for v in tts_spec.voices}
        for v in voices:
            if v.lower() not in known_voice_ids:
                vl = v.lower()
                is_female = any(w in vl for w in ("female", "woman", "girl", "sarah", "rachel", "alice", "vivian", "serena", "eve", "ara", "nadine", "tabitha", "kore", "leda", "aoede"))
                tts_spec.voices.append(
                    VoicePersona(
                        id=v,
                        name=f"{v.capitalize()} ({v})",
                        description=f"{name} voice: {v}",
                        gender="female" if is_female else "male",
                        language="en",
                        provider=provider_id,
                        supported_languages=["en", "hi", "ar"],
                    )
                )
                known_voice_ids.add(v.lower())

    def get_voices(self, provider_id: str, model_id: Optional[str] = None) -> List[VoicePersona]:
        prov = self.get_provider(provider_id)
        if not prov or CapabilityType.TTS not in prov.specs:
            return []
        tts_spec = prov.specs[CapabilityType.TTS]
        all_voices = tts_spec.voices

        # If model_id not provided, resolve using provider default model
        eff_model = (model_id or tts_spec.default_model or "").strip()
        if not eff_model:
            return all_voices

        eff_clean = eff_model.lower()
        pid = prov.id.lower()

        # 1. Direct match against registered ModelSpecs for this provider
        for m in tts_spec.models:
            if m.id.lower() == eff_clean:
                if m.supported_voices:
                    allowed_set = {v.lower() for v in m.supported_voices}
                    matched = [v for v in all_voices if v.id.lower() in allowed_set]
                    if matched:
                        return matched
                    return [
                        VoicePersona(
                            id=v,
                            name=f"{v.capitalize()} ({v})",
                            description=f"{m.name} voice: {v}",
                            gender="female" if any(w in v.lower() for w in ("female", "woman", "girl", "sarah", "rachel", "alice", "vivian", "serena", "eve", "ara", "nadine", "tabitha", "kore", "leda", "aoede")) else "male",
                            language="en",
                            provider=prov.id,
                            supported_languages=["en", "hi", "ar"],
                        )
                        for v in m.supported_voices
                    ]
                return all_voices

        # 2. Normalized model-family matching per provider
        if pid == "openai":
            # Valid OpenAI TTS models: tts-1, tts-1-hd, gpt-4o-mini-tts, or any "tts" model
            if any(k in eff_clean for k in ("tts-1", "tts-1-hd", "gpt-4o-mini-tts", "openai", "tts")):
                return all_voices
            # If foreign model (e.g. gemini-*, elevenlabs/*) or unrecognized, fall back cleanly to OpenAI catalog
            return all_voices

        elif pid == "gemini":
            if "gemini" in eff_clean:
                allowed = {"kore", "puck", "leda", "fenrir", "aoede", "charon"}
                return [v for v in all_voices if v.id.lower() in allowed]
            # Foreign model fallback to Gemini catalog
            return all_voices

        elif pid in ("cheaperinference", "cheaper_inference"):
            if "gemini" in eff_clean:
                allowed = {"kore", "puck", "leda", "fenrir", "aoede", "charon"}
                return [v for v in all_voices if v.id.lower() in allowed]
            elif any(k in eff_clean for k in ("openai", "tts-1", "tts")):
                allowed = {"alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"}
                return [v for v in all_voices if v.id.lower() in allowed]
            allowed = {"kore", "puck", "leda", "fenrir", "aoede", "charon"}
            return [v for v in all_voices if v.id.lower() in allowed]

        elif pid == "openrouter":
            if "elevenlabs" in eff_clean or "eleven" in eff_clean:
                allowed = {"george", "rachel"}
                matched = [v for v in all_voices if v.id.lower() in allowed]
                return matched if matched else all_voices
            elif any(k in eff_clean for k in ("openai", "tts-1", "tts")):
                allowed = {"alloy", "echo", "fable", "onyx", "nova", "shimmer", "ash", "sage", "coral"}
                return [v for v in all_voices if v.id.lower() in allowed]
            return all_voices

        return all_voices


registry = ProviderRegistry()
