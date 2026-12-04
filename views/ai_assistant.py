from typing import Any
import streamlit as st
from services.gemini_service import GeminiService

QUICK_PROMPTS = [
    "Can I complete this trip within my current budget?",
    "Suggest affordable vegetarian restaurants for my destination.",
    "What should I pack based on my destination and weather?",
    "Suggest a better itinerary for rainy weather.",
]


def render_ai_assistant_page(state: dict[str, Any], gemini_service: GeminiService) -> None:
    st.header("AI Travel Chatbot")
    messages: list[dict[str, str]] = state.setdefault("chat_messages", [])

    st.markdown("**Quick Questions:**")
    q_cols = st.columns(len(QUICK_PROMPTS))
    for i, qp in enumerate(QUICK_PROMPTS):
        if q_cols[i].button(qp, key=f"qp_{i}"):
            messages.append({"role": "user", "content": qp})
            with st.spinner("Thinking with Gemini..."):
                reply = gemini_service.chat_with_context(qp, messages, state)
            messages.append({"role": "assistant", "content": reply.get("text", "")})

    for msg in messages:
        with st.chat_message(msg.get("role", "user")):
            st.markdown(msg.get("content", ""))

    user_q = st.chat_input("Ask about hotels, budget trade-offs, packing, or itinerary changes...")
    if user_q:
        messages.append({"role": "user", "content": user_q})
        with st.chat_message("user"):
            st.markdown(user_q)

        with st.chat_message("assistant"):
            with st.spinner("Generating response..."):
                reply = gemini_service.chat_with_context(user_q, messages, state)
            st.markdown(reply.get("text", ""))
        messages.append({"role": "assistant", "content": reply.get("text", "")})