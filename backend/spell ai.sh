#!/usr/bin/env bash

set -e

PROJECT="SpellSense-AI"

echo "Creating $PROJECT..."

rm -rf "$PROJECT"

mkdir -p "$PROJECT/frontend/app"
mkdir -p "$PROJECT/frontend/lib"
mkdir -p "$PROJECT/backend/app/routes"
mkdir -p "$PROJECT/backend/app/services"

# =========================================================
# BACKEND
# =========================================================

cat > "$PROJECT/backend/requirements.txt" <<'EOF'
fastapi>=0.115,<1
uvicorn[standard]>=0.30,<1
openai>=1.100,<2
pydantic>=2.8,<3
python-dotenv>=1.0,<2
EOF


cat > "$PROJECT/backend/.env.example" <<'EOF'
OPENAI_API_KEY=your_openai_api_key
OPENAI_MODEL=gpt-5-mini
DATABASE_PATH=./spellsense.db
FRONTEND_ORIGIN=http://localhost:3000
EOF


cat > "$PROJECT/backend/app/__init__.py" <<'EOF'
EOF


cat > "$PROJECT/backend/app/main.py" <<'EOF'
import os

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .database import init_db
from .routes.correction import router as correction_router
from .routes.analytics import router as analytics_router

load_dotenv()

