"""tests/test_noise_and_social_gates.py - Exhaustive unit tests for VoiceRag Noise & Social Intent Gating.

Validates:
1. Multilingual text normalization:
   - Preserves Unicode marks ('M', 'Mn', 'Mc', 'Me') for Devanagari (नमस्ते, शुक्रिया, etc.).
   - Strips Arabic tashkeel and tatweel.
   - Normalizes Arabic Alef variants (إأآٱ -> ا), Taa Marbuta (ة -> ه), and Alef Maksura (ى -> ي).
   - Strips Unicode punctuation and symbols (ASCII, Arabic ؟،؛٪, Devanagari ।॥, smart quotes).
2. Gate 1: Noise, phantom hallucinations, repetition loops, tags, hesitation vocables.
   - Drops bracketed/parenthesized non-speech tags ([applause], (cough), [music]).
   - Drops isolated Whisper phantoms (matching post-normalization Arabic like 'شكرا للمشاهده').
   - Drops repetition loops (unique/total < 0.3 for >= 4 words).
   - Drops isolated hesitation vocables ('um', 'uh', 'er', 'hmm', 'mhm').
   - NEVER drops real substantive queries ('Your SLA says 48 hours', 'Thank you', 'hi', 'ok', 'no', 'जी', 'हाँ').
3. Gate 2: Social intent classification:
   - Matches GREETING, GRATITUDE, FAREWELL, ACKNOWLEDGEMENT across EN, HI (Devanagari & Roman), and AR (Native & Roman).
   - Returns None for domain / RAG queries.
4. Confirmation Hijacking Guard:
   - Suppresses ACKNOWLEDGEMENT if last_assistant_message ends with '?' or '؟' or confirmation interrogative.
   - Allows ACKNOWLEDGEMENT if last_assistant_message is a normal statement or None.
5. Social Language Resolver:
   - Correctly detects 'ar', 'hi', or 'en' from script, Roman vocabulary, or sticky fallback.
6. Localized static response selection:
   - Selects high-quality localized templates across intents and languages (Arabic script, Devanagari Hindi, English).
"""

import pytest
from app.core.intents import (
    normalize_transcript,
    is_noise_or_phantom,
    classify_social_intent,
    is_confirmation_prompt,
    detect_social_language,
    select_social_response,
    INTENT_PATTERNS,
    WHISPER_PHANTOMS,
    HESITATION_VOCABLES,
)


# ============================================================================
# 1. Multilingual Normalization Tests
# ============================================================================

