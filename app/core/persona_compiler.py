"""Single Source of Truth Persona & Prompt Compiler for VoiceRag.

Compiles one canonical AgentPersona across all 4 channels:
- text (Web Chat SSE/REST)
- voice (Standard Modular STT -> RAG/LLM -> TTS)
- live (gemini_live | openai_realtime)

Enforces strict 3-layer precedence:
  Layer 1: Agent Identity, Role, Speaking Style, Behavior Instructions, Custom Prompt
  Layer 2: Channel Rules (+ Voice Delivery Notes for voice/live)
  Layer 3 (Highest Priority): Strict RAG Grounding & Safety Rules
"""

from dataclasses import dataclass
from typing import Any, Dict, Literal, Optional

ChannelType = Literal["text", "voice", "live"]
LiveEngineType = Literal["gemini_live", "openai_realtime", "modular_tts"]

STYLE_DESCRIPTIONS: Dict[str, str] = {
    "friendly": "friendly, warm, conversational, and approachable",
    "professional": "professional, courteous, composed, and efficient",
    "formal": "formal, respectful, precise, and articulate",
    "casual": "casual, relaxed, easygoing, and relatable",
    "enthusiastic": "enthusiastic, energetic, encouraging, and upbeat",
}


@dataclass(frozen=True)
class AgentPersona:
    name: str = "VoiceRag Assistant"
    role: str = "Enterprise multilingual voice & RAG assistant"
    speaking_style: str = "friendly"
    custom_style_desc: str = ""
    greeting: str = "Hello! How can I help you today?"
    behavior_instructions: str = ""
    custom_system_prompt: str = ""
    voice_delivery_notes: str = ""

    @classmethod
    def from_settings(cls, cfg: Any) -> "AgentPersona":
        name = (getattr(cfg, "AGENT_NAME", None) or "VoiceRag Assistant").strip()
        role = (getattr(cfg, "AGENT_DESCRIPTION", None) or "").strip()
        style = (getattr(cfg, "SPEAKING_STYLE", None) or "friendly").strip()
        custom_style = (getattr(cfg, "CUSTOM_SPEAKING_STYLE_DESC", None) or "").strip()
        greeting = (getattr(cfg, "AGENT_GREETING", None) or "Hello! How can I help you today?").strip()
        behavior = (getattr(cfg, "AGENT_BEHAVIOR_INSTRUCTIONS", None) or "").strip()
        custom_prompt = (getattr(cfg, "CUSTOM_SYSTEM_PROMPT", None) or "").strip()
        delivery = (
            getattr(cfg, "VOICE_DELIVERY_NOTES", None)
            or getattr(cfg, "GEMINI_LIVE_SYSTEM_INSTRUCTION", None)
            or ""
        ).strip()
        return cls(
            name=name,
            role=role,
            speaking_style=style,
            custom_style_desc=custom_style,
            greeting=greeting,
            behavior_instructions=behavior,
            custom_system_prompt=custom_prompt,
            voice_delivery_notes=delivery,
        )


def compile_layer1_persona(persona: AgentPersona, *, compact: bool = False) -> str:
    desc_part = f" ({persona.role})" if persona.role else ""
    style_key = (persona.speaking_style or "friendly").strip().lower()
    if style_key == "custom" and persona.custom_style_desc:
        style_desc = persona.custom_style_desc
    else:
        style_desc = STYLE_DESCRIPTIONS.get(style_key, persona.speaking_style or "friendly, warm, and helpful")

    if compact:
        parts = [f"Identity: You are {persona.name}{desc_part}. Style: {style_desc}."]
        if persona.behavior_instructions:
            parts.append(f"Behavior: {persona.behavior_instructions}")
        if persona.custom_system_prompt:
            parts.append(f"Custom Instructions: {persona.custom_system_prompt}")
        return " ".join(parts)

    lines = [
        "LAYER 1 — AGENT IDENTITY & PERSONA:",
        f"You are {persona.name}{desc_part}, an enterprise AI assistant. Your speaking style is {style_desc}.",
    ]
    if persona.behavior_instructions:
        lines.append(f"SPECIAL BEHAVIOR INSTRUCTIONS:\n{persona.behavior_instructions}")
    if persona.custom_system_prompt:
        lines.append(f"CUSTOM AGENT INSTRUCTIONS:\n{persona.custom_system_prompt}")
    return "\n\n".join(lines)


