"""Release Notes Generator from Commits (AI-43): Streamlit + Groq + Pandas."""
import os

import streamlit as st
from dotenv import load_dotenv

import core

load_dotenv()
st.set_page_config(page_title="Release Notes Generator", page_icon="📝", layout="wide")


def get_secret(name, default=None):
    try:
        if name in st.secrets:
            return st.secrets[name]
    except Exception:  # no secrets.toml when running locally with .env
        pass
    return os.getenv(name, default)


st.title("📝 Release Notes Generator from Commits")
file = st.file_uploader("Upload commits CSV", type=["csv"])
if file is None:
    st.info("Upload a CSV such as data/commits.csv to begin.")
    st.stop()

try:
    df = core.load_commits(file)
except ValueError as e:
    st.error(str(e))
    st.stop()

st.subheader("Preview")
st.dataframe(df, use_container_width=True, hide_index=True)

tag = st.selectbox("Release tag", sorted(df["release_tag"].unique(), key=core.version_key))
commits, merges = core.filter_release(df, tag)
c1, c2, c3 = st.columns(3)
c1.metric("Commits (no merges)", len(commits))
c2.metric("Merge commits dropped", merges)
c3.metric("Files changed", int(commits["files_changed"].sum()))
if commits.empty:
    st.warning("This release has no commits after removing merges.")
    st.stop()

key = (file.file_id, tag)
if st.button("Generate release notes", type="primary"):
    api_key = get_secret("GROQ_API_KEY")
    if not api_key:
        st.error("GROQ_API_KEY is missing. Add it to .env or Streamlit Secrets.")
        st.stop()
    model = get_secret("GROQ_MODEL", core.DEFAULT_MODEL)
    try:
        with st.spinner("Calling Groq..."):
            st.session_state.result = (key, core.generate(core.make_llm(api_key, model), commits, tag))
    except core.AIError as e:
        st.error(str(e))
    except Exception as e:  # network, auth, rate limit, retired model
        st.error(f"Groq API request failed ({type(e).__name__}). Check the key, model name and rate limit.")

saved = st.session_state.get("result")
if not saved or saved[0] != key:
    st.stop()
result = saved[1]

for warning in result["warnings"]:
    st.warning(warning)

st.subheader("Category breakdown")
st.bar_chart(core.category_counts(result["classified"]))
st.dataframe(result["classified"][["commit_hash", "category", "message"]],
             use_container_width=True, hide_index=True)

user_tab, tech_tab = st.tabs(["User notes", "Technical changelog"])
for tab, field, label in ((user_tab, "user_md", "user_notes"), (tech_tab, "tech_md", "changelog")):
    with tab:
        st.markdown(result[field])
        st.download_button(f"Download {label}.md", result[field],
                           file_name=f"{label}_{tag}.md", mime="text/markdown")