class TestNormalization:
    def test_empty_and_whitespace(self):
        assert normalize_transcript("") == ""
        assert normalize_transcript("   ") == ""
        assert normalize_transcript("\t\n  \r\n") == ""
        assert normalize_transcript(None) == ""

    def test_devanagari_combining_marks_preserved(self):
        """CRITICAL: Unicode marks (Mn/Mc/Me) must be preserved for Devanagari matras/halant."""
        assert normalize_transcript("नमस्ते") == "नमस्ते"
        assert normalize_transcript("शुक्रिया") == "शुक्रिया"
        assert normalize_transcript("धन्यवाद") == "धन्यवाद"
        assert normalize_transcript("सुप्रभात!") == "सुप्रभात"
        assert normalize_transcript("हाँ") == "हाँ"
        assert normalize_transcript("नमस्ते, क्या हाल है?") == "नमस्ते क्या हाल है"

    def test_devanagari_danda_punctuation_stripped(self):
        """Devanagari punctuation । and ॥ must be cleanly stripped."""
        assert normalize_transcript("नमस्ते।") == "नमस्ते"
        assert normalize_transcript("पहला वाक्य। दूसरा वाक्य॥") == "पहला वाक्य दूसरा वाक्य"

    def test_arabic_tashkeel_and_tatweel_stripped(self):
        """Arabic harakat/diacritics and tatweel must be removed."""
        # مَرْحَبًا (Marhaban with fat-ha, sukun, and fathatan) -> مرحبا
        assert normalize_transcript("مَرْحَبًا") == "مرحبا"
        # شُكْرًا (Shukran with damma, sukun, fathatan) -> شكرا
        assert normalize_transcript("شُكْرًا") == "شكرا"
        # Tatweel (تـسـلـم -> تسلم)
        assert normalize_transcript("تـــــســـــلـــــم") == "تسلم"

    def test_arabic_letter_normalization(self):
        """Alef variants -> ا, Taa Marbuta -> ه, Alef Maksura -> ي."""
        # Alef variants: إ أ آ ٱ -> ا
        assert normalize_transcript("إلى") == "الي"
        assert normalize_transcript("أهلاً") == "اهلا"
        assert normalize_transcript("آخر") == "اخر"
        assert normalize_transcript("ٱلحمد") == "الحمد"

        # Taa Marbuta: ة -> ه
        assert normalize_transcript("مع السلامة") == "مع السلامه"
        assert normalize_transcript("مشكورة") == "مشكوره"
        assert normalize_transcript("العافية") == "العافيه"

        # Alef Maksura: ى -> ي
        assert normalize_transcript("إلى اللقاء") == "الي اللقاء"
        assert normalize_transcript("علي") == "علي"
        assert normalize_transcript("على") == "علي"

    def test_arabic_punctuation_stripped(self):
        """Arabic question mark (؟), comma (،), semicolon (؛), percent (٪) stripped."""
        assert normalize_transcript("مرحبا، كيف حالك؟") == "مرحبا كيف حالك"
        assert normalize_transcript("شكرا؛ جزيلا٪") == "شكرا جزيلا"

    def test_english_and_latin_normalization(self):
        """Latin characters lowercased, punctuation stripped, whitespace collapsed."""
        assert normalize_transcript("Hello, World!") == "hello world"
        assert normalize_transcript("  Thank   You...  ") == "thank you"
        assert normalize_transcript("“Smart Quotes” & ‘Apostrophes’") == "smart quotes apostrophes"
        assert normalize_transcript("Your SLA says 48 hours.") == "your sla says 48 hours"


# ============================================================================
# 2. Gate 1: Noise, Whisper Phantoms, Vocables, and Loops
# ============================================================================

