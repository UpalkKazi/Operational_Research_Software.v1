"""Left sidebar: saved chats with date, AI tokens and size; autosave and restore."""

from __future__ import annotations

import html
import time
from typing import Any, Dict, List

import streamlit as st

from src.services import history
from src.services.qa import num
from src.services.workspace import Workspace
from src.ui.studio import state

EXTRA_PREFS = ("draft", "alg_text", "alg_fmt", "pg_tab", "view")
EXTRA_STATE = ("alg_models", "tpl_models")
TRANSIENT = ("_result_frames", "upload_outcomes", "le_active_eq", "pending_replace", "dlg_load")


def _extra() -> Dict[str, Any]:
    extra = {k: state.pref(k) for k in EXTRA_PREFS}
    extra.update({k: st.session_state.get(k, {}) for k in EXTRA_STATE})
    return extra


def autosave(force: bool = False) -> None:
    w = state.ws()
    if not history.worth_saving(w):
        return
    sig = history.signature(w)
    if not force and st.session_state.get("_hist_sig") == sig:
        return
    try:
        history.save(w, _extra())
    except Exception as exc:  # a failed save must never break the page
        st.session_state["_hist_error"] = f"Chat history could not be saved: {exc}"
        return
    st.session_state.pop("_hist_error", None)
    st.session_state["_hist_sig"] = sig


def _switch_to(ws: Workspace, extra: Dict[str, Any]) -> None:
    st.session_state["ws"] = ws
    state.set_pref("fmt", "auto")
    for key in EXTRA_PREFS:
        if key in extra:
            state.set_pref(key, extra[key])
    for key in EXTRA_STATE:
        st.session_state[key] = dict(extra.get(key) or {})
    for key in TRANSIENT:
        st.session_state.pop(key, None)
    for model_id in ws.models:
        state.bump_epoch(model_id)
    st.session_state["_hist_sig"] = history.signature(ws)


def new_chat() -> None:
    autosave()
    _switch_to(Workspace(), {"view": "chat", "draft": "", "alg_text": ""})


def open_chat(chat_id: str) -> None:
    if chat_id == state.ws().chat_id:
        return
    autosave()
    try:
        ws, extra = history.load(chat_id)
    except Exception as exc:
        state.flash(f"That chat could not be opened: {exc}", "error")
        return
    _switch_to(ws, extra)


def delete_chat(chat_id: str) -> None:
    history.delete(chat_id)
    if chat_id == state.ws().chat_id:
        _switch_to(Workspace(), {"view": "chat", "draft": "", "alg_text": ""})
    state.flash("Chat deleted.", "success")


def set_open(value: bool) -> None:
    st.session_state["history_open"] = value


# ---------------------------------------------------------------------------
#  Rendering
# ---------------------------------------------------------------------------

def _day_label(ts: float) -> str:
    today = time.localtime()
    day = time.localtime(ts)
    delta = (time.mktime(today[:3] + (0, 0, 0, 0, 0, -1)) - time.mktime(day[:3] + (0, 0, 0, 0, 0, -1))) / 86400
    if delta < 1:
        return "Today"
    if delta < 2:
        return "Yesterday"
    if delta < 7:
        return "Previous 7 days"
    return time.strftime("%B %Y", day)


def _when(ts: float) -> str:
    return time.strftime("%b %d, %I:%M %p", time.localtime(ts)).replace(" 0", " ")


