"""Conversation memory: one row per conversation, one row per question.
A user can only load messages from their own conversations."""

import re
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.services.db import get_connection

RECENT = 3   # how many earlier questions, with their answers, are sent to Gemini with each new question

# source numbers like [3] or [3، 5]: they belong to an earlier answer's numbering
OLD_NUMBERS = re.compile(r"\s*\[[\d,،\s]+\]")


def save_conversation(user_id):
    """Save a new conversation for this user and return its id."""
    with get_connection() as conn:
        row = conn.execute(
            "INSERT INTO conversations (user_id) VALUES (%s) RETURNING id",
            (user_id,)).fetchone()
    return row[0]


def save_message(conversation_id, message):
    """Save one question with its answer. message has a value for every column below;
    a call's tokens and time are None when that call did not run."""
    row = dict(message)
    row["conversation_id"] = conversation_id
    row["answer"] = Jsonb(message["answer"])     # saved as JSON

    with get_connection() as conn:
        conn.execute("""
            INSERT INTO messages (
                conversation_id, question, kind, search_text, document_ids, answer,
                input_tokens, output_tokens, answer_seconds,
                rewrite_input_tokens, rewrite_output_tokens, rewrite_seconds,
                seconds
            )
            VALUES (
                %(conversation_id)s, %(question)s, %(kind)s, %(search_text)s, %(document_ids)s, %(answer)s,
                %(input_tokens)s, %(output_tokens)s, %(answer_seconds)s,
                %(rewrite_input_tokens)s, %(rewrite_output_tokens)s, %(rewrite_seconds)s,
                %(seconds)s
            )""", row)


def load_messages(conversation_id, user_id, limit=RECENT):
    """The latest messages of this user's conversation, oldest first.
    The last one's document_ids is the current list. Empty when the conversation is not this user's."""
    with get_connection() as conn:
        rows = conn.cursor(row_factory=dict_row).execute("""
            SELECT m.*
            FROM messages m
            JOIN conversations c ON c.id = m.conversation_id
            WHERE m.conversation_id = %s AND c.user_id = %s
            ORDER BY m.id DESC
            LIMIT %s""", (conversation_id, user_id, limit)).fetchall()
    return list(reversed(rows))


def load_conversations(user_id, limit=20):
    """This user's conversations for the sidebar, latest activity first.
    Titled by the name the user gave it, else by its first question."""
    with get_connection() as conn:
        return conn.cursor(row_factory=dict_row).execute("""
            SELECT c.id,
                   COALESCE(c.title,
                            (SELECT question FROM messages WHERE conversation_id = c.id
                             ORDER BY id LIMIT 1)) AS title,
                   (SELECT MAX(created_at) FROM messages WHERE conversation_id = c.id) AS last_at
            FROM conversations c
            WHERE c.user_id = %s
            ORDER BY last_at DESC NULLS LAST
            LIMIT %s""", (user_id, limit)).fetchall()


def rename_conversation(conversation_id, user_id, title):
    """Give one of this user's conversations a name of their own."""
    with get_connection() as conn:
        conn.execute("UPDATE conversations SET title = %s WHERE id = %s AND user_id = %s",
                     (title, conversation_id, user_id))


def delete_conversation(conversation_id, user_id):
    """Delete one of this user's conversations, with its messages (ON DELETE CASCADE)."""
    with get_connection() as conn:
        conn.execute("DELETE FROM conversations WHERE id = %s AND user_id = %s",
                     (conversation_id, user_id))


def history_text(messages):
    """The earlier questions with what was searched and answered, as text for Gemini.
    The search text carries the full request, so it is not lost after several short follow-ups.
    Without the old source numbers, which would mix with the new ones."""
    text = ""
    for m in messages:
        text += f"Question: {m['question']}\n"
        if m["search_text"]:
            text += f"Searched as: {m['search_text']}\n"

        message = m["answer"]["conditions"]["message"]
        if message:
            text += f"Message: {message}\n"

        reply = m["answer"]["conditions"].get("reply")
        if reply:
            text += f"Answer: {OLD_NUMBERS.sub('', reply)}\n"

        for c in m["answer"]["candidates"]:
            reasons = " ".join(c["reasons"])
            reasons = OLD_NUMBERS.sub("", reasons)
            text += f"- {c['name']} ({c['fit']}): {reasons}\n"

        text += "\n"
    return text or "none"