class TestNoiseAndPhantomGating:
    def test_empty_or_punctuation_only(self):
        assert is_noise_or_phantom("") is True
        assert is_noise_or_phantom("   ") is True
        assert is_noise_or_phantom("...") is True
        assert is_noise_or_phantom("!?!?") is True
        assert is_noise_or_phantom("،؛؟") is True
        assert is_noise_or_phantom("।।॥") is True

    def test_bracketed_and_parenthesized_tags(self):
        """Tags like [applause] or (cough) must be caught BEFORE punctuation stripping."""
        assert is_noise_or_phantom("[applause]") is True
        assert is_noise_or_phantom("[music]") is True
        assert is_noise_or_phantom("[laughter]") is True
        assert is_noise_or_phantom("(cough)") is True
        assert is_noise_or_phantom("(clears throat)") is True
        assert is_noise_or_phantom("  [silence]  ") is True
        assert is_noise_or_phantom(" (snort) ") is True

    def test_whisper_phantoms_english(self):
        assert is_noise_or_phantom("Thank you for watching") is True
        assert is_noise_or_phantom("Thanks for watching!") is True
        assert is_noise_or_phantom("Please subscribe to our channel.") is True
        assert is_noise_or_phantom("Subtitles by") is True

    def test_whisper_phantoms_arabic_normalized(self):
        """Arabic phantoms must match normalized form (e.g. شكرا للمشاهده with ه)."""
        assert is_noise_or_phantom("شكراً للمشاهدة") is True
        assert is_noise_or_phantom("شكرا للمشاهده") is True
        assert is_noise_or_phantom("اشترك في القناة!") is True
        assert is_noise_or_phantom("شكرا لحسن استماعكم") is True

    def test_whisper_phantoms_hindi(self):
        assert is_noise_or_phantom("dekhne ke liye shukriya") is True
        assert is_noise_or_phantom("shukriya dekhne ke liye") is True
        assert is_noise_or_phantom("channel ko subscribe karein") is True

    def test_hesitation_vocables(self):
        """Isolated hesitation sounds must be dropped."""
        assert is_noise_or_phantom("um") is True
        assert is_noise_or_phantom("uh") is True
        assert is_noise_or_phantom("er") is True
        assert is_noise_or_phantom("hmm") is True
        assert is_noise_or_phantom("mhm") is True
        assert is_noise_or_phantom("...um...") is True
        assert is_noise_or_phantom("  uh  ") is True

    def test_repetition_loops(self):
        """Repetition loops where unique / total < 0.3 for >= 4 words."""
        assert is_noise_or_phantom("bye bye bye bye bye") is True
        assert is_noise_or_phantom("the the the the the the") is True
        assert is_noise_or_phantom("yes yes yes yes yes yes yes") is True
        assert is_noise_or_phantom("ha ha ha ha ha ha ha") is True

    def test_real_queries_never_dropped(self):
        """CRITICAL: Real queries and short meaningful answers must NEVER be dropped."""
        assert is_noise_or_phantom("Your SLA says 48 hours") is False
        assert is_noise_or_phantom("Thank you") is False
        assert is_noise_or_phantom("hi") is False
        assert is_noise_or_phantom("ok") is False
        assert is_noise_or_phantom("no") is False
        assert is_noise_or_phantom("जी") is False
        assert is_noise_or_phantom("हाँ") is False
        assert is_noise_or_phantom("What is the reimbursement limit?") is False
        assert is_noise_or_phantom("كيف يمكنني تقديم مطالبة؟") is False
        assert is_noise_or_phantom("mera claim kitne din mein process hoga?") is False
        assert is_noise_or_phantom("good morning") is False


# ============================================================================
# 3. Gate 2: Social Intent Classification
# ============================================================================

