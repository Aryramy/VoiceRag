"""app/core/semantic_router.py - Low-latency multilingual semantic router for VoiceRag.

Layer A of the 3-Layer Defense against social routing leaks into knowledge grounding (RAG).
Precomputes normalized exemplar embeddings at startup using FastAPI's loaded FastEmbed singleton for:
- SOCIAL_SMALLTALK (compliments, pleasantries, well-being: EN, authentic Arabic, Devanagari Hindi / Hinglish)
- CLOSING_ACK (polite wrap-ups / acknowledgements: EN, AR, HI)
- META_CONTROL (repeat, speak slower, hold on: EN, AR, HI)

Enforces strict fail-closed guardrails:
1. Skip if > 10 words.
2. Skip if contains domain terms (sla, prc, mcit, request, policy, deadline, reject, decline, return,
   days, urgent, event, report, video, design, approval, service, fee).
3. Skip if contains factual interrogatives (how many, what is the, when, where, why, which,
   كم, متى, لماذا, कितने, कब, क्यों).
4. Require cosine threshold >= SEMANTIC_ROUTER_THRESHOLD (default 0.78).
5. Require clear margin >= 0.05 over negative / factual contrast exemplars.
6. Confirmation-hijacking guard: never intercept CLOSING_ACK if previous assistant message asked a question.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, asdict
from typing import Optional, List, Dict, Any, Tuple
import numpy as np

from app.config import settings
from app.core.intents import (
    is_confirmation_prompt,
    normalize_transcript,
    detect_social_language,
    select_social_response,
)

logger = logging.getLogger("semantic_router")


# ============================================================================
# Fail-Closed Guardrail Regular Expressions
# ============================================================================

# Domain terms rejection regex: if any domain term appears, immediately fail-closed to Gate 3 (RAG)
DOMAIN_TERMS_REGEX = re.compile(
    r'\b(sla|prc|mcit|requests?|polic(y|ies)|deadlines?|reject(ed|ion|s)?|'
    r'decline[ds]?|returns?|days?|urgent|events?|reports?|videos?|'
    r'designs?|approvals?|services?|fees?)\b'
    r'|(\b(رسم|رسوم|خدمه|خدمات|طلب|طلبات|سياسه|موعد|مواعيد|رفض|ارجاع|تقرير|تقارير|فيديو|تصميم|موافقه|موافقات|عاجل)\b)'
    r'|(\b(पॉलिसी|सर्विस|रिक्वेस्ट|डेडलाइन|दिन|रिपोर्ट|वीडियो|डिजाइन|अप्रूवल|फीस)\b)',
    re.IGNORECASE
)

# Factual interrogatives rejection regex: questions must never be captured as social chit-chat
FACTUAL_INTERROGATIVES_REGEX = re.compile(
    r'(\b(how\s+many|how\s+much|what\s+is\s+the|what\s+are\s+the|what\s+is|what\s+are|'
    r'when|where|why|which|how\s+long|can\s+i(?!\s+(?:ask|talk|speak|chat))|could\s+you\s+tell)\b)'
    r'|(\b(كم|متى|لماذا|اين|أين|اي|أي|ما\s+هو|ما\s+هي|هل\s+يمكن(?!\s*(?:ني\s+)?(?:طرح|سؤال|اسال|الكلام|التحدث)))\b)'
    r'|(\b(कितने|कितना|कब|क्यों|कहाँ|कहा|कौनसा|कौनसी|क्या\s+है)\b)'
    r'|(\b(kitne|kitna|kab|kyun|kyu|kahan|kaunsa)\b)',
    re.IGNORECASE
)


# ============================================================================
# Exemplar Definitions
# ============================================================================

SOCIAL_SMALLTALK_EXEMPLARS: List[Dict[str, str]] = [
    # English
    {"text": "This is amazing.", "lang": "en"},
    {"text": "Very nice.", "lang": "en"},
    {"text": "You are amazing.", "lang": "en"},
    {"text": "You are doing great.", "lang": "en"},
    {"text": "That sounds wonderful.", "lang": "en"},
    {"text": "Nice talking to you.", "lang": "en"},
    {"text": "How are you doing today?", "lang": "en"},
    {"text": "Hope you are doing well.", "lang": "en"},
    {"text": "You are very helpful.", "lang": "en"},
    {"text": "Have a wonderful day.", "lang": "en"},
    {"text": "Good job.", "lang": "en"},
    {"text": "Great work.", "lang": "en"},
    {"text": "That is really cool.", "lang": "en"},
    {"text": "It was lovely chatting with you.", "lang": "en"},
    {"text": "You are awesome.", "lang": "en"},
    {"text": "You did a great job.", "lang": "en"},
    {"text": "I appreciate your help.", "lang": "en"},
    {"text": "How are things with you?", "lang": "en"},
    {"text": "Hope all is well.", "lang": "en"},
    {"text": "You're wonderful.", "lang": "en"},
    # Authentic Arabic
    {"text": "انت ممتاز", "lang": "ar"},
    {"text": "أنت رائع جدا", "lang": "ar"},
    {"text": "ما قصرت والله", "lang": "ar"},
    {"text": "الله يعطيك العافية", "lang": "ar"},
    {"text": "كيف حالك اليوم", "lang": "ar"},
    {"text": "تسلم ايدك", "lang": "ar"},
    {"text": "كلك ذوق", "lang": "ar"},
    {"text": "كيف صحتك", "lang": "ar"},
    {"text": "أتمنى لك يوما جميلا", "lang": "ar"},
    {"text": "عمل رائع ومميز", "lang": "ar"},
    {"text": "شكرا لك على التعامل اللطيف", "lang": "ar"},
    {"text": "سعدت بالحديث معك", "lang": "ar"},
    {"text": "يعطيك الف عافيه", "lang": "ar"},
    {"text": "ما شاء الله عليك", "lang": "ar"},
    # Devanagari Hindi & Hinglish
    {"text": "यह बहुत बढ़िया है", "lang": "hi"},
    {"text": "आप बहुत अच्छे हैं", "lang": "hi"},
    {"text": "बहुत अच्छा लगा आपसे बात करके", "lang": "hi"},
    {"text": "आप कैसे हो आज", "lang": "hi"},
    {"text": "बहुत खूब", "lang": "hi"},
    {"text": "शानदार काम किया आपने", "lang": "hi"},
    {"text": "आपका दिन बहुत अच्छा रहे", "lang": "hi"},
    {"text": "yeh bohot badhiya hai", "lang": "hi"},
    {"text": "aap bohot ache ho", "lang": "hi"},
    {"text": "sab theek hai", "lang": "hi"},
    {"text": "bahut accha laga", "lang": "hi"},
    {"text": "kya haal chaal hain", "lang": "hi"},
    {"text": "bohot badiya", "lang": "hi"},
    {"text": "aap kaafi helpful ho", "lang": "hi"},
    # Conversational Openers & Capability Inquiries
    {"text": "Can I ask you a question?", "lang": "en"},
    {"text": "May I ask you something?", "lang": "en"},
    {"text": "I have a question for you.", "lang": "en"},
    {"text": "Will you be able to answer my question?", "lang": "en"},
    {"text": "Can you answer questions?", "lang": "en"},
    {"text": "Can I ask if you don't get angry?", "lang": "en"},
    {"text": "Do you get angry?", "lang": "en"},
    {"text": "Promise you won't get mad?", "lang": "en"},
    {"text": "क्या मैं एक सवाल पूछ सकता हूँ", "lang": "hi"},
    {"text": "क्या आप मेरे सवाल का जवाब दे सकते हैं", "lang": "hi"},
    {"text": "गुस्सा तो नहीं होगे", "lang": "hi"},
    {"text": "kya main ek sawal puch sakta hoon", "lang": "hi"},
    {"text": "kya aap jawab de paoge", "lang": "hi"},
    {"text": "ممكن اسالك سؤال", "lang": "ar"},
    {"text": "هل تقدر تجاوب على سؤالي", "lang": "ar"},
    {"text": "بدون ما تزعل او تغضب", "lang": "ar"},
]

CLOSING_ACK_EXEMPLARS: List[Dict[str, str]] = [
    # English
    {"text": "Sure, I will let you know.", "lang": "en"},
    {"text": "Sure will do.", "lang": "en"},
    {"text": "Noted, thank you.", "lang": "en"},
    {"text": "Understood, thanks.", "lang": "en"},
    {"text": "Alright, got it.", "lang": "en"},
    {"text": "Perfect, thank you so much.", "lang": "en"},
    {"text": "Okay, I see.", "lang": "en"},
    {"text": "Sounds good to me.", "lang": "en"},
    {"text": "That makes sense, thank you.", "lang": "en"},
    {"text": "Okay, got it.", "lang": "en"},
    {"text": "Will check and get back to you.", "lang": "en"},
    {"text": "I will keep that in mind.", "lang": "en"},
    {"text": "Got it, thanks a lot.", "lang": "en"},
    {"text": "Sure, I will update you.", "lang": "en"},
    {"text": "Alright, thank you.", "lang": "en"},
    {"text": "Okay, perfect.", "lang": "en"},
    # Authentic Arabic
    {"text": "تمام شكرا لك", "lang": "ar"},
    {"text": "علم ويعطيك العافية", "lang": "ar"},
    {"text": "واضح ومفهوم تماما", "lang": "ar"},
    {"text": "ان شاء الله بتواصل معكم", "lang": "ar"},
    {"text": "حسنا سابلغكم بذلك", "lang": "ar"},
    {"text": "طيب مفهوم شكرا", "lang": "ar"},
    {"text": "وصلت الفكرة بارك الله فيك", "lang": "ar"},
    {"text": "تمام ساراجع الموضوع", "lang": "ar"},
    {"text": "اشكرك سوافيك بالرد", "lang": "ar"},
    {"text": "واضح جدا شكرا", "lang": "ar"},
    # Devanagari Hindi & Hinglish
    {"text": "ठीक है धन्यवाद", "lang": "hi"},
    {"text": "समझ गया शुक्रिया", "lang": "hi"},
    {"text": "ज़रूर मैं आपको बताता हूँ", "lang": "hi"},
    {"text": "बिल्कुल, मैं ध्यान रखूँगा", "lang": "hi"},
    {"text": "ठीक है, बहुत शुक्रिया", "lang": "hi"},
    {"text": "sure main bataunga", "lang": "hi"},
    {"text": "theek hai samajh gaya", "lang": "hi"},
    {"text": "noted shukriya", "lang": "hi"},
    {"text": "zaroor main check karke batata hoon", "lang": "hi"},
    {"text": "sahi hai ji thanks", "lang": "hi"},
    {"text": "theek hai ji dhanyawad", "lang": "hi"},
]

META_CONTROL_EXEMPLARS: List[Dict[str, str]] = [
    # English
    {"text": "Could you repeat that?", "lang": "en"},
    {"text": "Repeat please.", "lang": "en"},
    {"text": "Can you speak slower?", "lang": "en"},
    {"text": "Speak a bit slower please.", "lang": "en"},
    {"text": "Hold on a second.", "lang": "en"},
    {"text": "Wait a minute.", "lang": "en"},
    {"text": "Please hold on.", "lang": "en"},
    {"text": "Can you say that again?", "lang": "en"},
    {"text": "Pardon me, what was that?", "lang": "en"},
    {"text": "Give me a moment.", "lang": "en"},
    {"text": "Just a second please.", "lang": "en"},
    {"text": "Could you say that once more?", "lang": "en"},
    {"text": "Slow down a little bit.", "lang": "en"},
    # Authentic Arabic
    {"text": "ممكن تعيد", "lang": "ar"},
    {"text": "عيد لو سمحت", "lang": "ar"},
    {"text": "تكلم ببطء شوي", "lang": "ar"},
    {"text": "تحدث ببطء لو سمحت", "lang": "ar"},
    {"text": "لحظة واحدة", "lang": "ar"},
    {"text": "انتظر دقيقة لو سمحت", "lang": "ar"},
    {"text": "كرر مرة اخرى", "lang": "ar"},
    {"text": "اعد ما قلت من فضلك", "lang": "ar"},
    {"text": "مهلا لحظة", "lang": "ar"},
    {"text": "ممكن تتكلم اهدى شوي", "lang": "ar"},
    {"text": "استنى ثانية", "lang": "ar"},
    # Devanagari Hindi & Hinglish
    {"text": "कृपया दोहराएं", "lang": "hi"},
    {"text": "दोबारा बोलिए", "lang": "hi"},
    {"text": "थोड़ा धीरे बोलिए", "lang": "hi"},
    {"text": "एक मिनट रुकिए", "lang": "hi"},
    {"text": "ज़रा रुकिए", "lang": "hi"},
    {"text": "फिर से बोलिए", "lang": "hi"},
    {"text": "zara repeat kijiye", "lang": "hi"},
    {"text": "dheere boliye", "lang": "hi"},
    {"text": "ek minute rukiye", "lang": "hi"},
    {"text": "dobara batao", "lang": "hi"},
    {"text": "thoda slow boliye", "lang": "hi"},
    {"text": "ek second rukna", "lang": "hi"},
    {"text": "kripya dobara bataiye", "lang": "hi"},
]

CONTRAST_FACTUAL_EXEMPLARS: List[Dict[str, str]] = [
    # English domain contrast
    {"text": "What is the SLA for graphic design requests?", "lang": "en"},
    {"text": "How many days to complete the annual report?", "lang": "en"},
    {"text": "What is the PRC policy on project deadlines?", "lang": "en"},
    {"text": "Can I return or exchange this service?", "lang": "en"},
    {"text": "What is the approval procedure for video editing?", "lang": "en"},
    {"text": "MCIT guidelines for urgent service requests.", "lang": "en"},
    {"text": "When will my request be reviewed and approved?", "lang": "en"},
    {"text": "What is the fee for social media campaign design?", "lang": "en"},
    {"text": "Why was my service request rejected or declined?", "lang": "en"},
    {"text": "Which department handles event permits?", "lang": "en"},
    {"text": "Tell me about the refund policy.", "lang": "en"},
    {"text": "How much is the service fee for rush requests?", "lang": "en"},
    {"text": "What are the requirements for media coverage?", "lang": "en"},
    # Arabic domain contrast
    {"text": "كم يوم يستغرق طلب التصميم", "lang": "ar"},
    {"text": "ما هي سياسة الرفض والارجاع", "lang": "ar"},
    {"text": "متى يتم الرد على المعاملة", "lang": "ar"},
    {"text": "ما هي شروط واجراءات الموافقة", "lang": "ar"},
    {"text": "كم رسوم الخدمة العاجلة", "lang": "ar"},
    {"text": "ما هو الموعد النهائي لتسليم التقرير", "lang": "ar"},
    {"text": "لماذا تم رفض الطلب", "lang": "ar"},
    {"text": "اين يمكنني تقديم طلب جديد لخدمات الفيديو", "lang": "ar"},
    # Hindi / Hinglish domain contrast
    {"text": "डिजाइन अप्रूवल पॉलिसी क्या है", "lang": "hi"},
    {"text": "रिपोर्ट जमा करने की पॉलिसी क्या है", "lang": "hi"},
    {"text": "फीस कितनी होगी और अप्रूवल कब मिलेगा", "lang": "hi"},
    {"text": "यह रिक्वेस्ट क्यों रिजेक्ट हुई", "lang": "hi"},
    {"text": "design approval policy kya hai", "lang": "hi"},
    {"text": "request approve hone mein kitna time lagega", "lang": "hi"},
    {"text": "sla kitne din ka hai", "lang": "hi"},
]


# ============================================================================
# Response Templates for Semantic Router Intents
# ============================================================================

SEMANTIC_RESPONSES: Dict[str, Dict[str, List[str]]] = {
    "SOCIAL_SMALLTALK": {
        "en": [
            "Thank you so much! I am doing great and always happy to help. How can I assist you today?",
            "That is very kind of you! I am here and ready to help whenever you need.",
            "I really appreciate that! What can I help you with today?",
        ],
        "hi": [
            "बहुत-बहुत धन्यवाद! मैं बिल्कुल ठीक हूँ और आपकी सहायता के लिए हमेशा तैयार हूँ। बताइए, आज क्या मदद करूँ?",
            "आपकी इस बात के लिए शुक्रिया! बताइए मैं आपकी क्या सेवा कर सकता हूँ?",
            "यह सुनकर बहुत खुशी हुई! बताइए, आज मैं आपके लिए क्या जानकारी ढूँढ सकता हूँ?",
        ],
        "ar": [
            "شكراً جزيلاً لك! أنا بأفضل حال ويسعدني دائماً تقديم العون لك. كيف يمكنني خدمتك اليوم؟",
            "هذا لطف كبير منك! كلي أمل أن أكون عند حسن ظنك دائماً. تفضل، بم أستطيع مساعدتك؟",
            "تسلم، هذا من ذوقك الرفيع! كيف يمكنني تقديم المساعدة لك اليوم؟",
        ],
    },
    "CLOSING_ACK": {
        "en": [
            "Understood! Please feel free to reach out whenever you need anything. Have a great day!",
            "Sounds good! Let me know if you need any further assistance. Have a wonderful day ahead!",
            "Noted! I will be right here if you need more details. Take care!",
        ],
        "hi": [
            "बिल्कुल ठीक है! जब भी आपको आवश्यकता हो, आप बेझिझक संपर्क कर सकते हैं। आपका दिन शुभ हो!",
            "समझ गया! यदि आपको आगे किसी सहायता की ज़रूरत हो तो ज़रूर बताएं। अपना ध्यान रखें!",
            "नोट कर लिया! मैं यहीं उपस्थित हूँ, जब चाहें पूछ सकते हैं। धन्यवाद!",
        ],
        "ar": [
            "حسناً وبكل تأكيد! تسعدني دائماً خدمتك ولا تتردد بالتواصل في أي وقت. يومك سعيد!",
            "مفهوم تماماً! خذ وقتك وأنا بانتظارك متى ما احتجت أي مساعدة. مع السلامة!",
            "علم، وسأكون هنا دائماً للإجابة عن أي استفسار آخر. بالتوفيق!",
        ],
    },
    "META_CONTROL": {
        "en": [
            "Understood. Please take your time, and I am right here whenever you need me.",
            "Sure! Take all the time you need, and just let me know when you are ready to continue.",
            "Certainly. I will hold on, just let me know when you want to proceed.",
        ],
        "hi": [
            "समझ गया। आप आराम से समय लीजिए, जब भी आप तैयार हों मैं यहीं उपस्थित हूँ।",
            "बिल्कुल, कोई जल्दबाज़ी नहीं है। जब भी आप आगे बढ़ना चाहें बताइएगा।",
            "ज़रूर, आप समय लीजिए। मैं आपकी बात सुनने के लिए तैयार हूँ।",
        ],
        "ar": [
            "حسناً، خذ وقتك وسأكون بانتظارك متى ما أردت المتابعة.",
            "بالتأكيد، لا داعي للعجلة. أنا هنا في خدمتك متى ما أردت الاستمرار.",
            "تفضل خذ كامل وقتك، وأنا مستعد لمساعدتك متى أردت.",
        ],
    },
}


def select_meta_or_social_response(intent: str, lang: str, query: str = "") -> str:
    """Selects an appropriate localized response, tailoring META_CONTROL for repeats or speaking rate."""
    q_lower = query.lower()
    lang = lang.lower() if lang in ("ar", "hi", "en") else "en"

    # Granular handling for META_CONTROL if specific action requested
    if intent == "META_CONTROL":
        # Repeat requested
        if any(w in q_lower for w in ("repeat", "again", "once more", "pardon", "دوहरा", "दोबारा", "फिर से", "عيد", "كرر", "أعد")):
            if lang == "ar":
                return "بالتأكيد، سأعيد لك ذلك بكل سرور."
            elif lang == "hi":
                return "ज़रूर, मैं इसे आपके लिए फिर से दोहरा देता हूँ।"
            return "Sure, let me repeat that for you."

        # Slower speaking rate requested
        if any(w in q_lower for w in ("slower", "slow", "धीमे", "धीरे", "بطء", "أهدى")):
            if lang == "ar":
                return "حسناً، سأتحدث ببطء أكبر وبوضوح تام."
            elif lang == "hi":
                return "समझ गया, मैं थोड़ा धीरे और स्पष्ट बोलूँगा।"
            return "Understood, I will speak more slowly and clearly."

    # Conversational opener, capability inquiry, or emotional probe handling
    from app.core.intents import (
        CONVERSATIONAL_EMOTIONAL_REGEX,
        CONVERSATIONAL_CAPABILITY_REGEX,
        CONVERSATIONAL_OPENER_REGEX,
        select_social_response,
    )
    if CONVERSATIONAL_EMOTIONAL_REGEX.search(query):
        return select_social_response("EMOTIONAL_PROBE", lang)
    if CONVERSATIONAL_CAPABILITY_REGEX.search(query):
        return select_social_response("CAPABILITY_QUERY", lang)
    if CONVERSATIONAL_OPENER_REGEX.search(query):
        return select_social_response("QUESTION_OPENER", lang)

    templates = SEMANTIC_RESPONSES.get(intent, SEMANTIC_RESPONSES["SOCIAL_SMALLTALK"])
    choices = templates.get(lang, templates["en"])
    import random
    return random.choice(choices)


# ============================================================================
# Semantic Route Result Dataclass
# ============================================================================

@dataclass
class SemanticRouteResult:
    matched: bool
    route: str = "rag"  # "social" or "rag"
    intent: Optional[str] = None  # "SOCIAL_SMALLTALK", "CLOSING_ACK", "META_CONTROL", None
    score: float = 0.0
    contrast_score: float = 0.0
    detected_language: str = "en"
    response: Optional[str] = None
    reason: Optional[str] = None
    matched_exemplar: Optional[str] = None

    @property
    def needs_retrieval(self) -> bool:
        return self.route == "rag" and not self.matched

    @property
    def category(self) -> Optional[str]:
        return self.intent

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ============================================================================
# Semantic Router Engine
# ============================================================================

class SemanticRouter:
    """Singleton engine for FastEmbed semantic social routing with strict fail-closed guardrails."""

    _instance: Optional[SemanticRouter] = None

    def __init__(self):
        self.is_initialized: bool = False
        self.positive_exemplars: List[Dict[str, str]] = []
        self.positive_matrix: Optional[np.ndarray] = None
        self.contrast_exemplars: List[Dict[str, str]] = []
        self.contrast_matrix: Optional[np.ndarray] = None

    @classmethod
    def get_instance(cls) -> SemanticRouter:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def initialize(self) -> None:
        """Precomputes normalized embeddings for all exemplars using FastEmbed singleton."""
        if self.is_initialized:
            return

        t0 = time.perf_counter()
        from app.core.qdrant_client import get_dense_embeddings

        emb_client = get_dense_embeddings()

        # Build positive exemplars dataset
        self.positive_exemplars = []
        for ex in SOCIAL_SMALLTALK_EXEMPLARS:
            self.positive_exemplars.append({
                "intent": "SOCIAL_SMALLTALK",
                "text": ex["text"],
                "lang": ex["lang"]
            })
        for ex in CLOSING_ACK_EXEMPLARS:
            self.positive_exemplars.append({
                "intent": "CLOSING_ACK",
                "text": ex["text"],
                "lang": ex["lang"]
            })
        for ex in META_CONTROL_EXEMPLARS:
            self.positive_exemplars.append({
                "intent": "META_CONTROL",
                "text": ex["text"],
                "lang": ex["lang"]
            })

        pos_texts = [e["text"] for e in self.positive_exemplars]
        pos_vecs = np.array(emb_client.embed_documents(pos_texts), dtype=np.float32)
        pos_norms = np.linalg.norm(pos_vecs, axis=1, keepdims=True)
        pos_norms[pos_norms == 0.0] = 1.0
        self.positive_matrix = pos_vecs / pos_norms

        # Build negative / factual contrast dataset
        self.contrast_exemplars = list(CONTRAST_FACTUAL_EXEMPLARS)
        neg_texts = [e["text"] for e in self.contrast_exemplars]
        neg_vecs = np.array(emb_client.embed_documents(neg_texts), dtype=np.float32)
        neg_norms = np.linalg.norm(neg_vecs, axis=1, keepdims=True)
        neg_norms[neg_norms == 0.0] = 1.0
        self.contrast_matrix = neg_vecs / neg_norms

        self.is_initialized = True
        logger.info(
            f"[PERF][semantic_router_init] Precomputed {len(pos_texts)} positive and {len(neg_texts)} "
            f"contrast exemplar embeddings in {(time.perf_counter() - t0)*1000:.2f}ms"
        )

    def route(
        self,
        query: str,
        last_assistant_message: Optional[str] = None
    ) -> SemanticRouteResult:
        """Evaluates incoming spoken query against semantic router with strict fail-closed guards."""
        if not query or not query.strip():
            return SemanticRouteResult(matched=False, route="rag", reason="empty_query")

        # -------------------------------------------------------------
        # Guardrail 1: Max Word Count (Skip if > 10 words)
        # -------------------------------------------------------------
        words = query.strip().split()
        if len(words) > 10:
            return SemanticRouteResult(
                matched=False,
                route="rag",
                reason=f"exceeds_word_limit_{len(words)}"
            )

        # -------------------------------------------------------------
        # Guardrail 2: Domain Terms Check (Rejection on any match)
        # -------------------------------------------------------------
        if DOMAIN_TERMS_REGEX.search(query):
            return SemanticRouteResult(
                matched=False,
                route="rag",
                reason="contains_domain_terms"
            )

        # -------------------------------------------------------------
        # Guardrail 3: Factual Interrogatives Check
        # -------------------------------------------------------------
        if FACTUAL_INTERROGATIVES_REGEX.search(query):
            return SemanticRouteResult(
                matched=False,
                route="rag",
                reason="contains_factual_interrogatives"
            )

        # Ensure model is initialized
        if not self.is_initialized or self.positive_matrix is None or self.contrast_matrix is None:
            self.initialize()

        # -------------------------------------------------------------
        # Embedding & Cosine Similarity Computation
        # -------------------------------------------------------------
        from app.core.qdrant_client import get_dense_embeddings
        emb_client = get_dense_embeddings()

        t0 = time.perf_counter()
        q_vec = np.array(emb_client.embed_query(query.strip()), dtype=np.float32)
        q_norm = np.linalg.norm(q_vec)
        if q_norm == 0.0:
            return SemanticRouteResult(matched=False, route="rag", reason="zero_vector")
        q_unit = q_vec / q_norm

        # Positive scores
        pos_scores = self.positive_matrix @ q_unit
        best_pos_idx = int(np.argmax(pos_scores))
        best_pos_score = float(pos_scores[best_pos_idx])
        best_match = self.positive_exemplars[best_pos_idx]

        # Contrast scores
        contrast_scores = self.contrast_matrix @ q_unit
        best_contrast_score = float(np.max(contrast_scores))

        sim_time_ms = (time.perf_counter() - t0) * 1000

        # -------------------------------------------------------------
        # Guardrail 4: Confirmation Hijacking Guard
        # -------------------------------------------------------------
        if best_match["intent"] == "CLOSING_ACK" and is_confirmation_prompt(last_assistant_message):
            logger.info(
                f"[SemanticRouter] Suppressed CLOSING_ACK because previous assistant message asked a question: "
                f"last_msg='{last_assistant_message}'"
            )
            return SemanticRouteResult(
                matched=False,
                route="rag",
                intent=best_match["intent"],
                score=best_pos_score,
                contrast_score=best_contrast_score,
                reason="confirmation_hijack_suppressed"
            )

        # -------------------------------------------------------------
        # Guardrail 5: Cosine Threshold & Clear Margin
        # -------------------------------------------------------------
        threshold = getattr(settings, "SEMANTIC_ROUTER_THRESHOLD", 0.78)
        margin = best_pos_score - best_contrast_score

        logger.debug(
            f"[SemanticRouter] Query: '{query}' -> Best Match: '{best_match['text']}' ({best_match['intent']}) "
            f"score={best_pos_score:.4f} (threshold={threshold}), contrast={best_contrast_score:.4f}, "
            f"margin={margin:.4f} ({sim_time_ms:.2f}ms)"
        )

        # Strict gating: must meet threshold AND have positive margin over domain queries
        if best_pos_score >= threshold and margin >= 0.05:
            # Language detection for response
            detected_lang = detect_social_language(
                raw_text=query,
                normalized_text=normalize_transcript(query),
                intent=best_match["intent"],
                sticky_language=best_match.get("lang", "en")
            )
            resp = select_meta_or_social_response(best_match["intent"], detected_lang, query=query)
            return SemanticRouteResult(
                matched=True,
                route="social",
                intent=best_match["intent"],
                score=best_pos_score,
                contrast_score=best_contrast_score,
                detected_language=detected_lang,
                response=resp,
                matched_exemplar=best_match["text"],
                reason="semantic_threshold_and_margin_satisfied"
            )

        return SemanticRouteResult(
            matched=False,
            route="rag",
            score=best_pos_score,
            contrast_score=best_contrast_score,
            reason=f"score_{best_pos_score:.3f}_below_threshold_{threshold}_or_margin_{margin:.3f}"
        )


def get_semantic_router() -> SemanticRouter:
    """Returns singleton instance of SemanticRouter."""
    return SemanticRouter.get_instance()