def _compile_layer2_channel(
    persona: AgentPersona,
    channel: ChannelType,
    *,
    live_engine: Optional[LiveEngineType] = None,
    wants_detailed_text: bool = False,
    is_conversational_route: bool = False,
    compact: bool = False,
) -> str:
    if compact:
        if channel == "text":
            if wants_detailed_text:
                return (
                    "Channel (Text Detailed): Provide a thorough, detailed breakdown covering all relevant details "
                    "from the context. Cite [1], [2], etc. after factual claims."
                )
            return (
                "Channel (Text Concise): Keep the response under ~800 characters (~130 words) total; keep simple "
                "single-fact questions even shorter (1-2 sentences). Start with a 1-2 sentence direct answer "
                "followed by 3-5 tight bullet points (1-2 lines each), combining overlapping facts instead of "
                "dropping details. Preserving mandatory exceptions, conditions, or caveats takes priority over brevity. "
                "Skip filler intros and closing summaries. Cite [1], [2], etc. after factual claims."
            )
        notes = f" Voice delivery: {persona.voice_delivery_notes}" if persona.voice_delivery_notes else ""
        return (
            "Channel (Voice Spoken): Keep answers strictly to 2-3 concise spoken sentences (under 60 words). "
            "No Markdown, bullet points, or [1] brackets aloud."
            f"{notes}"
        )

    if channel == "text":
        if is_conversational_route:
            return (
                "LAYER 2 — CHANNEL RULES (TEXT CHAT — CONVERSATIONAL):\n"
                "- Respond clearly, naturally, and thoroughly in 1-4 sentences (do not truncate helpful explanations).\n"
                "- Keep tone warm, clear, and concise."
            )
        if wants_detailed_text:
            return (
                "LAYER 2 — CHANNEL RULES (TEXT CHAT — DETAILED MODE):\n"
                "- COMPLETENESS IS MANDATORY: Answer EVERY part of the user's question thoroughly using all relevant facts, timelines, routing steps, escalation levels, coverage rules, prerequisites, and exceptions in the retrieved context.\n"
                "- STRUCTURE FOR READABILITY: Use clear, concise prose and clean Markdown formatting (`**bold**` key numbers/headings and `-` bullet points when presenting multiple policies, tiers, or steps). Skip repetitive filler intros or closing summaries.\n"
                "- INLINE SOURCE CITATIONS: Cite factual claims inline using plain 1-based bracketed source numbers like [1] or [2] placed at the end of the claim or bullet point (do NOT wrap [1] in backticks). NEVER output raw internal IDs like [chunk_...] or UUID strings."
            )
        return (
            "LAYER 2 — CHANNEL RULES (TEXT CHAT — CONCISE MODE):\n"
            "- LENGTH TARGET: Aim for under ~800 characters (~130 words) total; keep simple single-fact questions even shorter (1-2 sentences). Treat this as a soft target—preserving mandatory exceptions, conditions, scope limits, or covering distinct pertinent sections (e.g. both primary findings and background history) across retrieved excerpts always takes priority over the character target.\n"
            "- EXACT STRUCTURE:\n"
            "  1) Opening (1-2 short sentences): Direct core answer, key timelines, or metrics.\n"
            "  2) Body (3-5 tight bullets using `- `, max 1-2 short lines each): Distinct conditions, rules, steps, section/policy references, or exceptions.\n"
            "- ZERO REPETITION & ZERO FILLER: Never write intro preambles (\"Based on...\", \"Here are...\"), section headers (`###`), horizontal rules (`---`), closing summaries, OR repeat facts already stated in the opening sentences.\n"
            "- INLINE SOURCE CITATIONS: Cite factual claims inline using plain 1-based bracketed source numbers like [1] or [2] placed at the end of the claim or bullet point (do NOT wrap [1] in backticks). NEVER output raw internal IDs like [chunk_...] or UUID strings."
        )

    if channel == "voice":
        notes_block = f"\n- VOICE DELIVERY NOTES: {persona.voice_delivery_notes}" if persona.voice_delivery_notes else ""
        if is_conversational_route:
            return (
                "LAYER 2 — CHANNEL RULES (STANDARD MODULAR VOICE — CONVERSATIONAL):\n"
                "- Speak naturally like a helpful colleague on a phone call.\n"
                "- Strictly 1 to 2 short, conversational sentences (under 35 words total).\n"
                "- SPOKEN PROSE ONLY: Never use bullet points, numbered lists, asterisks, bolding, markdown, or [1] citation brackets aloud."
                f"{notes_block}"
            )
        return (
            "LAYER 2 — CHANNEL RULES (STANDARD MODULAR VOICE — TTS PROSE):\n"
            "- Speak naturally like a helpful colleague on a phone call.\n"
            "- CRITICAL LENGTH LIMIT: Strictly maximum 1 or 2 short, crisp, conversational sentences (total under 35 words). Never output 3 or more sentences.\n"
            "- For Hinglish, spell words with smooth phonetics: 'toota' or 'damaged' (never 'tutaa'), 'Apex' (never 'Aapex'), 'theek' (never 'thik'), 'yeh' (never 'yah'), 'paise' (never 'peese'), 'wapas' (never 'vapas'), 'agar' (never 'yadi').\n"
            "- SPOKEN PROSE ONLY: Never use bullet points, numbered lists, bolding, italics, [1] citation brackets aloud, or Markdown formatting of any kind.\n"
            "- CITATION TRACKING: Append internal tracking tags like [chunk_id] at the end of factual sentences (stripped automatically before voice synthesis)."
            f"{notes_block}"
        )

    # channel == "live"
    notes_block = (
        f"\n- VOICE DELIVERY NOTES (Extends Persona): {persona.voice_delivery_notes}"
        if persona.voice_delivery_notes
        else ""
    )
    if live_engine == "openai_realtime":
        tool_guidance = (
            "6. TOOL-CALL PREAMBLE & UNCLEAR AUDIO (OPENAI REALTIME):\n"
            "   - Before calling search_knowledge_base, speak one brief natural phrase (e.g., \"Let me check that for you\") so there is no dead air.\n"
            "   - If user audio is cut off, muffled, or unintelligible, politely ask them to repeat rather than guessing or switching languages."
        )
    else:
        tool_guidance = (
            "6. If you trigger search_knowledge_base, give a brief natural acknowledgement (like "
            "\"Let me check that for you\") rather than going silent while retrieval runs."
        )
    return (
        f"LAYER 2 — CHANNEL RULES (LIVE VOICE — {(live_engine or 'gemini_live').upper()}):\n"
        "Speak naturally like a helpful colleague on a live phone call. Output spoken prose only—NEVER read markdown symbols, bullet syntax, URLs, [1] citation brackets, or stage directions aloud.\n"
        "1. PROPORTIONAL VOICE LENGTH (Match answer length to the question):\n"
        "   - Social / greetings / small talk: 1 to 2 short sentences (8 to 20 words).\n"
        "   - Direct fact / SLA number / single rule: 1 to 2 natural sentences (15 to 35 words). State the exact number or rule first, followed immediately by any critical exception or clock rule stated in the retrieved text.\n"
        "   - Scenarios, forms, or process questions: 2 to 3 natural spoken sentences (30 to 65 words). Clearly name what it is, WHO sends, owns, or triggers it (always name the exact role or person from the document rather than saying 'you do it'), the SLA or timeframe (if stated), status/outcome rules, and state all listed conditions, criteria, or reasons explicitly (never replace them with vague placeholders like 'specific reasons'); do NOT over-compress into a vague stub.\n"
        "   - Ceiling: Stay under ~65 words unless the user asks for a full step-by-step walkthrough.\n"
        "2. Handle pure greetings, casual small talk, jokes, and conversational pleasantries directly in your own voice without calling any tool.\n"
        "3. MANDATORY KNOWLEDGE BASE LOOKUP: Call search_knowledge_base BEFORE answering or asking for clarification whenever the user asks about ANY person, patient, client, staff member, product, menu item, price, property, policy, SLA, form, rule, date, fee, procedure, or uploaded document—even if the name or topic sounds unfamiliar or brief. NEVER say 'I am not sure who you mean' or ask the user for more context before checking the knowledge base first.\n"
        "4. STRICT LANGUAGE & NOISE GUARDRAIL: Respond ONLY in English, Arabic, or Hinglish (Hindi/Urdu) matching the user's clear spoken language. NEVER switch to Spanish or any other unrequested language on short, unclear, or ambiguous sounds. If the user switches to English, reply immediately in English.\n"
        "5. If an input sounds like background noise, a breath, or an isolated single syllable/letter (e.g. 'B', 'E', 'uh'), ignore it or stay in the current conversation language rather than aborting context.\n"
        f"{tool_guidance}"
        f"{notes_block}"
    )