class TestSocialIntentClassification:
    def test_greetings(self):
        # English
        assert classify_social_intent(normalize_transcript("Hello!")) == "GREETING"
        assert classify_social_intent(normalize_transcript("Hi there")) == "GREETING"
        assert classify_social_intent(normalize_transcript("Good morning")) == "GREETING"

        # Hindi Devanagari
        assert classify_social_intent(normalize_transcript("नमस्ते")) == "GREETING"
        assert classify_social_intent(normalize_transcript("नमस्कार")) == "GREETING"
        assert classify_social_intent(normalize_transcript("सुप्रभात!")) == "GREETING"

        # Hindi Roman
        assert classify_social_intent(normalize_transcript("namaste")) == "GREETING"
        assert classify_social_intent(normalize_transcript("kaise ho")) == "GREETING"

        # Arabic Native
        assert classify_social_intent(normalize_transcript("مرحبا")) == "GREETING"
        assert classify_social_intent(normalize_transcript("أهلاً وسهلاً")) == "GREETING"
        assert classify_social_intent(normalize_transcript("صباح الخير")) == "GREETING"
        assert classify_social_intent(normalize_transcript("السلام عليكم")) == "GREETING"

        # Arabic Roman
        assert classify_social_intent(normalize_transcript("marhaba")) == "GREETING"
        assert classify_social_intent(normalize_transcript("ahlan wa sahlan")) == "GREETING"

    def test_gratitude(self):
        # English
        assert classify_social_intent(normalize_transcript("Thank you!")) == "GRATITUDE"
        assert classify_social_intent(normalize_transcript("Thanks a lot")) == "GRATITUDE"
        assert classify_social_intent(normalize_transcript("Much appreciated")) == "GRATITUDE"

        # Hindi Devanagari
        assert classify_social_intent(normalize_transcript("धन्यवाद")) == "GRATITUDE"
        assert classify_social_intent(normalize_transcript("शुक्रिया")) == "GRATITUDE"
        assert classify_social_intent(normalize_transcript("बहुत बहुत धन्यवाद!")) == "GRATITUDE"

        # Hindi Roman
        assert classify_social_intent(normalize_transcript("shukriya")) == "GRATITUDE"
        assert classify_social_intent(normalize_transcript("dhanyawad")) == "GRATITUDE"
        assert classify_social_intent(normalize_transcript("bahut shukriya")) == "GRATITUDE"

        # Arabic Native
        assert classify_social_intent(normalize_transcript("شكراً جزيلاً")) == "GRATITUDE"
        assert classify_social_intent(normalize_transcript("مشكورة")) == "GRATITUDE"
        assert classify_social_intent(normalize_transcript("يعطيك العافية")) == "GRATITUDE"
        assert classify_social_intent(normalize_transcript("بارك الله فيك")) == "GRATITUDE"

        # Arabic Roman
        assert classify_social_intent(normalize_transcript("shukran jazilan")) == "GRATITUDE"
        assert classify_social_intent(normalize_transcript("mishkoor")) == "GRATITUDE"

    def test_farewell(self):
        # English
        assert classify_social_intent(normalize_transcript("Goodbye")) == "FAREWELL"
        assert classify_social_intent(normalize_transcript("Bye bye!")) == "FAREWELL"
        assert classify_social_intent(normalize_transcript("See you later")) == "FAREWELL"

        # Hindi Devanagari
        assert classify_social_intent(normalize_transcript("अलविदा")) == "FAREWELL"
        assert classify_social_intent(normalize_transcript("फिर मिलेंगे")) == "FAREWELL"

        # Hindi Roman
        assert classify_social_intent(normalize_transcript("alvida")) == "FAREWELL"
        assert classify_social_intent(normalize_transcript("phir milenge")) == "FAREWELL"

        # Arabic Native
        assert classify_social_intent(normalize_transcript("مع السلامة")) == "FAREWELL"
        assert classify_social_intent(normalize_transcript("إلى اللقاء")) == "FAREWELL"
        assert classify_social_intent(normalize_transcript("في أمان الله")) == "FAREWELL"

        # Arabic Roman
        assert classify_social_intent(normalize_transcript("maasalama")) == "FAREWELL"
        assert classify_social_intent(normalize_transcript("ila al liqa")) == "FAREWELL"

    def test_acknowledgement(self):
        # English
        assert classify_social_intent(normalize_transcript("OK")) == "ACKNOWLEDGEMENT"
        assert classify_social_intent(normalize_transcript("Got it.")) == "ACKNOWLEDGEMENT"
        assert classify_social_intent(normalize_transcript("Understood!")) == "ACKNOWLEDGEMENT"
        assert classify_social_intent(normalize_transcript("Sure")) == "ACKNOWLEDGEMENT"

        # Hindi Devanagari
        assert classify_social_intent(normalize_transcript("हाँ")) == "ACKNOWLEDGEMENT"
        assert classify_social_intent(normalize_transcript("जी")) == "ACKNOWLEDGEMENT"
        assert classify_social_intent(normalize_transcript("ठीक है")) == "ACKNOWLEDGEMENT"
        assert classify_social_intent(normalize_transcript("समझ गया")) == "ACKNOWLEDGEMENT"

        # Hindi Roman
        assert classify_social_intent(normalize_transcript("theek hai")) == "ACKNOWLEDGEMENT"
        assert classify_social_intent(normalize_transcript("samajh gaya")) == "ACKNOWLEDGEMENT"

        # Arabic Native
        assert classify_social_intent(normalize_transcript("تمام")) == "ACKNOWLEDGEMENT"
        assert classify_social_intent(normalize_transcript("حسناً")) == "ACKNOWLEDGEMENT"
        assert classify_social_intent(normalize_transcript("واضح")) == "ACKNOWLEDGEMENT"

        # Arabic Roman
        assert classify_social_intent(normalize_transcript("tamam")) == "ACKNOWLEDGEMENT"
        assert classify_social_intent(normalize_transcript("tayyib")) == "ACKNOWLEDGEMENT"

    def test_domain_queries_return_none(self):
        """Substantive knowledge base questions must not match any social intent."""
        queries = [
            "Your SLA says 48 hours",
            "What is the policy for baggage delay?",
            "Can I get a refund on cancellation?",
            "كم تبلغ قيمة التعويض في حال إلغاء الرحلة؟",
            "kya baggage delay ka claim mil sakta hai?",
            "Tell me about the medical coverage limit",
        ]
        for q in queries:
            norm = normalize_transcript(q)
            assert classify_social_intent(norm) is None, f"Query '{q}' was falsely classified as social intent!"


