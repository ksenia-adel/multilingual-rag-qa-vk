"""Helper for start_mac.sh and start_windows.bat (not part of the chatbot itself).

    python setup_helper.py model   download the search model once (about 450 MB)
    python setup_helper.py key     check that the OpenAI key in .env works (one tiny request, about 1 token)

Exit codes of "key": 0 = works, 2 = key rejected or not allowed (enter another key), 3 = could not check
(no internet, limit reached): the chatbot is started anyway. The key is never printed.
"""
import sys


def download_model() -> int:
    from sentence_transformers import SentenceTransformer

    from src.config import EMBEDDING_MODEL_NAME

    SentenceTransformer(EMBEDDING_MODEL_NAME)
    print("OK: otsingumudel on valmis / модель поиска готова / search model is ready")
    return 0


def check_key() -> int:
    from src.config import OPENAI_API_KEY, OPENAI_MODEL

    if not OPENAI_API_KEY or OPENAI_API_KEY.startswith("your_"):
        return 2
    import openai

    client = openai.OpenAI(api_key=OPENAI_API_KEY, max_retries=0, timeout=30.0)
    try:
        client.chat.completions.create(
            model=OPENAI_MODEL, messages=[{"role": "user", "content": "ok"}], max_tokens=1,
        )
    except openai.AuthenticationError:
        print("Võti ei sobi (kontrolli, et kopeerisid kogu võtme) / Ключ не подошёл (проверь, что скопирован весь ключ)")
        return 2
    except openai.PermissionDeniedError:
        print(f"Võtmel puudub luba mudelile {OPENAI_MODEL} / У ключа нет доступа к модели {OPENAI_MODEL}")
        return 2
    except openai.RateLimitError:
        print("OpenAI: limiit või saldo on täis; vastused ei pruugi töötada / лимит или баланс исчерпан, ответы могут не работать")
        return 3
    except Exception as exc:  # no internet, timeouts, service errors
        print(f"Võtit ei saanud kontrollida ({type(exc).__name__}). Kontrolli internetiühendust. / Не удалось проверить ключ ({type(exc).__name__}). Проверь интернет.")
        return 3
    print("OK: OpenAI võti töötab / ключ OpenAI работает / OpenAI key works")
    return 0


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    if action == "model":
        sys.exit(download_model())
    if action == "key":
        sys.exit(check_key())
    print(__doc__)
    sys.exit(1)