app = FastAPI(
    title="SpellSense AI",
    description="Personal AI spelling correction API",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        os.getenv(
            "FRONTEND_ORIGIN",
            "http://localhost:3000"
        )
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

app.include_router(
    correction_router,
    prefix="/api"
)

app.include_router(
    analytics_router,
    prefix="/api"
)


@app.on_event("startup")
def startup():
    init_db()


@app.get("/")
def root():
    return {
        "message": "SpellSense AI API is running",
        "docs": "/docs"
    }


@app.get("/health")
def health():
    return {
        "status": "ok"
    }
EOF


cat > "$PROJECT/backend/app/schemas.py" <<'EOF'
from typing import Literal

from pydantic import BaseModel, Field


class CorrectionRequest(BaseModel):

    text: str = Field(
        min_length=1,
        max_length=10000
    )

    mode: Literal[
        "general",
        "academic",
        "technical",
        "programming",
        "hinglish"
    ] = "general"

    language: str = "English"

    user_id: str = "demo-user"


class ErrorItem(BaseModel):

    original: str

    corrected: str

    confidence: float = Field(
        ge=0,
        le=1
    )

    reason: str

    category: Literal[
        "spelling",
        "grammar",
        "punctuation",
        "word_choice"
    ]


class CorrectionResponse(BaseModel):

    original: str

    corrected: str

    errors: list[ErrorItem]

    total_errors: int

    profile_matches: list[str] = []
EOF


cat > "$PROJECT/backend/app/database.py" <<'EOF'
import os
import sqlite3

from contextlib import contextmanager


DB_PATH = os.getenv(
    "DATABASE_PATH",
    "./spellsense.db"
)


@contextmanager
def get_conn():

    conn = sqlite3.connect(DB_PATH)

    conn.row_factory = sqlite3.Row

    try:
        yield conn
    finally:
        conn.close()


def init_db():

    with get_conn() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS corrections (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                user_id TEXT NOT NULL,

                original TEXT NOT NULL,

                corrected TEXT NOT NULL,

                category TEXT NOT NULL,

                confidence REAL NOT NULL,

                created_at TEXT
                    DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.commit()


def save_correction(
    user_id,
    original,
    corrected,
    category,
    confidence
):

    with get_conn() as conn:

        conn.execute(
            """
            INSERT INTO corrections
            (
                user_id,
                original,
                corrected,
                category,
                confidence
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                user_id,
                original,
                corrected,
                category,
                confidence
            )
        )

        conn.commit()


def get_analytics(user_id):

    with get_conn() as conn:

        total = conn.execute(
            """
            SELECT COUNT(*) AS count
            FROM corrections
            WHERE user_id = ?
            """,
            (user_id,)
        ).fetchone()["count"]

        rows = conn.execute(
            """
            SELECT
                original,
                corrected,
                COUNT(*) AS count

            FROM corrections

            WHERE user_id = ?

            GROUP BY
                original,
                corrected

            ORDER BY
                count DESC

            LIMIT 10
            """,
            (user_id,)
        ).fetchall()

    return {
        "user_id": user_id,

        "total_corrections": total,

        "common_mistakes": [
            dict(row)
            for row in rows
        ]
    }
EOF


cat > "$PROJECT/backend/app/services/ai_corrector.py" <<'EOF'
import json
import os

from openai import AsyncOpenAI

from ..schemas import CorrectionResponse


client = AsyncOpenAI(
    api_key=os.getenv("OPENAI_API_KEY")
)


MODEL = os.getenv(
    "OPENAI_MODEL",
    "gpt-5-mini"
)


SYSTEM_PROMPT = """
You are SpellSense AI.

You are an intelligent spelling and writing
correction system.

Correct meaningful spelling and grammar
mistakes while preserving the user's
original meaning and tone.

Rules:

1. Do not change valid words unnecessarily.

2. Understand sentence context.

3. Recognize technical terminology.

4. Recognize programming terminology.

5. Preserve Hinglish code switching.

6. Detect spelling errors.

7. Detect grammar errors when justified.

8. Detect punctuation errors when useful.

9. Detect incorrect word choices when clearly
   justified.

10. Give confidence between 0 and 1.

11. Explain every correction.

12. Do not invent errors.

13. If there are no errors, return an empty
    errors array.
"""


SCHEMA = {

    "type": "object",

    "additionalProperties": False,

    "properties": {

        "corrected": {
            "type": "string"
        },

        "errors": {

            "type": "array",

            "items": {

                "type": "object",

                "additionalProperties": False,

                "properties": {

                    "original": {
                        "type": "string"
                    },

                    "corrected": {
                        "type": "string"
                    },

                    "confidence": {
                        "type": "number"
                    },

                    "reason": {
                        "type": "string"
                    },

                    "category": {

                        "type": "string",

                        "enum": [
                            "spelling",
                            "grammar",
                            "punctuation",
                            "word_choice"
                        ]
                    }
                },

                "required": [
                    "original",
                    "corrected",
                    "confidence",
                    "reason",
                    "category"
                ]
            }
        }
    },

    "required": [
        "corrected",
        "errors"
    ]
}


async def correct_text(
    text,
    mode,
    language,
    known_mistakes
):

    if not os.getenv("OPENAI_API_KEY"):

        raise RuntimeError(
            "OPENAI_API_KEY is not configured."
        )


    previous = "\n".join(
        [
            f"{x['original']} -> "
            f"{x['corrected']} "
            f"({x['count']} times)"
            for x in known_mistakes
        ]
    )


    if not previous:

        previous = (
            "No previous mistakes recorded."
        )


    prompt = f"""
Mode:
{mode}

Language:
{language}

User's previous mistakes:
{previous}

Text:
{text}
"""


    response = await client.responses.create(

        model=MODEL,

        instructions=SYSTEM_PROMPT,

        input=prompt,

        text={
            "format": {

                "type": "json_schema",

                "name": "spelling_correction",

                "strict": True,

                "schema": SCHEMA
            }
        }
    )


    data = json.loads(
        response.output_text
    )


    return CorrectionResponse(

        original=text,

        corrected=data["corrected"],

        errors=data["errors"],

        total_errors=len(
            data["errors"]
        ),

        profile_matches=[]
    )
EOF


cat > "$PROJECT/backend/app/routes/correction.py" <<'EOF'
from fastapi import APIRouter, HTTPException

from ..database import (
    get_conn,
    save_correction
)

from ..schemas import (
    CorrectionRequest,
    CorrectionResponse
)

from ..services.ai_corrector import (
    correct_text
)


router = APIRouter()


def get_known_mistakes(user_id):

    with get_conn() as conn:

        rows = conn.execute(
            """
            SELECT
                original,
                corrected,
                COUNT(*) AS count

            FROM corrections

            WHERE user_id = ?

            GROUP BY
                original,
                corrected

            ORDER BY
                count DESC

            LIMIT 20
            """,
            (user_id,)
        ).fetchall()

    return [
        dict(row)
        for row in rows
    ]


@router.post(
    "/correct",
    response_model=CorrectionResponse
)
async def correct(
    request: CorrectionRequest
):

    try:

        known = get_known_mistakes(
            request.user_id
        )


        result = await correct_text(

            request.text,

            request.mode,

            request.language,

            known
        )


        for error in result.errors:

            save_correction(

                request.user_id,

                error.original,

                error.corrected,

                error.category,

                error.confidence
            )


        return result


    except Exception as exc:

        raise HTTPException(
            status_code=500,
            detail=str(exc)
        )
EOF


cat > "$PROJECT/backend/app/routes/analytics.py" <<'EOF'
from fastapi import APIRouter

from ..database import get_analytics


router = APIRouter()


@router.get(
    "/analytics/{user_id}"
)
def analytics(user_id: str):

    return get_analytics(user_id)
EOF


# =========================================================
# FRONTEND
# =========================================================

cat > "$PROJECT/frontend/package.json" <<'EOF'
{
  "name": "spellsense-ai",
  "version": "1.0.0",
  "private": true,
  "scripts": {
    "dev": "next dev",
    "build": "next build",
    "start": "next start"
  },
  "dependencies": {
    "next": "^15.5.0",
    "react": "^19.1.0",
    "react-dom": "^19.1.0"
  },
  "devDependencies": {
    "@types/node": "^20.19.0",
    "@types/react": "^19.1.0",
    "@types/react-dom": "^19.1.0",
    "typescript": "^5.8.0"
  }
}
EOF


cat > "$PROJECT/frontend/.env.local.example" <<'EOF'
NEXT_PUBLIC_API_URL=http://localhost:8000/api
EOF


cat > "$PROJECT/frontend/next-env.d.ts" <<'EOF'
/// <reference types="next" />
/// <reference types="next/image-types/global" />
EOF


cat > "$PROJECT/frontend/next.config.ts" <<'EOF'
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true
};

export default nextConfig;
EOF


cat > "$PROJECT/frontend/tsconfig.json" <<'EOF'
{
  "compilerOptions": {
    "target": "ES2017",
    "lib": [
      "dom",
      "dom.iterable",
      "esnext"
    ],
    "strict": true,
    "noEmit": true,
    "esModuleInterop": true,
    "module": "esnext",
    "moduleResolution": "bundler",
    "resolveJsonModule": true,
    "isolatedModules": true,
    "jsx": "preserve",
    "incremental": true,
    "plugins": [
      {
        "name": "next"
      }
    ]
  },
  "include": [
    "next-env.d.ts",
    ".next/types/**/*.ts",
    "**/*.ts",
    "**/*.tsx"
  ],
  "exclude": [
    "node_modules"
  ]
}
EOF


cat > "$PROJECT/frontend/lib/api.ts" <<'EOF'
const API =
    process.env.NEXT_PUBLIC_API_URL ||
    "http://localhost:8000/api";


export type ErrorItem = {

    original: string;

    corrected: string;

    confidence: number;

    reason: string;

    category: string;
};


export type CorrectionResult = {

    original: string;

    corrected: string;

    errors: ErrorItem[];

    total_errors: number;

    profile_matches: string[];
};


export type Analytics = {

    user_id: string;

    total_corrections: number;

    common_mistakes: {

        original: string;

        corrected: string;

        count: number;

    }[];
};


export async function correctText(
    body: object
): Promise<CorrectionResult> {

    const response = await fetch(
        `${API}/correct`,
        {
            method: "POST",

            headers: {
                "Content-Type":
                    "application/json"
            },

            body: JSON.stringify(body)
        }
    );


    if (!response.ok) {

        const data =
            await response
                .json()
                .catch(() => ({}));

        throw new Error(
            data.detail ||
            "Correction failed"
        );
    }


    return response.json();
}


export async function getAnalytics(
    userId: string
): Promise<Analytics> {

    const response = await fetch(
        `${API}/analytics/${userId}`,
        {
            cache: "no-store"
        }
    );


    if (!response.ok) {

        throw new Error(
            "Analytics unavailable"
        );
    }


    return response.json();
}
EOF


cat > "$PROJECT/frontend/app/layout.tsx" <<'EOF'
import type { Metadata } from "next";

import "./globals.css";


export const metadata: Metadata = {

    title: "SpellSense AI",

    description:
        "Personal AI spelling assistant"
};


export default function RootLayout({
    children
}: {
    children: React.ReactNode
}) {

    return (

        <html lang="en">

            <body>
                {children}
            </body>

        </html>
    );
}
EOF


cat > "$PROJECT/frontend/app/page.tsx" <<'EOF'
"use client";

import {
    useEffect,
    useState
} from "react";

import {
    correctText,
    getAnalytics,
    CorrectionResult,
    Analytics
} from "../lib/api";


const MODES = [
    ["general", "General"],
    ["academic", "Academic"],
    ["technical", "Technical"],
    ["programming", "Programming"],
    ["hinglish", "Hinglish"]
];


export default function Home() {

    const [text, setText] =
        useState("");

    const [mode, setMode] =
        useState("general");

    const [result, setResult] =
        useState<CorrectionResult | null>(
            null
        );

    const [analytics, setAnalytics] =
        useState<Analytics | null>(
            null
        );

    const [loading, setLoading] =
        useState(false);

    const [error, setError] =
        useState("");


    const userId = "demo-user";


    async function refreshAnalytics() {

        try {

            const data =
                await getAnalytics(
                    userId
                );

            setAnalytics(data);

        } catch {

            // Backend may not be running.
        }
    }


    useEffect(() => {

        refreshAnalytics();

    }, []);


    async function handleCorrect() {

        if (!text.trim()) {
            return;
        }


        setLoading(true);

        setError("");


        try {

            const data =
                await correctText({

                    text,

                    mode,

                    language:
                        mode === "hinglish"
                            ? "English + Hindi"
                            : "English",

                    user_id:
                        userId
                });


            setResult(data);

            refreshAnalytics();

        } catch (err) {

            setError(
                err instanceof Error
                    ? err.message
                    : "Something went wrong."
            );

        } finally {

            setLoading(false);

        }
    }


    return (

        <main className="page">


            <header className="header">

                <div>

                    <div className="brand">
                        ✦ SpellSense AI
                    </div>

                    <p>
                        Your personal AI
                        writing assistant
                    </p>

                </div>


                <div className="status">
                    ● AI READY
                </div>

            </header>


            <section className="hero">

                <span className="eyebrow">
                    AI SPELLING CORRECTOR
                </span>


                <h1>
                    Write it.
                    <span>
                        Improve it.
                    </span>
                    Learn from it.
                </h1>


                <p>
                    Context-aware spelling
                    correction that learns
                    your recurring mistakes.
                </p>

            </section>


            <section className="workspace">


                <div className="card">

                    <div className="card-header">

                        <div>

                            <span className="eyebrow">
                                INPUT
                            </span>

                            <h2>
                                Your text
                            </h2>

                        </div>


                        <select
                            value={mode}
                            onChange={
                                e =>
                                    setMode(
                                        e.target.value
                                    )
                            }
                        >

                            {MODES.map(
                                ([value, label]) => (

                                    <option
                                        value={value}
                                        key={value}
                                    >
                                        {label}
                                    </option>

                                )
                            )}

                        </select>

                    </div>


                    <textarea

                        value={text}

                        onChange={
                            e =>
                                setText(
                                    e.target.value
                                )
                        }

                        placeholder={
                            "Try: I recieved my assigment tomorow..."
                        }

                    />


                    <div className="footer">

                        <span>
                            {text.length}/10000
                        </span>


                        <button

                            onClick={
                                handleCorrect
                            }

                            disabled={
                                loading ||
                                !text.trim()
                            }

                        >

                            {loading
                                ? "Analyzing..."
                                : "✨ Correct Text"}

                        </button>

                    </div>


                    {error && (

                        <div className="error">
                            {error}
                        </div>

                    )}

                </div>


                <div className="card">

                    <div className="card-header">

                        <div>

                            <span className="eyebrow">
                                AI RESULT
                            </span>

                            <h2>
                                Corrected text
                            </h2>

                        </div>


                        {result && (

                            <span>
                                {result.total_errors}
                                {" "}
                                errors
                            </span>

                        )}

                    </div>


                    <div className="result">

                        {result
                            ? result.corrected
                            : "Your corrected text will appear here."}

                    </div>


                    {result &&
                        result.errors.map(
                            (item, index) => (

                                <div
                                    className="error-item"
                                    key={index}
                                >

                                    <div>

                                        <del>
                                            {item.original}
                                        </del>

                                        {" → "}

                                        <strong>
                                            {item.corrected}
                                        </strong>

                                    </div>


                                    <small>

                                        {
                                            Math.round(
                                                item.confidence *
                                                100
                                            )
                                        }%
                                        confidence

                                        {" • "}

                                        {item.category}

                                    </small>


                                    <p>
                                        {item.reason}
                                    </p>

                                </div>

                            )
                        )}


                    {result &&
                        result.errors.length === 0 && (

                            <div className="success">
                                ✓ No meaningful errors
                                detected.
                            </div>

                        )}

                </div>

            </section>


            <section className="dashboard">

                <div className="card stats">

                    <span>
                        TOTAL CORRECTIONS
                    </span>

                    <strong>
                        {
                            analytics
                                ?.total_corrections ?? 0
                        }
                    </strong>

                </div>


                <div className="card">

                    <div className="card-header">

                        <div>

                            <span className="eyebrow">
                                PERSONAL AI MEMORY
                            </span>

                            <h2>
                                Common mistakes
                            </h2>

                        </div>

                    </div>


                    <div className="mistakes">

                        {analytics &&
                            analytics.common_mistakes.length > 0
                            ? analytics.common_mistakes.map(
                                (item, index) => (

                                    <div
                                        key={index}
                                        className="mistake"
                                    >

                                        <del>
                                            {item.original}
                                        </del>

                                        {" → "}

                                        <strong>
                                            {item.corrected}
                                        </strong>

                                        <span>
                                            {item.count}×
                                        </span>

                                    </div>

                                )
                            )
                            : (
                                <p>
                                    Use SpellSense AI to
                                    build your personal
                                    mistake profile.
                                </p>
                            )}

                    </div>

                </div>

            </section>

        </main>
    );
}
EOF


cat > "$PROJECT/frontend/app/globals.css" <<'EOF'
* {
    box-sizing: border-box;
}


html,
body {
    margin: 0;
    min-height: 100%;
}


body {

    background:
        radial-gradient(
            circle at top left,
            #17132e,
            transparent 35%
        ),
        #080a0f;

    color: #f5f7fb;

    font-family:
        Inter,
        system-ui,
        -apple-system,
        BlinkMacSystemFont,
        sans-serif;
}


.page {

    width:
        min(
            1180px,
            calc(100% - 36px)
        );

    margin: auto;

    padding:
        28px 0 70px;
}


.header {

    display: flex;

    justify-content:
        space-between;

    align-items: center;

    border-bottom:
        1px solid #272d38;

    padding-bottom: 22px;
}


.brand {

    font-size: 21px;

    font-weight: 800;
}


.header p {

    margin: 5px 0 0;

    color: #8c96a5;

    font-size: 13px;
}


.status {

    color: #63e6a6;

    font-size: 11px;

    font-weight: 800;
}


.hero {

    padding:
        70px 0 38px;

    max-width: 820px;
}


.eyebrow {

    color: #63e6a6;

    font-size: 10px;

    font-weight: 800;

    letter-spacing:
        .16em;
}


.hero h1 {

    margin:
        14px 0 18px;

    font-size:
        clamp(
            44px,
            7vw,
            72px
        );

    line-height:
        .95;

    letter-spacing:
        -.06em;
}


.hero h1 span {

    color: #8b7cff;

    margin-left: 12px;
}


.hero p {

    color: #8c96a5;

    line-height: 1.7;

    max-width: 650px;
}


.workspace {

    display: grid;

    grid-template-columns:
        1fr 1fr;

    gap: 18px;
}


.card {

    background:
        rgba(17,21,29,.92);

    border:
        1px solid #272d38;

    border-radius: 18px;

    overflow: hidden;
}


.card-header {

    display: flex;

    justify-content:
        space-between;

    align-items: center;

    padding: 19px 20px;

    border-bottom:
        1px solid #272d38;
}


.card-header h2 {

    margin:
        5px 0 0;

    font-size: 16px;
}


select {

    background:
        #161b24;

    color:
        #fff;

    border:
        1px solid #303745;

    border-radius:
        9px;

    padding:
        9px 10px;
}


textarea {

    width: 100%;

    height: 350px;

    padding: 22px;

    background:
        transparent;

    color:
        #fff;

    border: 0;

    outline: 0;

    resize: vertical;

    line-height: 1.75;

    font-size: 15px;
}


textarea::placeholder {

    color:
        #5c6676;
}


.footer {

    display: flex;

    justify-content:
        space-between;

    align-items: center;

    border-top:
        1px solid #272d38;

    padding:
        15px 20px;
}


.footer span {

    color:
        #7f8999;

    font-size:
        11px;
}


button {

    background:
        #8b7cff;

    color:
        #fff;

    border: 0;

    border-radius:
        9px;

    padding:
        11px 16px;

    font-weight:
        800;

    cursor:
        pointer;
}


button:disabled {

    opacity:
        .45;

    cursor:
        not-allowed;
}


.error {

    margin:
        15px 20px;

    padding:
        12px;

    border-radius:
        9px;

    color:
        #ff788d;

    background:
        rgba(255,120,141,.08);
}


.result {

    margin:
        20px;

    min-height:
        145px;

    padding:
        20px;

    border-radius:
        12px;

    background:
        #161b24;

    line-height:
        1.75;
}


.error-item {

    padding:
        16px 20px;

    border-top:
        1px solid #272d38;
}


.error-item del {

    color:
        #ff788d;
}


.error-item strong {

    color:
        #63e6a6;
}


.error-item small {

    display:
        block;

    color:
        #7f8999;

    margin-top:
        6px;
}


.error-item p {

    color:
        #8c96a5;

    font-size:
        12px;
}


.success {

    color:
        #63e6a6;

    padding:
        20px;
}


.dashboard {

    display: grid;

    grid-template-columns:
        280px 1fr;

    gap: 18px;

    margin-top:
        18px;
}


.stats {

    padding:
        25px;
}


.stats span {

    color:
        #8c96a5;

    font-size:
        11px;

    letter-spacing:
        .1em;
}


.stats strong {

    display:
        block;

    font-size:
        52px;

    margin-top:
        10px;
}


.mistakes {

    padding:
        0 20px 20px;
}


.mistake {

    padding:
        12px 0;

    border-bottom:
        1px solid #272d38;

    font-size:
        13px;
}


.mistake del {

    color:
        #ff788d;
}


.mistake strong {

    color:
        #63e6a6;
}


.mistake span {

    float:
        right;

    color:
        #7f8999;
}


@media(max-width:850px) {

    .workspace,
    .dashboard {

        grid-template-columns:
            1fr;
    }


    .hero h1 {

        font-size:
            45px;
    }


    .hero h1 span {

        margin-left:
            0;

        display:
            block;
    }

}
EOF


# =========================================================
# README
# =========================================================

cat > "$PROJECT/README.md" <<'EOF'
# SpellSense AI

AI-powered personalized spelling correction tool.

## Features

- AI spelling correction
- Grammar correction
- Context-aware correction
- Technical mode
- Programming mode
- Academic mode
- Hinglish mode
- Confidence score
- Correction explanations
- Personal mistake history
- Recurring mistake detection
- SQLite database
- Next.js frontend
- FastAPI backend

## Backend

cd backend

python -m venv venv

Windows:

venv\Scripts\activate

macOS/Linux:

source venv/bin/activate

pip install -r requirements.txt

Copy .env.example to .env and add your API key.

Run:

uvicorn app.main:app --reload --port 8000

## Frontend

cd frontend

npm install

Copy .env.local.example to .env.local.

Run:

npm run dev

Open:

http://localhost:3000

API docs:

http://localhost:8000/docs
EOF


echo ""
echo "=========================================="
echo "SpellSense AI created successfully!"
echo "=========================================="
echo ""
echo "Next:"
echo ""
echo "1. cd $PROJECT/backend"
echo "2. python -m venv venv"
echo "3. Activate the virtual environment"
echo "4. pip install -r requirements.txt"
echo "5. Create .env and add OPENAI_API_KEY"
echo "6. uvicorn app.main:app --reload --port 8000"
echo ""
echo "Then in another terminal:"
echo ""
echo "7. cd $PROJECT/frontend"
echo "8. npm install"
echo "9. Create .env.local"
echo "10. npm run dev"
echo ""
echo "Open http://localhost:3000"