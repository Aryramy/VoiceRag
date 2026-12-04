import sys
import os
import asyncio
import time
import json

# Ensure project root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# Ensure stdout uses UTF-8 encoding
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from langchain_core.messages import HumanMessage
from app.config import settings
from app.core.database import init_db_sync, save_chat_message
from app.graph.workflow import graph

SESSION_ID = "qa-multi-turn-eval-2026"

TEST_TURNS = [
    {
        "turn": 1,
        "language": "ar",
        "query": "كم يوم عمل يستغرق تصميم التقارير السنوية والمطبوعات؟",
        "expected_desc": "10-12 business days in Arabic for Reports / Publications",
        "check": lambda ans, lang: lang == "ar" and any(k in ans for k in ["10", "12", "١٠", "١٢"]) and any(k in ans for k in ["عمل", "أيام", "يوم"])
    },
    {
        "turn": 2,
        "language": "ar",
        "query": "ما هي المتطلبات الأساسية للبدء في تصميم العروض التقديمية والإنفوجرافيك؟",
        "expected_desc": "Finalized text and data required in Arabic",
        "check": lambda ans, lang: lang == "ar" and any(k in ans for k in ["النصوص", "بيانات", "نص", "البيانات", "معتمد", "نهائية"])
    },
    {
        "turn": 3,
        "language": "ar",
        "query": "إذا أردت تغطية تصوير لفعالية، قبل كم يوم يجب أن أقدم الطلب؟",
        "expected_desc": "At least 2-3 business days prior in Arabic for Photography",
        "check": lambda ans, lang: lang == "ar" and any(k in ans for k in ["2", "3", "٢", "٣", "يومين", "ثلاثة", "ثلاث"]) and any(k in ans for k in ["أيام", "يوم", "عمل"])
    },
    {
        "turn": 4,
        "language": "en",
        "query": "What is the completion time for Agenda / Invitations?",
        "expected_desc": "2-3 business days in English (verifying it does not say 1 business day for Media Invitations)",
        "check": lambda ans, lang: lang == "en" and ("2-3" in ans or "2 to 3" in ans or "2–3" in ans) and not ("1 business day" in ans.lower() or "1 day" in ans.lower())
    },
    {
        "turn": 5,
        "language": "en",
        "query": "How many business days does it take to design annual reports and publications?",
        "expected_desc": "10-12 business days in English (verifying it does not repeat the Arabic response from Turn 1)",
        "check": lambda ans, lang: lang == "en" and ("10-12" in ans or "10 to 12" in ans or "10–12" in ans) and ("business day" in ans.lower() or "days" in ans.lower())
    },
    {
        "turn": 6,
        "language": "en",
        "query": "If I want photography coverage for an event, how many days in advance must I submit the request?",
        "expected_desc": "2-3 business days prior in English",
        "check": lambda ans, lang: lang == "en" and ("2-3" in ans or "2 to 3" in ans or "2–3" in ans) and ("day" in ans.lower() or "advance" in ans.lower() or "prior" in ans.lower())
    }
]

async def run_evaluation():
    init_db_sync()
    print(f"================================================================================")
    print(f"Starting 6-Turn Sequential Multi-Turn Evaluation on Session: {SESSION_ID}")
    print(f"================================================================================\n")

    api_key = settings.effective_llm_api_key
    config = {
        "configurable": {
            "thread_id": SESSION_ID,
            "api_key": api_key,
            "openrouter_key": api_key
        }
    }

    all_results = []

    for t_spec in TEST_TURNS:
        turn_num = t_spec["turn"]
        raw_query = t_spec["query"]
        expected_desc = t_spec["expected_desc"]
        
        print(f"--- Turn {turn_num} ---")
        print(f"Query: {raw_query}")
        print(f"Expected: {expected_desc}")

        req_id = f"test_{SESSION_ID}_turn_{turn_num}_{int(time.time()*1000)}"

        # 1. Save incoming user message to SQLite (matches handle_chat)
        await save_chat_message(SESSION_ID, "user", raw_query)

        # 2. Invoke LangGraph workflow
        initial_state = {
            "raw_query": raw_query,
            "question": raw_query,
            "translated_query": "",
            "rewritten_query": "",
            "messages": [HumanMessage(content=raw_query)],
            "session_id": SESSION_ID,
            "request_id": req_id
        }

        t_start = time.perf_counter()
        result = await graph.ainvoke(initial_state, config=config)
        elapsed = time.perf_counter() - t_start

        final_answer = result.get("final_answer", "")
        detected_lang = result.get("detected_language", "")
        translated_query = result.get("translated_query", "")
        retrieved_docs = result.get("retrieved_context", [])
        citations = result.get("citations", [])

        # 3. Save agent response to SQLite (matches handle_chat)
        citations_json = json.dumps(citations) if citations else "[]"
        await save_chat_message(SESSION_ID, "agent", final_answer, citations_json)

        # 4. Check criteria
        passed = t_spec["check"](final_answer, detected_lang)

        turn_data = {
            "turn": turn_num,
            "query": raw_query,
            "expected": expected_desc,
            "detected_language": detected_lang,
            "translated_query": translated_query,
            "retrieved_chunk_count": len(retrieved_docs),
            "retrieved_chunks": [
                {
                    "id": d.get("id"),
                    "source_file": d.get("source_file"),
                    "score": d.get("score"),
                    "snippet": (d.get("text") or "")[:150].replace("\n", " ") + "..."
                }
                for d in retrieved_docs[:3]
            ],
            "response": final_answer,
            "execution_time_sec": round(elapsed, 2),
            "passed": passed
        }
        all_results.append(turn_data)

        print(f"Language Detected: {detected_lang}")
        print(f"Translated Query: {translated_query}")
        print(f"Retrieved Chunks Count: {len(retrieved_docs)}")
        print(f"Response: {final_answer}")
        print(f"Execution Time: {elapsed:.2f}s")
        print(f"Validation Passed: {passed}")
        print("-" * 50 + "\n")

    summary_passed = sum(1 for r in all_results if r["passed"])
    print("================================================================================")
    print(f"Evaluation Summary: {summary_passed}/{len(TEST_TURNS)} Passed")
    print("================================================================================")
    
    # Save structured output to a json file for archiving
    with open("tests/qa_6turn_results.json", "w", encoding="utf-8") as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)
    print(f"Saved complete run data to tests/qa_6turn_results.json")

    return all_results

if __name__ == "__main__":
    asyncio.run(run_evaluation())