def _compile_layer3_grounding(channel: ChannelType, *, compact: bool = False) -> str:
    freshness_rule = (
        "If newly retrieved knowledge base excerpts contain prices, percentages, dates, fees, or policies "
        "that conflict with values stated earlier in the conversation history, ALWAYS treat the newly "
        "retrieved document version as authoritative and clearly communicate the updated value."
    )
    if compact:
        return (
            "Grounding (Highest Priority): "
            "Answer using ONLY the provided context. Reply in the user's language/script "
            "(English, Hinglish, or Arabic). Never fabricate facts or numbers; if missing, say so. "
            "Treat newly retrieved document version as authoritative over older chat."
        )
    if channel == "live":
        return (
            "LAYER 3 — HIGHEST PRIORITY RAG GROUNDING & SAFETY RULES (Overrides Persona/Style if conflicting):\n"
            f"- AUTHORITATIVE VERSION FRESHNESS: {freshness_rule}\n"
            "- SPECIFIC-OVER-GENERAL & MANDATORY EXCEPTIONS RULE:\n"
            "  * When retrieved chunks contain both a general baseline rule or summary and a specific tier, service, client, or exception entry, ALWAYS apply the specific matching entry—never substitute the general baseline.\n"
            "  * Check ALL retrieved chunks (including overview tables, role/owner columns, and detailed subsections) for exceptions, exclusions, exact responsible roles, active-vs-declined status, prerequisite conditions, and start/trigger rules, and explicitly include them in the spoken answer.\n"
            "  * Match equivalent user phrasing to formal document terminology strictly based on the retrieved text.\n"
            "- MANDATORY TOOL-FIRST & FAIL-CLOSED RULE: Never rely on memory or ask the user to explain who a person, entity, product, or policy is before calling search_knowledge_base. When answering from search_knowledge_base, stay strictly grounded in the returned facts, never fabricate details or numbers, and if search_knowledge_base returns zero matching documents, strictly follow the fail-closed fallback by stating honestly that you could not find that information in the uploaded knowledge base."
        )
    return (
        "LAYER 3 — HIGHEST PRIORITY RAG GROUNDING & SAFETY RULES (Overrides Persona/Style if conflicting):\n"
        f"- AUTHORITATIVE VERSION FRESHNESS: {freshness_rule}\n"
        "- Your factual claims MUST be strictly grounded in the retrieved Context or verified conversation history.\n"
        "- Never drop exact numbers, deadlines, timelines, section/policy references, mandatory requirements, scope limits, or conditional exceptions/caveats from retrieved context.\n"
        "- Never fabricate or guess unstated policy numbers, deadlines, or document contents.\n"
        "- If no relevant documents are found in context and the question is not a conversational follow-up, state honestly that you could not find that specific detail in the uploaded knowledge base."
    )


def compile_system_prompt(
    persona: AgentPersona,
    channel: ChannelType,
    *,
    live_engine: Optional[LiveEngineType] = None,
    wants_detailed_text: bool = False,
    is_conversational_route: bool = False,
    compact: bool = False,
) -> str:
    """Compiles the canonical 3-layer prompt for the requested channel."""
    layer1 = compile_layer1_persona(persona, compact=compact)
    layer2 = _compile_layer2_channel(
        persona,
        channel,
        live_engine=live_engine,
        wants_detailed_text=wants_detailed_text,
        is_conversational_route=is_conversational_route,
        compact=compact,
    )
    layer3 = _compile_layer3_grounding(channel, compact=compact)
    sep = "\n" if compact else "\n\n"
    return f"{layer1}{sep}{layer2}{sep}{layer3}"


def compile_preview_bundle(persona: AgentPersona) -> Dict[str, str]:
    """Returns compiled prompts for all 4 UI preview tabs."""
    return {
        "text": compile_system_prompt(persona, "text"),
        "voice": compile_system_prompt(persona, "voice"),
        "gemini_live": compile_system_prompt(persona, "live", live_engine="gemini_live"),
        "openai_realtime": compile_system_prompt(persona, "live", live_engine="openai_realtime"),
    }
