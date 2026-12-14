import os
import json
import pandas as pd
import streamlit as st
from dotenv import load_dotenvdir

from groq import Groq

load_dotenv()

st.set_page_config(page_title="Release Notes Generator (AI-43)", layout="wide")

REQUIRED_COLUMNS = ["commit_hash", "author", "date", "message", "files_changed", "release_tag"]
VALID_CATEGORIES = ["Feature", "Fix", "Improvement", "Docs", "Chore"]
MODEL_NAME = "llama-3.3-70b-versatile"


def get_groq_client():
    api_key = None
    try:
        if "GROQ_API_KEY" in st.secrets:
            api_key = st.secrets["GROQ_API_KEY"]
    except Exception:
        pass
    if not api_key:
        api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return None
    return Groq(api_key=api_key)


def load_prompt(filename: str) -> str:
    path = os.path.join("prompts", filename)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def call_groq_json(client: Groq, system_prompt: str, user_payload: str) -> dict:
    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_payload},
        ],
        temperature=0.1,
        response_format={"type": "json_object"},
    )
    content = response.choices[0].message.content
    return json.loads(content)


def validate_hashes(items: list, valid_hashes: set) -> tuple[list, list]:
    verified = []
    rejected = []
    for item in items:
        raw_hashes = item.get("commit_hashes", [])
        if isinstance(raw_hashes, str):
            raw_hashes = [raw_hashes]
        matched = [h.strip() for h in raw_hashes if h.strip() in valid_hashes]
        if matched:
            item_copy = dict(item)
            item_copy["commit_hashes"] = matched
            verified.append(item_copy)
        else:
            rejected.append(item)
    return verified, rejected


def format_user_markdown(release_tag: str, summary: str, items: list) -> str:
    lines = [f"# Release Notes — {release_tag}", "", summary, ""]
    if not items:
        lines.append("_No user-facing features or fixes were included in this release._")
        return "\n".join(lines)

    sections = {}
    for item in items:
        sec = item.get("section", "Updates")
        sections.setdefault(sec, []).append(item)

    for sec, sec_items in sections.items():
        lines.append(f"## {sec}")
        for entry in sec_items:
            hashes_str = ", ".join(f"`{h}`" for h in entry["commit_hashes"])
            lines.append(f"- {entry['note']} ({hashes_str})")
        lines.append("")
    return "\n".join(lines)


def format_tech_markdown(release_tag: str, entries: list) -> str:
    lines = [f"# Technical Changelog — {release_tag}", ""]
    if not entries:
        lines.append("_No technical entries generated._")
        return "\n".join(lines)

    grouped = {}
    for entry in entries:
        cat = entry.get("category", "Chore")
        grouped.setdefault(cat, []).append(entry)

    for cat in VALID_CATEGORIES:
        if cat in grouped:
            lines.append(f"## {cat}")
            for entry in grouped[cat]:
                hashes_str = ", ".join(f"`{h}`" for h in entry["commit_hashes"])
                lines.append(f"- [{hashes_str}] {entry['description']}")
            lines.append("")
    return "\n".join(lines)


st.title("Release Notes Generator from Commits")
st.caption("Upload a commit history CSV, filter by release tag, and generate verified user and technical release notes.")

client = get_groq_client()
if not client:
    st.warning("GROQ_API_KEY not found in `st.secrets` or `.env`. Configure your key to run AI generation.")

uploaded_file = st.file_uploader("Upload commits CSV (`commits.csv`)", type=["csv"])

use_sample = False
if uploaded_file is None and os.path.exists("data/commits.csv"):
    use_sample = st.checkbox("Use bundled sample dataset (`data/commits.csv`)", value=True)

df = None
if uploaded_file is not None:
    try:
        df = pd.read_csv(uploaded_file)
    except Exception as e:
        st.error(f"Failed to read uploaded CSV file: {e}")
        st.stop()
elif use_sample:
    df = pd.read_csv("data/commits.csv")

