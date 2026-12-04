import os
import httpx
from dotenv import load_dotenv

load_dotenv()
api_key = os.getenv("OPENROUTER_API_KEY", "")
base_url = "https://openrouter.ai/api/v1"
headers = {"Authorization": f"Bearer {api_key}"}

payload = {
    "model": "elevenlabs/eleven-v4-turbo",
    "input": "Hello! This is Sarah speaking on OpenRouter.",
    "voice": "sarah"
}
r = httpx.post(f"{base_url}/audio/speech", headers=headers, json=payload, timeout=10.0)
print(f"Voice 'sarah' status: {r.status_code}, bytes: {len(r.content)}")
