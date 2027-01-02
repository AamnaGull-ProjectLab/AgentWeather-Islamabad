"""Serve the same responsive dashboard used by the offline export."""

import streamlit as st
from dashboard import render
from snapshot import bundled, newest, published

st.set_page_config(page_title="Islamabad · AgentWeather", layout="wide")
st.markdown(
    "<style>.block-container{padding:1rem 1.5rem 0}header{visibility:hidden}</style>",
    unsafe_allow_html=True,
)


@st.cache_data(ttl=120, show_spinner=False)
def fetch():
    return published()


@st.fragment(run_every="5m")
def forecast():
    remote = fetch()
    latest = newest(bundled(), remote, st.session_state.get("previous"))
    st.session_state["previous"] = latest
    if remote is None and latest:
        st.caption("GitHub refresh unavailable. Showing the last saved forecast.")
    if latest is None:
        st.warning("No complete forecast available. Showing a historical replay.")
    st.iframe(render(latest), height="content", alt="Islamabad weather and agent activity")


forecast()
