from openai import OpenAI
import re

from .config import (
    ANTHROPIC_API_KEY, ANTHROPIC_MODEL, LLM_API_KEY, LLM_API_KEY_NAME, LLM_PROVIDER,
    OPENAI_API_KEY, OPENAI_MODEL, SIMILARITY_THRESHOLD, TOP_K,
)
from .language import detect_language, not_found_message, response_language, language_error_message
from .vector_store import VectorStore
from .courses import resolve_course_codes, COURSE_ALIASES


SYSTEM_PROMPT = """
You are a multilingual FAQ assistant for Virumaa College.
Answer only using the provided context.
Do not use general knowledge.
If the context does not contain the answer, say that the answer was not found in the knowledge base.
The context may be in a different language than the question.
If the context contains relevant information, translate and summarize it in the user's language.
Do not say the answer was not found only because the context is written in another language.
Use the recent conversation only to understand follow-up questions and references.
Do not use the recent conversation as a source of factual information.
For follow-up questions, resolve pronouns and short references from the recent conversation before reading the context.
If the context contains a numeric value, date, requirement, condition, or threshold related to the question, use it in the answer.
Only say the answer was not found after checking all provided context carefully.
Answer in the same language as the user question.
Keep official names exactly as they appear in the source context.
Do not translate course names, subject names, module names, document titles, institution names, or codes.
If useful, you may explain an official name in the user's language after the original name.
Keep the answer concise and practical.
""".strip()


NOT_FOUND_MARKERS = (
    "answer was not found",
    "not found in the knowledge base",
    "vastust ei leitud",
    "ei leitud teadmistebaasist",
    "ответ не найден",
    "не найден в базе знаний",
    "ei leitud teavet",
    "ei leidu teavet",
    "ei leitud vastust",
    "kontekstis ei ole mainitud",
    "kontekstis puudub",
    "в контексте не указано",
    "в контексте не указана",
    "ответа на ваш вопрос в базе знаний не найдено",
    "the context does not contain",
    "no information was found",
)
ABSTENTION_HEURISTIC_VERSION = "sentence-refusal-v2"


class GenerationResponseError(ValueError):
    def __init__(self, message, record):
        super().__init__(message)
        self.record = record


class AnswerLanguageError(ValueError):
    """A bounded language-correction attempt failed; this is not missing evidence."""