def _details(meta: Dict[str, Any]) -> None:
    tok = meta.get("tokens") or {}
    st.markdown(f"**{html.escape(meta['title'])}**")
    st.caption(f"Started {_when(meta['created'])} · last saved {_when(meta['updated'])}")
    total = tok.get("total_tokens", 0)
    st.markdown(
        f"- **AI tokens:** {total:,}" + (f" ({tok.get('input_tokens', 0):,} in, {tok.get('output_tokens', 0):,} out, "
                                         f"{tok.get('calls', 0)} call{'s' if tok.get('calls', 0) != 1 else ''})" if total else
                                         " — solved without AI")
        + f"\n- **Size on disk:** {history.human_bytes(meta.get('disk_bytes'))}"
        + f"\n- **Memory when open:** about {history.human_bytes(meta.get('memory_bytes'))}"
        + f"\n- **Messages:** {meta.get('messages', 0)} ({meta.get('questions', 0)} questions) · "
          f"**runs:** {meta.get('runs', 0)} · **sweeps:** {meta.get('sweeps', 0)}"
    )
    models: List[Dict[str, Any]] = meta.get("models") or []
    if models:
        st.markdown("**Problems in this chat**")
        for m in models:
            result = f"{m['status']}, objective {num(m['objective'])}" if m.get("status") else "not solved"
            st.markdown(
                f"- **{html.escape(m['name'])}** — {m['class']}, {m['variables']:,} variables × {m['constraints']:,} constraints; "
                f"{result}" + (f" ({m['solver']})" if m.get("solver") else "")
                + f"; {m['revisions']} revision{'s' if m['revisions'] != 1 else ''}; {m.get('tokens', 0):,} tokens"
            )
        st.caption("Opening the chat restores the conversation, each model with its Live Editor edits and revisions, "
                   "the Matrix Form, results and sweeps.")
    row = st.container(horizontal=True)
    row.button("Open", key=f"hist_dopen_{meta['id']}", icon=":material/open_in_new:", on_click=open_chat, args=(meta["id"],))
    row.button("Delete", key=f"hist_del_{meta['id']}", icon=":material/delete:", on_click=delete_chat, args=(meta["id"],))


def _rail() -> None:
    with st.sidebar, st.container(key="hist_rail", gap="small", horizontal_alignment="center"):
        st.button("", key="hist_open_btn", icon=":material/left_panel_open:", on_click=set_open, args=(True,),
                  help="Show chat history", type="tertiary")
        st.button("", key="hist_rail_new", icon=":material/edit_square:", on_click=new_chat,
                  help="New chat", type="tertiary")
        st.button("", key="hist_rail_list", icon=":material/history:", on_click=set_open, args=(True,),
                  help=f"Chat history ({len(history.list_chats())} saved)", type="tertiary")


def render() -> None:
    chosen = st.session_state.get("history_open")
    if chosen is False:
        _rail()
        return
    if chosen is None:
        # The server can't see the screen width: render both and let CSS show the
        # rail on phones and the full list on wider screens until the user picks.
        _rail()
        with st.sidebar, st.container(key="hist_auto_full"):
            _panel()
        return
    with st.sidebar:
        _panel()


def _panel() -> None:
    w = state.ws()
    chats = history.list_chats()
    with st.container(horizontal=True, vertical_alignment="center", key="hist_head"):
        st.markdown("**Chats**")
        st.space("stretch")
        st.button("", key="hist_close", icon=":material/left_panel_close:", on_click=set_open, args=(False,),
                  help="Hide chat history", type="tertiary")
    st.button("New chat", key="hist_new", icon=":material/edit_square:", on_click=new_chat, width="stretch")
    if st.session_state.get("_hist_error"):
        st.caption(st.session_state["_hist_error"])
    if not chats:
        st.caption("Solved problems and questions are saved here automatically, with the AI tokens they used "
                   "(0 when solved without AI) and the space they take.")
        return
    total_tokens = sum((c.get("tokens") or {}).get("total_tokens", 0) for c in chats)
    total_disk = sum(c.get("disk_bytes") or 0 for c in chats)
    st.caption(f"{len(chats)} chat{'s' if len(chats) != 1 else ''} · {total_tokens:,} tokens · "
               f"{history.human_bytes(total_disk)} on disk")
    last_group = None
    for meta in chats:
        group = _day_label(meta.get("updated", 0))
        if group != last_group:
            st.html(f'<div class="ors-hist-group">{html.escape(group)}</div>')
            last_group = group
        active = meta["id"] == w.chat_id
        tokens = (meta.get("tokens") or {}).get("total_tokens", 0)
        with st.container(key=f"hist_item_{meta['id']}", horizontal=True, vertical_alignment="center", gap="small"):
            with st.container(gap=None):
                st.button(meta["title"], key=f"hist_open_{meta['id']}", on_click=open_chat, args=(meta["id"],),
                          type="primary" if active else "tertiary", width="stretch")
                st.html(f'<div class="ors-hist-meta">{_when(meta["updated"])} · '
                        f'<span class="{"tok-zero" if not tokens else "tok"}">{tokens:,} tokens</span> · '
                        f'{history.human_bytes(meta.get("disk_bytes"))}</div>')
            with st.popover("", icon=":material/more_horiz:", help="Details"):
                _details(meta)
