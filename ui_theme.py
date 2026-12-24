import streamlit as st


def apply_app_theme():
    st.markdown(
        """
        <style>
        :root {
            color-scheme: light;
            --upsc-ink: #1c2b3a;
            --upsc-muted: #607286;
            --upsc-blue: #244f7d;
            --upsc-blue-dark: #18395d;
            --upsc-border: #dce5ee;
            --upsc-surface: #ffffff;
            --upsc-canvas: #f4f7fb;
        }
        .stApp {
            background: var(--upsc-canvas);
            color: var(--upsc-ink);
            font-family: "Segoe UI", Inter, Arial, sans-serif;
        }
        header[data-testid="stHeader"] {
            background: rgba(244, 247, 251, 0.94);
        }
        section.main > div.block-container {
            max-width: 1440px;
            padding: 2rem 2.25rem 3rem;
        }
        h1, h2, h3 {
            color: var(--upsc-ink);
            letter-spacing: -0.025em;
        }
        h1 { font-weight: 720; }
        p, li { line-height: 1.55; }
        [data-testid="stCaptionContainer"] {
            color: var(--upsc-muted);
        }
        [data-testid="stSidebar"] {
            background: linear-gradient(165deg, #152d49 0%, #203f62 100%);
            border-right: 1px solid rgba(255, 255, 255, 0.08);
        }
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
        [data-testid="stSidebar"] label,
        [data-testid="stSidebar"] p {
            color: #edf4fb;
        }
        [data-testid="stSidebarNav"] a {
            border-radius: 10px;
            margin: 3px 8px;
            color: #edf4fb !important;
            transition: background-color 140ms ease, color 140ms ease;
        }
        [data-testid="stSidebarNav"] a:hover {
            background: rgba(255, 255, 255, 0.1);
        }
        [data-testid="stSidebarNav"] a[aria-current="page"] {
            background: rgba(255, 255, 255, 0.16);
            color: #ffffff !important;
            font-weight: 650;
        }
        div[data-testid="stExpander"] {
            background: var(--upsc-surface);
            border: 1px solid var(--upsc-border);
            border-radius: 12px;
            overflow: hidden;
        }
        div[data-testid="stForm"] {
            background: var(--upsc-surface);
            border: 1px solid var(--upsc-border);
            border-radius: 14px;
            padding: 1rem 1.1rem;
        }
        div[data-testid="stMetric"] {
            background: var(--upsc-surface);
            border: 1px solid var(--upsc-border);
            border-radius: 12px;
            padding: 0.9rem 1rem;
            box-shadow: 0 2px 8px rgba(25, 50, 75, 0.04);
        }
        .stButton > button,
        [data-testid="stBaseButton-primary"],
        [data-testid="stBaseButton-secondary"] {
            min-height: 2.65rem;
            border-radius: 9px;
            font-weight: 650;
            transition: transform 120ms ease, box-shadow 120ms ease;
        }
        [data-testid="stBaseButton-primary"] {
            background: var(--upsc-blue);
            border-color: var(--upsc-blue);
            color: #ffffff;
        }
        [data-testid="stBaseButton-primary"]:hover {
            background: var(--upsc-blue-dark);
            border-color: var(--upsc-blue-dark);
            box-shadow: 0 4px 12px rgba(36, 79, 125, 0.2);
            transform: translateY(-1px);
        }
        [data-testid="stBaseButton-secondary"] {
            border-color: var(--upsc-border);
            background: var(--upsc-surface);
        }
        [data-baseweb="input"] > div,
        [data-baseweb="textarea"] > div,
        [data-baseweb="select"] > div {
            border-radius: 9px;
        }
        [data-baseweb="input"]:focus-within,
        [data-baseweb="textarea"]:focus-within,
        [data-baseweb="select"]:focus-within {
            border-color: var(--upsc-blue);
            box-shadow: 0 0 0 2px rgba(36, 79, 125, 0.12);
        }
        input, textarea {
            border-color: var(--upsc-border);
        }
        div[data-testid="stAlert"] {
            border-radius: 10px;
        }
        hr {
            border-color: var(--upsc-border);
        }
        @media (max-width: 800px) {
            section.main > div.block-container {
                padding: 1.25rem 1rem 2rem;
            }
            h1 { font-size: 1.9rem; }
        }
        @media (max-width: 520px) {
            section.main > div.block-container {
                padding: 1rem 0.75rem 1.5rem;
            }
            h1 { font-size: 1.65rem; }
            div[data-testid="stMetric"] {
                padding: 0.7rem;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
