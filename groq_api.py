"""
╔══════════════════════════╗
                Kizora
╚══════════════════════════╝

     @Groq—API—File (Upgraded to Free Multi-Model Mira Router)

  Read @licence File  And @README.md

  Dev: https://t.me/xD3VS
  Updates: https://t.me/BotXCore
  Support: https://t.me/BotXCore
  Donate: https://t.me/BotXCore
"""

import json
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from services.ai_router import PERSONAS, run_agent_turn

app = FastAPI()


def ask_groq(
    query: str,
    uid: int,
    first_name: str = "User",
    username: str = "None",
    history: list = None,
    model: str = None,
    image_data: str = None,
    persona: str = "default",
    chat_id: int = 0,
) -> str:
    model_key = model if model and model.startswith("auto:") else "auto:smart"
    res = run_agent_turn(
        query=query,
        uid=uid,
        first_name=first_name,
        username=username,
        history=history,
        model_key=model_key,
        image_data=image_data,
        persona=persona,
        chat_id=chat_id,
        enable_tools=True,
    )
    return res.get("response", "Error: Unable to generate response.")


@app.get("/")
def teamdev(
    g: str = None,
    uid: int = None,
    first_name: str = "User",
    username: str = "None",
    history: str = None,
    persona: str = "default",
):
    if not g:
        return JSONResponse({"error": "Missing query (?g=)"}, status_code=400)

    parsed_history = []
    if history:
        try:
            parsed_history = json.loads(history)
        except Exception:
            pass

    return {
        "response": ask_groq(
            g,
            uid=uid or 0,
            first_name=first_name,
            username=username,
            history=parsed_history,
            persona=persona,
        )
    }