# ============================================================================
# 4. Confirmation Hijacking Guard Tests
# ============================================================================

class TestConfirmationHijackingGuard:
    def test_interrogative_detection(self):
        assert is_confirmation_prompt("Would you like me to cancel this booking?") is True
        assert is_confirmation_prompt("هل تريد تأكيد الحجز؟") is True
        assert is_confirmation_prompt("We can process the refund now, right") is True
        assert is_confirmation_prompt("kya main aapka claim submit kar doon?") is True
        assert is_confirmation_prompt("shall i proceed") is True
        assert is_confirmation_prompt("sound good") is True

        # Non-interrogatives
        assert is_confirmation_prompt("Your claim has been submitted.") is False
        assert is_confirmation_prompt("Our support SLA is 48 business hours.") is False
        assert is_confirmation_prompt("تم تحديث بيانات وثيقتك بنجاح.") is False
        assert is_confirmation_prompt(None) is False
        assert is_confirmation_prompt("") is False

    def test_acknowledgement_suppressed_on_confirmation_prompt(self):
        """If the assistant asked a question, 'ok' or 'yes' is answering the question, NOT a social turn."""
        last_msg_q = "Would you like me to proceed with filing your claim?"
        norm_ok = normalize_transcript("OK")
        norm_yes = normalize_transcript("Yes")
        norm_haan = normalize_transcript("हाँ")
        norm_tamam = normalize_transcript("تمام")

        # Must return None so downstream dialog/RAG receives the decision
        assert classify_social_intent(norm_ok, last_assistant_message=last_msg_q) is None
        assert classify_social_intent(norm_yes, last_assistant_message=last_msg_q) is None
        assert classify_social_intent(norm_haan, last_assistant_message=last_msg_q) is None
        assert classify_social_intent(norm_tamam, last_assistant_message=last_msg_q) is None

    def test_acknowledgement_retained_on_statement(self):
        """If assistant ended with a normal statement, 'ok' is an acknowledgement turn."""
        last_msg_stmt = "Your claim number is CLM-98421."
        norm_ok = normalize_transcript("OK")
        norm_haan = normalize_transcript("हाँ")

        assert classify_social_intent(norm_ok, last_assistant_message=last_msg_stmt) == "ACKNOWLEDGEMENT"
        assert classify_social_intent(norm_haan, last_assistant_message=last_msg_stmt) == "ACKNOWLEDGEMENT"
        assert classify_social_intent(norm_ok, last_assistant_message=None) == "ACKNOWLEDGEMENT"

    def test_non_acknowledgements_unaffected_by_confirmation_prompt(self):
        """Greetings, gratitudes, and farewells must still be detected even if assistant asked a question."""
        last_msg_q = "Do you want to know more about the policy?"
        assert classify_social_intent(normalize_transcript("Thank you"), last_assistant_message=last_msg_q) == "GRATITUDE"
        assert classify_social_intent(normalize_transcript("Bye"), last_assistant_message=last_msg_q) == "FAREWELL"
        assert classify_social_intent(normalize_transcript("Hello"), last_assistant_message=last_msg_q) == "GREETING"