if df is not None:
    if df.empty:
        st.error("The uploaded CSV file is empty. Please upload a file containing commit records.")
        st.stop()

    missing_cols = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        st.error(f"Missing required columns: {', '.join(missing_cols)}. Expected columns: {', '.join(REQUIRED_COLUMNS)}")
        st.stop()

    st.subheader("Raw Commit Preview")
    st.dataframe(df.head(20), use_container_width=True)

    release_tags = sorted(df["release_tag"].dropna().unique().tolist())
    if not release_tags:
        st.error("No valid `release_tag` values found in the dataset.")
        st.stop()

    selected_tag = st.selectbox("Select Release Tag", release_tags, index=len(release_tags) - 1)

    # Filter by release tag and drop merge commits using pandas
    release_df = df[df["release_tag"] == selected_tag].copy()
    is_merge = release_df["message"].astype(str).str.strip().str.lower().str.startswith("merge ")
    filtered_df = release_df[~is_merge].copy()

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total Commits in Tag", int(len(release_df)))
    col2.metric("Merge Commits Dropped", int(is_merge.sum()))
    col3.metric("Analyzed Commits", int(len(filtered_df)))
    col4.metric("Total Files Changed", int(filtered_df["files_changed"].sum()) if not filtered_df.empty else 0)

    if filtered_df.empty:
        st.warning("No non-merge commits remain for the selected release tag.")
        st.stop()

    if st.button("Generate Release Notes", type="primary", disabled=(client is None)):
        valid_hash_set = set(filtered_df["commit_hash"].astype(str).str.strip())

        # Send ONLY required columns (commit_hash, message) to minimize tokens
        minimal_records = filtered_df[["commit_hash", "message"]].to_dict(orient="records")
        payload_json = json.dumps({"release_tag": selected_tag, "commits": minimal_records}, indent=2)

        with st.spinner("Step 1/3: Classifying commits..."):
            try:
                classify_sys = load_prompt("classify_commits.txt")
                classify_res = call_groq_json(client, classify_sys, payload_json)
                classifications = classify_res.get("classifications", [])
            except Exception as e:
                st.error(f"AI Classification Error: {e}")
                st.stop()

        if not classifications:
            st.error("AI returned empty classification results. Please try again.")
            st.stop()

        # Map valid classifications back using pandas
        class_df = pd.DataFrame(classifications)
        if "commit_hash" not in class_df.columns or "category" not in class_df.columns:
            st.error("Invalid AI output structure: missing `commit_hash` or `category`.")
            st.stop()

        class_df["commit_hash"] = class_df["commit_hash"].astype(str).str.strip()
        class_df = class_df[class_df["commit_hash"].isin(valid_hash_set)].drop_duplicates(subset=["commit_hash"])
        class_df["category"] = class_df["category"].apply(lambda c: c if c in VALID_CATEGORIES else "Chore")

        merged_df = pd.merge(filtered_df, class_df[["commit_hash", "category", "clean_summary"]], on="commit_hash", how="left")
        merged_df["category"] = merged_df["category"].fillna("Chore")

        st.session_state["merged_df"] = merged_df
        st.session_state["selected_tag"] = selected_tag

        # Step 2: User-facing release notes (only Feature, Fix, Improvement)
        user_facing_df = merged_df[merged_df["category"].isin(["Feature", "Fix", "Improvement"])]
        with st.spinner("Step 2/3: Writing user-facing release notes..."):
            if user_facing_df.empty:
                st.session_state["user_summary"] = f"Maintenance release {selected_tag} containing internal updates only."
                st.session_state["user_items"] = []
                st.session_state["rejected_user"] = []
            else:
                try:
                    user_sys = load_prompt("user_release_notes.txt")
                    user_payload = json.dumps(
                        {
                            "release_tag": selected_tag,
                            "commits": user_facing_df[["commit_hash", "category", "message"]].to_dict(orient="records"),
                        },
                        indent=2,
                    )
                    user_res = call_groq_json(client, user_sys, user_payload)
                    verified_user, rejected_user = validate_hashes(user_res.get("items", []), valid_hash_set)
                    st.session_state["user_summary"] = user_res.get("release_summary", "")
                    st.session_state["user_items"] = verified_user
                    st.session_state["rejected_user"] = rejected_user
                except Exception as e:
                    st.error(f"User Release Notes Generation Error: {e}")
                    st.stop()

        # Step 3: Technical changelog
        with st.spinner("Step 3/3: Generating technical changelog..."):
            try:
                tech_sys = load_prompt("technical_changelog.txt")
                tech_payload = json.dumps(
                    {
                        "release_tag": selected_tag,
                        "commits": merged_df[["commit_hash", "category", "message"]].to_dict(orient="records"),
                    },
                    indent=2,
                )
                tech_res = call_groq_json(client, tech_sys, tech_payload)
                verified_tech, rejected_tech = validate_hashes(tech_res.get("entries", []), valid_hash_set)
                st.session_state["tech_entries"] = verified_tech
                st.session_state["rejected_tech"] = rejected_tech
            except Exception as e:
                st.error(f"Technical Changelog Generation Error: {e}")
                st.stop()

    if "merged_df" in st.session_state and st.session_state.get("selected_tag") == selected_tag:
        merged_df = st.session_state["merged_df"]

        st.subheader("Commit Category Breakdown")
        counts = merged_df["category"].value_counts().reindex(VALID_CATEGORIES, fill_value=0)
        st.bar_chart(counts)

        rejected_total = len(st.session_state.get("rejected_user", [])) + len(st.session_state.get("rejected_tech", []))
        if rejected_total > 0:
            st.warning(f"Filtered out {rejected_total} AI-generated item(s) that lacked valid commit hashes.")

        user_md = format_user_markdown(
            selected_tag,
            st.session_state.get("user_summary", ""),
            st.session_state.get("user_items", []),
        )
        tech_md = format_tech_markdown(
            selected_tag,
            st.session_state.get("tech_entries", []),
        )

        tab_user, tab_tech, tab_table = st.tabs(["User Release Notes", "Technical Changelog", "Classified Commits"])

        with tab_user:
            st.markdown(user_md)
            st.download_button(
                label="Download User Release Notes (.md)",
                data=user_md,
                file_name=f"release-notes-{selected_tag}.md",
                mime="text/markdown",
            )

        with tab_tech:
            st.markdown(tech_md)
            st.download_button(
                label="Download Technical Changelog (.md)",
                data=tech_md,
                file_name=f"changelog-{selected_tag}.md",
                mime="text/markdown",
            )

        with tab_table:
            st.dataframe(merged_df[["commit_hash", "category", "author", "date", "message", "files_changed"]], use_container_width=True)
