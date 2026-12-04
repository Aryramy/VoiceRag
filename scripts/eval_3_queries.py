import time
import json
import uuid
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from app.main import app

def main():
    queries = [
        "what is the response time for urgent SLA?",
        "What is the emergency escalation SLA procedure?",
        "kis condition me request reject ki ja sakti he?",
    ]

    results = []
    print("=== STARTING 3 GROUND-TRUTH QUERIES EVALUATION ===")
    with TestClient(app) as client:
        for idx, q in enumerate(queries, 1):
            session_id = f"eval_gt_{idx}_{uuid.uuid4().hex[:6]}"
            print(f"\n--- Query {idx}: '{q}' (Session: {session_id}) ---")
            t0 = time.perf_counter()
            resp = client.post("/api/chat", json={"session_id": session_id, "message": q})
            elapsed = time.perf_counter() - t0
            print(f"Status: {resp.status_code} in {elapsed:.2f}s")
            if resp.status_code == 200:
                data = resp.json()
                answer = data.get("answer", "")
                citations = data.get("citations", [])
                print(f"Answer:\n{answer}\n")
                print(f"Citations count: {len(citations)}")
                for c_idx, c in enumerate(citations, 1):
                    src = c.get("source_file", "")
                    cid = c.get("chunk_id", "")
                    snippet = c.get("text", "")[:120].replace('\n', ' ')
                    print(f"  [{c_idx}] {src} ({cid[:8]}...): {snippet}...")
                results.append({
                    "query": q,
                    "status": resp.status_code,
                    "elapsed_sec": round(elapsed, 2),
                    "answer": answer,
                    "citations": citations,
                })
            else:
                print(f"Error: {resp.text}")
                results.append({
                    "query": q,
                    "status": resp.status_code,
                    "elapsed_sec": round(elapsed, 2),
                    "error": resp.text,
                })

    with open("eval_3_queries_results.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print("\n=== EVALUATION COMPLETE ===")

if __name__ == "__main__":
    main()
