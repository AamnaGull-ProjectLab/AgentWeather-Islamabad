"""Serve the same responsive dashboard used by the offline export."""

import streamlit as st
from dashboard import render

st.set_page_config(page_title="Islamabad · AgentWeather", layout="wide")
st.markdown(
    "<style>.block-container{padding:1rem 1.5rem 0}header{visibility:hidden}</style>",
    unsafe_allow_html=True,
)
st.iframe(render(), height="content", alt="Islamabad weather and agent activity")
