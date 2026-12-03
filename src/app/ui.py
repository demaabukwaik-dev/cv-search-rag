"""CV Search UI.   Run:  streamlit run src/app/ui.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))  # project root, for src/ and config
import html
import logging
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import streamlit as st
from google.genai import errors

from src.app.admin_pages import show_dashboard, show_review
from src.enums import Fit, Kind, Role
from src.answer import answer
from src.memory.short_memory import load_messages, load_conversations, rename_conversation, delete_conversation
from src.schemas import Candidate, Conditions
from src.services.db import get_connection
from config import cv_file, settings

LOCAL = ZoneInfo(settings.TIMEZONE)

logging.basicConfig(format="%(asctime)s %(message)s")
logging.getLogger("httpx").setLevel(logging.INFO)   # print every request to Gemini and its status

st.set_page_config(page_title="CV Search", layout="wide")
# each line takes its direction from its first letter: the job description and the message
# no link icon next to headings (it shows on hover)
st.markdown("<style>textarea, [data-testid='stAlert'] p { unicode-bidi: plaintext; text-align: start; }"
            "[data-testid='stHeaderActionElements'] { display: none; }"
            "[data-testid='stAppDeployButton'], .stDeployButton { display: none; }"
            "[data-testid='stSidebar'] [data-testid='stBaseButton-tertiary'] { justify-content: flex-start; text-align: start; }"
            "[data-testid='stSidebar'] [data-testid='stBaseButton-tertiary'] p { unicode-bidi: plaintext; }"
            "[data-testid='stSidebarContent'] { overflow: hidden; }"
            # the conversation list: a row is shaded on hover and when it is the open one;
            # its three dots are soft, and clear on hover
            "[class*='st-key-row-'] { border-radius: 0.6rem; padding: 0.1rem 0.5rem; }"
            "[class*='st-key-row-']:hover, .st-key-row-open { background: rgba(255, 255, 255, 0.1); }"
            "[class*='st-key-row-'] [data-testid='stPopover'] { opacity: 0.35; transition: opacity 0.15s; }"
            "[class*='st-key-row-']:hover [data-testid='stPopover'] { opacity: 1; }"
            "[data-testid='stSidebar'] [data-testid='stPopoverButton'] { border: none; background: transparent;"
            " min-width: 0; min-height: 0; padding: 0 0.25rem; }"
            "[data-testid='stSidebar'] [data-testid='stPopoverButton'] p { white-space: nowrap; overflow: visible; }"
            # the dots keep a fixed small column; the title takes the rest and is the one that shrinks
            "[class*='st-key-row-'] [data-testid='stColumn']:last-child { flex: 0 0 2rem !important; min-width: 2rem; }"
            "[class*='st-key-row-'] [data-testid='stColumn']:first-child { flex: 1 1 0 !important; min-width: 0; }"
            # the sidebar never gets narrower than its usual width
            "[data-testid='stSidebar'] { min-width: 21rem; }"
            # Approve and Reject: soft green and red tints
            "[class*='st-key-approve-'] button { background-color: rgba(34, 197, 94, 0.15); border-color: rgba(34, 197, 94, 0.35); color: #4ADE80; }"
            "[class*='st-key-approve-'] button:hover { background-color: rgba(34, 197, 94, 0.25); border-color: #4ADE80; color: #4ADE80; }"
            "[class*='st-key-reject-'] button { background-color: rgba(239, 68, 68, 0.12); border-color: rgba(239, 68, 68, 0.3); color: #F87171; }"
            "[class*='st-key-reject-'] button:hover { background-color: rgba(239, 68, 68, 0.22); border-color: #F87171; color: #F87171; }"
            "[data-testid='stSidebar'] [data-testid='stPopoverButton'] [data-testid='stIconMaterial'] { display: none; }</style>",
            unsafe_allow_html=True)


def load_users():
    with get_connection() as conn:
        return conn.execute("""
            SELECT u.id, u.name, u.role,
                   array_agg(f.field_name ORDER BY f.field_name)
                       FILTER (WHERE f.field_name IS NOT NULL)
            FROM users u
            LEFT JOIN user_fields uf ON uf.user_id = u.id
            LEFT JOIN fields f ON f.id = uf.field_id
            GROUP BY u.id, u.name, u.role
            ORDER BY u.id
        """).fetchall()


def count_cvs(fields, since):
    """How many ready CVs the search covers in these fields, received since then (None: any time)."""
    with get_connection() as conn:
        return conn.execute("""
            SELECT count(*)
            FROM documents d
            JOIN fields f ON f.id = d.field_id
            WHERE d.status = 'ready' AND f.field_name = ANY(%s)
              AND (%s::timestamptz IS NULL OR d.received_at >= %s)
        """, (list(fields), since, since)).fetchone()[0]


def load_fields():
    with get_connection() as conn:
        return [r[0] for r in conn.execute("SELECT field_name FROM fields ORDER BY field_name").fetchall()]


def bidi(text):
    """Keep each English phrase, and each source list like [2, 1], as one block, so it doesn't jump around
    in Arabic text. The blocks are found in the raw text and escaped afterwards, so "&" is never split from its entity."""
    parts = re.split(r"(\[[\d,\s]+\]|[A-Za-z][A-Za-z0-9 .,+#/&\-]*[A-Za-z0-9])", text)
    return "".join(f"<bdi>{html.escape(p)}</bdi>" if i % 2 else html.escape(p)
                   for i, p in enumerate(parts))


def keep_shown(text, shown):
    """Remove from a reason any source number that is not listed under the card."""
    def fix(similarity):
        kept = []
        for n in re.split(r"[,،]", similarity.group(1)):
            if n.strip() and int(n) in shown:
                kept.append(n.strip())
        if not kept:
            return ""
        return " [" + ", ".join(kept) + "]"

    return re.sub(r"\s*\[([\d,،\s]+)\]", fix, text)

# ---------- sidebar: who is searching ----------
users = load_users()
if not users:
    st.error("No users. Run: sql/seed.sql")
    st.stop()

with st.sidebar:
    st.title("CV Search")
    st.caption("Recruiter assistant")
    user = st.selectbox("Signed in as", users, format_func=lambda u: f"{u[1]} ({u[2]})")

    # another user: start a new conversation
    if st.session_state.get("user_id") != user[0]:
        st.session_state.user_id = user[0]
        st.session_state.pop("conversation_id", None)
        st.session_state.pop("queue", None)

    st.caption("Demo user picker. Real sign-in is out of scope.")

    # the fields this user may search: all for an admin, their own for a recruiter
    is_admin = user[2] == Role.ADMIN
    allowed = load_fields() if is_admin else (user[3] or [])
    # the filters together in one folded box. Its title stays the same: a title that changes
    # makes Streamlit draw a new box, closed, after every click inside it
    with st.expander("Filters"):

        st.markdown("**Fields**")
        fields = []
        for field in allowed:
            if st.checkbox(field, value=True, key=f"field-{user[0]}-{field}"):
                fields.append(field)
        # only CVs received recently: by when they arrived on Drive
        received = st.selectbox("Received", ["Any time", "Last 7 days", "Last 30 days"], key="received")
    days = {"Any time": None, "Last 7 days": 7, "Last 30 days": 30}[received]
    since = datetime.now(LOCAL) - timedelta(days=days) if days else None

    st.caption(f"{len(fields)} of {len(allowed)} fields · {received} · {count_cvs(fields, since)} CVs")

    if st.button("New conversation"):
        st.session_state.pop("conversation_id", None)
        st.session_state.pop("queue", None)

    # this user's earlier conversations, latest first, under Today / Yesterday / Last week / Older
    # in a box of its own that scrolls, down to the bottom of the page, so the rest of the sidebar stays in place
    with st.container(height=380, border=True):
        today = datetime.now(LOCAL).date()
        shown_group = None
        for c in load_conversations(user[0]):
            if c["last_at"] is None:
                continue                      # a conversation with no saved question

            days = (today - c["last_at"].astimezone(LOCAL).date()).days
            if days == 0:
                group = "Today"
            elif days == 1:
                group = "Yesterday"
            elif days < 7:
                group = "Last week"
            else:
                group = "Older"
            if group != shown_group:
                st.caption(group)
                shown_group = group

            # click one to go back to it; the open one in bold
            title = c["title"] if len(c["title"]) <= 28 else c["title"][:28] + "..."
            current = c["id"] == st.session_state.get("conversation_id")
            row = st.container(key="row-open" if current else f"row-{c['id']}")   # shaded by the CSS above
            name_column, menu_column = row.columns([5, 1], gap="small", vertical_alignment="center")
            if name_column.button(title, key=f"conversation-{c['id']}", type="tertiary"):
                st.session_state.conversation_id = c["id"]
                st.session_state.pop("queue", None)
                st.rerun()

            # a small menu next to it: rename or delete
            with menu_column.popover("⋯"):
                new_title = st.text_input("Name", value=c["title"], key=f"title-{c['id']}")
                if st.button("Rename", key=f"rename-{c['id']}"):
                    rename_conversation(c["id"], user[0], new_title.strip() or None)
                    st.rerun()
                if st.button("Delete", key=f"delete-{c['id']}", type="primary"):
                    delete_conversation(c["id"], user[0])
                    if current:
                        st.session_state.pop("conversation_id", None)
                        st.session_state.pop("queue", None)
                    st.rerun()

# ---------- the daily review notice: for the admin, once a day, at the same time as the email report ----------
REPORT_TIME = (9, 0)          # hour, minute; same as the n8n report. Set it a minute ahead to test it.


def waiting_count():
    with get_connection() as conn:
        return conn.execute("SELECT count(*) FROM documents WHERE status = 'needs_review'").fetchone()[0]


if is_admin:
    @st.fragment(run_every="20s")
    def daily_notice():
        """Checks the clock every 20 seconds; after the report time, shows the notice once for today."""
        now = datetime.now(LOCAL)
        due = now.replace(hour=REPORT_TIME[0], minute=REPORT_TIME[1], second=0, microsecond=0)
        shown = f"notice-{now.date()}"
        if now >= due and shown not in st.session_state:
            st.session_state[shown] = True
            waiting = waiting_count()
            if waiting:
                st.toast(f"**Daily review report**  \n{waiting} CVs are waiting for review. Open the Review tab.")

    daily_notice()

# ---------- tabs: Review is for the admin only, with the number waiting ----------
tabs = st.tabs(["Search", "Dashboard", "Review"] if is_admin else ["Search", "Dashboard"])

with tabs[1]:
    show_dashboard(is_admin, allowed)

if is_admin:
    with tabs[2]:
        show_review(load_fields())

# ================= Search: the conversation, one question under the other =================
def show_candidate(rank, c, m, nested=False):
    """One candidate card, from a saved message m. nested=True inside an expander:
    Streamlit does not allow an expander inside an expander, so the sources become plain lines there."""
    excerpts = m["answer"]["excerpts"]
    scores = m["answer"]["scores"]
    direction = "rtl" if re.search(r"[؀-ۿ]", m["question"]) else "ltr"   # reasons are in the question's language
    own = next(e for e in excerpts if e["title"] == c.name)   # any part of this candidate's CV
    with st.container(border=True):
        left, right = st.columns([8, 1], vertical_alignment="center")

        # name + fit badge
        badge = {Fit.FULL: ":green-badge[Full match]",
                 Fit.PARTIAL: ":orange-badge[Partial match]",
                 Fit.NONE: ":gray-badge[Not a fit]"}[c.fit]
        left.markdown(f"#### {rank}. {c.name} &nbsp; {badge}")

        # the field, in one quiet line, from the search results
        left.caption(own["field"])

        # similarity, on the right, level with the name
        right.markdown(f"<div style='text-align: center'>"
                       f"<div style='font-size: 1.6rem; font-weight: 500'>{scores.get(c.name) or '—'}</div>"
                       f"<div style='font-size: 0.75rem; opacity: 0.7'>similarity</div></div>",
                       unsafe_allow_html=True)

        # the reasons, one claim per line
        for claim in c.reasons:
            first, *jobs = claim.split("\n")
            st.markdown(f"<div dir='{direction}' style='text-align: start'>• {bidi(keep_shown(first, c.citations))}</div>",
                        unsafe_allow_html=True)
            for job in jobs:
                side = "right" if direction == "rtl" else "left"
                st.markdown(f"<div dir='ltr' style='text-align: {side}; font-size: 0.85rem; opacity: 0.75'>"
                            f"{html.escape(job)}</div>", unsafe_allow_html=True)

        # each source on its own
        for n in c.citations:
            e = excerpts[n - 1]
            label = f"[{n}] {e['section'] or 'Excerpt'} · page {e['page']} · {e['filename']}"
            if nested:
                st.caption(label)
            else:
                with st.expander(label):
                    st.markdown(f"<div style='white-space: pre-wrap'>{html.escape(e['context'])}</div>",
                                unsafe_allow_html=True)

        pdf = cv_file(own["drive_file_id"], own["filename"])
        st.download_button("Open CV (PDF)", pdf.read_bytes(), file_name=pdf.name, key=f"pdf-{m['id']}-{c.name}")


def show_answer(m, latest):
    """One saved answer. The latest is open; the older ones are folded into one line."""
    filters = Conditions(**m["answer"]["conditions"])
    candidates = [Candidate(**c) for c in m["answer"]["candidates"]]
    excerpts = m["answer"]["excerpts"]
    direction = "rtl" if re.search(r"[؀-ۿ]", m["question"]) else "ltr"   # the written answer is in the question's language

    # how the question was understood, in one quiet line
    used = {k: v for k, v in filters.model_dump().items() if v and k not in ("message", "reply")}

    if m["kind"] == Kind.FOLLOW_UP and m["search_text"]:
        searched = f"no search, checked as `{m['search_text']}`"
    elif m["search_text"]:
        searched = f"searched as `{m['search_text']}`"
    else:
        searched = "no search, the same candidates"

    st.caption(f"{m['kind']} · {searched} · conditions: "
               + (", ".join(f"{k} = {v}" for k, v in used.items()) or "none")
               + f" · {m['seconds']} s")

    if filters.message:
        st.info(filters.message)

    # a written answer: the paragraph, then each source it cites
    if filters.reply and not filters.message:
        st.markdown(f"<div dir='{direction}' style='text-align: start'>{bidi(filters.reply)}</div>",
                    unsafe_allow_html=True)

        cited = []
        for group in re.findall(r"\[([\d,،\s]+)\]", filters.reply):     # [3] or [3, 5]
            for n in re.split(r"[,،]", group):
                if not n.strip():
                    continue
                n = int(n)
                if n not in cited and 0 < n <= len(excerpts):
                    cited.append(n)

        for n in cited:
            e = excerpts[n - 1]
            with st.expander(f"[{n}] {e['title']} · {e['section'] or 'Excerpt'} · page {e['page']}"):
                st.markdown(f"<div style='white-space: pre-wrap'>{html.escape(e['context'])}</div>",
                            unsafe_allow_html=True)
        return

    # full and partial matches first; the rest folded away, each with its reason
    fits = [c for c in candidates if c.fit != Fit.NONE]
    not_fits = [c for c in candidates if c.fit == Fit.NONE]

    if not latest:
        names = ", ".join(f"{c.name} ({c.fit})" for c in fits) or "no matching candidates"
        with st.expander(names):
            for rank, c in enumerate(fits + not_fits, start=1):
                show_candidate(rank, c, m, nested=True)
        return

    if not fits and not filters.message:
        st.write("No matching candidates.")
    for rank, c in enumerate(fits, start=1):
        show_candidate(rank, c, m)

    if not_fits:
        with st.expander(f"Checked but not a fit ({len(not_fits)})"):
            for rank, c in enumerate(not_fits, start=len(fits) + 1):
                show_candidate(rank, c, m, nested=True)





def show_question(text):
    """One question bubble, right to left when it is Arabic."""
    with st.chat_message("user"):
        st.markdown(f"<div dir='auto' style='text-align: start'>{html.escape(text)}</div>",
                    unsafe_allow_html=True)


with tabs[0]:
    # questions sent and not answered yet, oldest first. Sending a question while another is
    # being answered restarts the page, so a question leaves this list only once it is saved.
    queue = st.session_state.setdefault("queue", [])

    # the conversation so far, from the database
    conversation_id = st.session_state.get("conversation_id")
    messages = load_messages(conversation_id, user[0], limit=100) if conversation_id else []

    # the conversation first, so the box where the question is typed always stays under it
    chat = st.container()

    question = st.chat_input("Describe the job, or ask about these candidates")
    if question and question.strip():
        queue.append(question.strip())

    with chat:
        for i, m in enumerate(messages):
            show_question(m["question"])
            with st.chat_message("assistant"):
                show_answer(m, latest=i == len(messages) - 1)

        # an empty conversation: what the system does
        if not messages and not queue:
            st.markdown("### Find the right candidate")
            st.caption("Describe the job in your own words, in Arabic or English. "
                       "Then ask about the candidates, compare them, or ask for more.")

    if queue:
        if not fields:
            st.warning("Choose at least one field.")
            st.stop()

        # the question being answered, then the ones waiting behind it
        with chat:
            show_question(queue[0])
            reply_box = st.chat_message("assistant")
            for waiting in queue[1:]:
                show_question(waiting)
                st.caption("Waiting for the answer above...")

        with reply_box:
            status = st.status("Starting...")

            def on_step(text):
                status.update(label=text)

            try:
                try:
                    st.session_state.conversation_id = answer(
                        queue[0], user[0], tuple(sorted(fields)), on_step=on_step,
                        conversation_id=conversation_id, since=since).conversation_id
                except httpx.TransportError:
                    # often a connection Google already closed while the app sat idle: one more try opens a new one
                    st.session_state.conversation_id = answer(
                        queue[0], user[0], tuple(sorted(fields)), on_step=on_step,
                        conversation_id=conversation_id, since=since).conversation_id
                queue.pop(0)   # answered and saved: right away, before anything can restart the page
            except errors.ClientError as error:
                if error.code != 429:
                    raise
                queue.pop(0)
                status.update(label="Gemini limit reached. Try again in a minute.", state="error")
                st.stop()
            except errors.ServerError:
                queue.pop(0)
                status.update(label="Gemini is busy. Try again in a few seconds.", state="error")
                st.stop()
            except httpx.TransportError:
                queue.pop(0)
                status.update(label="Lost the connection to Gemini. Try again.", state="error")
                st.stop()

        # show the conversation again, with the new answer, and answer the next waiting question
        st.rerun()