class RAG:
    def __init__(self, vector_store: VectorStore):
        self.vector_store = vector_store

    def answer(self, question: str, chat_history: list[dict] | None = None,
               document_language: str | None = None) -> dict:
        language = detect_language(question)
        # An explicit subject makes the question independent of earlier answers.
        if resolve_course_codes(question):
            chat_history = None
        search_query = self.build_search_query(question, chat_history)
        chunks = self.vector_store.query(search_query, TOP_K, document_language=document_language)
        best_score = (chunks[0]["similarity"] or 0.0) if chunks else 0.0

        if not chunks or best_score < SIMILARITY_THRESHOLD:
            return {
                "answer": not_found_message(language),
                "language": language,
                "answer_found": False,
                "top_score": best_score,
                "chunks": chunks,
                "source_chunks": [],
                "relevant_chunk_id": self.relevant_chunk_id(chunks),
                "answer_status": "no_matching_chunks" if not chunks else "below_similarity_threshold",
            }

        try:
            return self._answer_from_context(question, language, chunks, chat_history, best_score)
        except AnswerLanguageError:
            return {"answer": language_error_message(language), "language": language,
                    "answer_found": False, "top_score": best_score, "chunks": chunks,
                    "source_chunks": [], "relevant_chunk_id": self.relevant_chunk_id(chunks),
                    "answer_status": "answer_language_error"}

    def _answer_from_context(self, question, language, chunks, chat_history, best_score):
        answer = self.generate(question, language, chunks, chat_history)
        if self.is_not_found_answer(answer):
            retry_answer = self.generate(question, language, chunks, chat_history, force_context_answer=True)
            if not self.is_not_found_answer(retry_answer):
                return {
                    "answer": retry_answer,
                    "language": language,
                    "answer_found": True,
                    "top_score": best_score,
                    "chunks": chunks,
                    "source_chunks": self.source_chunks(chunks),
                    "relevant_chunk_id": self.relevant_chunk_id(chunks),
                }

            return {
                "answer": not_found_message(language),
                "language": language,
                "answer_found": False,
                "top_score": best_score,
                "chunks": chunks,
                "source_chunks": [],
                "relevant_chunk_id": self.relevant_chunk_id(chunks),
                "answer_status": "model_abstained",
            }

        return {
            "answer": answer,
            "language": language,
            "answer_found": True,
            "top_score": best_score,
            "chunks": chunks,
            "source_chunks": self.source_chunks(chunks),
            "relevant_chunk_id": self.relevant_chunk_id(chunks),
        }

    @staticmethod
    def is_not_found_answer(answer: str) -> bool:
        # Conservative heuristic: mixed factual answers remain available for review.
        sentences = [s.strip().casefold() for s in re.split(r"(?<=[.!?])\s+|\n+", answer) if s.strip()]
        return bool(sentences) and all(
            any(marker in sentence for marker in NOT_FOUND_MARKERS)
            and not re.search(r"\b(but|however|но|однако|kuid|aga)\b", sentence)
            for sentence in sentences
        )

    @staticmethod
    def source_chunks(chunks: list[dict]) -> list[dict]:
        if not chunks:
            return []

        # Show the documents actually provided, not just the first search hit.
        return chunks

    @staticmethod
    def relevant_chunk_id(chunks: list[dict]) -> str | None:
        return chunks[0]["id"] if chunks else None

    @staticmethod
    def build_search_query(question: str, chat_history: list[dict] | None) -> str:
        if not chat_history or resolve_course_codes(question):
            return question
        previous = next((m["content"] for m in reversed(chat_history) if m.get("role") == "user"), "")
        # Prefer the latest explicit subject across a chain of follow-up questions.
        for message in reversed(chat_history):
            if message.get("role") == "user":
                codes = resolve_course_codes(message["content"])
                if codes:
                    return f"{' '.join(codes)}\n{question}"
        return f"{previous}\ncurrent question: {question}" if previous else question

    @staticmethod
    def format_chat_history(chat_history: list[dict] | None) -> str:
        if not chat_history:
            return "No previous conversation."

        return "\n".join(
            f"{message['role']}: {message['content']}"
            for message in chat_history
            if message.get("role") in {"user", "assistant"}
        )

    def generate(
        self,
        question: str,
        language: str,
        chunks: list[dict],
        chat_history: list[dict] | None = None,
        force_context_answer: bool = False,
    ) -> str:
        if not LLM_API_KEY:
            return f"{LLM_API_KEY_NAME} is missing. Add it to the .env file."

        identity = resolve_course_codes(self.build_search_query(question, chat_history))
        names = [alias for aliases in COURSE_ALIASES.values() for alias in aliases]
        names.extend(c['metadata'].get('title', '') for c in chunks)
        for attempt in range(2):
            record = self.generate_record(question, language, chunks, chat_history, force_context_answer,
                                          course_identity=identity, enforce_output_language=True,
                                          language_correction=bool(attempt))
            detected = response_language(record['answer'], names)
            if detected is None or detected == language:
                return record['answer']
        raise AnswerLanguageError('Generated answer remained in a different language after correction.')

    @staticmethod
    def format_context(chunks: list[dict]) -> str:
        return "\n\n".join(
            f"[Source {index}]\n"
            f"Title: {chunk['metadata'].get('title')}\n"
            f"Category: {chunk['metadata'].get('category')}\n"
            f"URL: {chunk['metadata'].get('source_url')}\n"
            f"Page: {chunk['metadata'].get('page') or 'N/A'}\n"
            f"Text: {chunk['text']}"
            for index, chunk in enumerate(chunks, start=1)
        )

    def generation_messages(self, question, language, chunks, chat_history=None, force_context_answer=False,
                            course_identity=None, enforce_output_language=False, language_correction=False):
        context = self.format_context(chunks)
        extra_instruction = self.retry_instruction(force_context_answer)
        if course_identity:
            extra_instruction += (
                "\nCourse identity resolved from the question or course-name catalogue: "
                + ", ".join(course_identity)
                + ". A translated course name can refer to this same code. "
                "This identifies the subject only; all facts must still be supported by the context."
            )
        user_prompt = f"""
Question language: {language}

Extra instruction:
{extra_instruction}

Recent conversation:
{self.format_chat_history(chat_history)}

Context:
{context}

Question:
{question}
""".strip()

        system_prompt = SYSTEM_PROMPT
        if enforce_output_language:
            language_name = {'et': 'Estonian', 'en': 'English', 'ru': 'Russian'}[language]
            system_prompt += (
                f'\nRequired response language for this request: {language_name} ({language}). '
                'Write all explanatory prose in this language, regardless of the language of the sources or history. '
                'Translate supported facts. Preserve only official names, course codes and quoted titles as needed.'
            )
            if language_correction:
                system_prompt += f'\nThe previous attempt used the wrong language. Answer strictly in {language_name} now, using the supplied evidence.'
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

    def generate_record(self, question, language, chunks, chat_history=None, force_context_answer=False,
                        course_identity=None, enforce_output_language=False, language_correction=False) -> dict:
        if not LLM_API_KEY:
            raise ValueError(f"{LLM_API_KEY_NAME} is missing. Add it to the .env file.")
        messages = self.generation_messages(question, language, chunks, chat_history, force_context_answer,
                                            course_identity, enforce_output_language, language_correction)
        if LLM_PROVIDER == "claude":
            call = self.call_claude(messages)
        else:
            call = self.call_openai(messages)
        answer = call.pop("answer")
        record = {
            "answer": answer.strip() if answer else None, "messages": messages,
            **call,
            "cost": None,
            "course_identity": course_identity or [],
            "output_language_constraint": language if enforce_output_language else None,
            "language_correction": language_correction,
        }
        if not answer or not answer.strip():
            raise GenerationResponseError("Generation returned an empty answer.", record)
        return record

    @staticmethod
    def call_openai(messages: list[dict]) -> dict:
        client = OpenAI(api_key=OPENAI_API_KEY, max_retries=0, timeout=90.0)
        response = client.chat.completions.create(model=OPENAI_MODEL, messages=messages, temperature=0)
        choice = response.choices[0] if response.choices else None
        return {
            "answer": choice.message.content if choice else None,
            "provider": "openai",
            "requested_model": OPENAI_MODEL, "response_model": response.model,
            "usage": response.usage.model_dump() if response.usage else None,
            "system_fingerprint": getattr(response, "system_fingerprint", None),
            "response_id": getattr(response, "id", None),
            "finish_reason": getattr(choice, "finish_reason", None),
            "temperature": 0,
        }

    @staticmethod
    def call_claude(messages: list[dict]) -> dict:
        import anthropic  # imported here so an OpenAI-only installation does not need the package

        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        turns = [m for m in messages if m["role"] != "system"]
        client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY, max_retries=0, timeout=90.0)
        # No temperature: Claude Haiku 5.5 does not accept the parameter, the API default is used.
        # max_tokens 2048 (the experiment used 1024, which cut off a few long answers).
        response = client.messages.create(model=ANTHROPIC_MODEL, max_tokens=2048, system=system, messages=turns)
        answer = "".join(b.text for b in response.content if getattr(b, "type", None) == "text")
        usage = response.usage
        return {
            "answer": answer,
            "provider": "anthropic",
            "requested_model": ANTHROPIC_MODEL, "response_model": response.model,
            "usage": {"prompt_tokens": usage.input_tokens, "completion_tokens": usage.output_tokens,
                      "total_tokens": usage.input_tokens + usage.output_tokens},
            "system_fingerprint": None,
            "response_id": response.id,
            "finish_reason": response.stop_reason,
            "temperature": None,
        }

    @staticmethod
    def retry_instruction(force_context_answer: bool) -> str:
        if not force_context_answer:
            return "Use the context normally."

        return (
            "Re-check the provided sources for evidence that answers this exact question. "
            "A similar topic or a different course is not sufficient evidence. "
            "If the requested fact is still absent, say the answer was not found."
        )
