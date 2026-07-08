import os
from google import genai
from dotenv import load_dotenv

load_dotenv()
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

def generate_daily_report(facility_data: dict, language: str = "en") -> str:
    lang_instruction = "Hindi" if language == "hi" else "English"

    prompt = f"""
You are briefing a health facility administrator. Here is today's raw operational data:
{facility_data}

Write a short, prioritized briefing in {lang_instruction}:
1. Identify the SINGLE most urgent issue this facility faces right now (if any)
2. Explain WHY it's urgent, using the specific numbers given
3. Suggest one concrete action
4. Briefly mention secondary issues only if relevant, without giving them equal weight

Keep it under 120 words. Be direct and specific, not generic. Do not use markdown formatting.
"""

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt
    )
    return response.text