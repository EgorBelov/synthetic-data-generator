import json
import os
from pathlib import Path

import httpx
from fastapi import HTTPException

from src.core import config

URL = "https://foundation-models.api.cloud.ru/v1/chat/completions"
MODEL = "GigaChat/GigaChat-4-708B-A41"
PROMPTS = Path(__file__).with_name("prompts")


def complete(task, prompt):
    if not config.KEY:
        raise HTTPException(503, "Задайте GIGACHAT_API_KEY и перезапустите сервер")
    instructions = (PROMPTS / f"{task}.md").read_text(encoding="utf-8")
    try:
        with httpx.Client(
            timeout=90, verify=os.getenv("SSL_CERT_FILE") or True
        ) as client:
            reply = client.post(
                URL,
                headers={"Authorization": "Bearer " + config.KEY},
                json={
                    "model": MODEL,
                    "messages": [
                        {"role": "system", "content": instructions},
                        {"role": "user", "content": prompt},
                    ],
                },
            )
            answer = reply.raise_for_status().json()["choices"][0]["message"]["content"]
            return json.loads(answer[answer.index("{") : answer.rindex("}") + 1])
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 429:
            raise HTTPException(
                429, "Cloud.ru ограничил запросы. Повторите позже или проверьте квоту."
            ) from None
        raise HTTPException(
            502, f"Cloud.ru вернул HTTP {status}. Проверьте доступ к модели и ключ API."
        ) from None
    except httpx.RequestError:
        raise HTTPException(
            502, "Не удалось подключиться к Cloud.ru. Проверьте сеть и сертификаты."
        ) from None
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise HTTPException(
            502, "GigaChat не вернул JSON. Попробуйте сократить описание."
        ) from None