# ============================================================================
# 5. Social Language Resolver Tests
# ============================================================================

class TestSocialLanguageResolver:
    def test_native_script_detection(self):
        # Arabic script
        assert detect_social_language("مرحبا", "مرحبا") == "ar"
        assert detect_social_language("شكراً جزيلاً", "شكرا جزيلا") == "ar"
        assert detect_social_language("مع السلامة", "مع السلامه") == "ar"

        # Devanagari script
        assert detect_social_language("नमस्ते", "नमस्ते") == "hi"
        assert detect_social_language("धन्यवाद", "धन्यवाद") == "hi"
        assert detect_social_language("अलविदा", "अलविदा") == "hi"

    def test_romanized_vocabulary_detection(self):
        # Hindi Roman
        assert detect_social_language("namaste", "namaste") == "hi"
        assert detect_social_language("bahut shukriya", "bahut shukriya") == "hi"
        assert detect_social_language("phir milenge", "phir milenge") == "hi"

        # Arabic Roman
        assert detect_social_language("marhaba", "marhaba") == "ar"
        assert detect_social_language("shukran jazilan", "shukran jazilan") == "ar"
        assert detect_social_language("maasalama", "maasalama") == "ar"

    def test_english_social_detection(self):
        assert detect_social_language("Hello", "hello") == "en"
        assert detect_social_language("Thank you very much", "thank you very much") == "en"
        assert detect_social_language("Goodbye", "goodbye") == "en"

    def test_neutral_word_sticky_language_fallback(self):
        """Short neutral words ('ok', 'okay', 'sure') inherit conversation sticky_language."""
        assert detect_social_language("ok", "ok", sticky_language="hi") == "hi"
        assert detect_social_language("ok", "ok", sticky_language="ar") == "ar"
        assert detect_social_language("ok", "ok", sticky_language="en") == "en"
        assert detect_social_language("sure", "sure", sticky_language="ar") == "ar"


# ============================================================================
# 6. Localized Static Response Selection Tests
# ============================================================================

class TestSocialResponseSelection:
    @pytest.mark.parametrize("intent", ["GREETING", "GRATITUDE", "FAREWELL", "ACKNOWLEDGEMENT"])
    @pytest.mark.parametrize("lang", ["en", "hi", "ar"])
    def test_templates_exist_and_non_empty(self, intent, lang):
        resp = select_social_response(intent, lang)
        assert isinstance(resp, str)
        assert len(resp) > 5

    def test_arabic_responses_are_arabic_script(self):
        for intent in ["GREETING", "GRATITUDE", "FAREWELL", "ACKNOWLEDGEMENT"]:
            resp = select_social_response(intent, "ar")
            # Verify contains Arabic characters
            assert any("\u0600" <= c <= "\u06FF" for c in resp), f"Response not in Arabic: {resp}"

    def test_hindi_responses_are_devanagari_script(self):
        for intent in ["GREETING", "GRATITUDE", "FAREWELL", "ACKNOWLEDGEMENT"]:
            resp = select_social_response(intent, "hi")
            # Verify contains Devanagari characters
            assert any("\u0900" <= c <= "\u097F" for c in resp), f"Response not in Devanagari: {resp}"

    def test_english_responses_are_ascii_latin(self):
        for intent in ["GREETING", "GRATITUDE", "FAREWELL", "ACKNOWLEDGEMENT"]:
            resp = select_social_response(intent, "en")
            assert all(ord(c) < 128 for c in resp), f"Response contains non-ASCII: {resp}"

    def test_unknown_language_fallback(self):
        """Unknown language code defaults safely to English."""
        resp = select_social_response("GREETING", "fr")
        assert "Hello" in resp or "Hi" in resp or "Greetings" in resp
