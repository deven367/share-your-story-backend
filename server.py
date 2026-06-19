"""Share Your Story - FastAPI server with REST API."""

import logging
import os
from pathlib import Path

from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from storyteller import db
from storyteller import conversation
from storyteller import tts
from storyteller import share as share_module

logger = logging.getLogger(__name__)

# Load .env file from project root (no dependencies needed)
_env_path = Path(__file__).resolve().parent.parent / ".env"
if _env_path.exists():
    try:
        _env_text = _env_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        _env_text = ""
    for line in _env_text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        # Support lines like "export KEY=VALUE"
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        # Remove inline comments from the value part: KEY=VALUE # comment
        if "#" in value:
            value, _ = value.split("#", 1)
        value = value.strip()
        # Strip surrounding single or double quotes
        if (len(value) >= 2) and ((value[0] == value[-1]) and value[0] in ("'", '"')):
            value = value[1:-1].strip()
        # Skip setting empty values so existing env vars / fallbacks still work
        if not key or not value:
            continue
        os.environ.setdefault(key, value)


app = FastAPI(title="Share Your Story API")
db.init_db()

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://deven367.github.io",
        "http://localhost:5173",
        "http://localhost:5050",
    ],
    allow_origin_regex=r"https://.*?(deven367|claude-hack).*?\.vercel\.app",
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
    max_age=86400,
)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """Return errors as {"error": "..."} to match the existing API contract."""
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


async def _parse_json(request: Request) -> dict:
    """Parse JSON body, returning empty dict on failure."""
    try:
        return await request.json()
    except Exception:
        return {}


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

@app.get("/")
def index():
    return {"name": "Share Your Story API", "status": "ok"}


# ---------------------------------------------------------------------------
# Persons
# ---------------------------------------------------------------------------

@app.get("/api/persons")
def get_persons():
    return db.get_all_persons()


@app.post("/api/persons")
async def create_person(request: Request):
    data = await _parse_json(request)
    name = data.get("name", "").strip()
    age_group = data.get("age_group", "")
    if not name:
        raise HTTPException(status_code=400, detail="Name is required")
    person_id = db.create_person(name, age_group)
    story_id = db.get_or_create_story(person_id, f"{name}'s Story")
    return {"person_id": person_id, "story_id": story_id}


@app.put("/api/persons/{person_id}")
async def update_person(person_id: int, request: Request):
    data = await _parse_json(request)
    name = data.get("name", "").strip()
    if name:
        db.update_person(person_id, name)
        stories = db.get_stories_for_person(person_id)
        if stories:
            db.update_story(
                stories[0]["id"], f"{name}'s Story", stories[0].get("content", "")
            )
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Questionnaire responses
# ---------------------------------------------------------------------------

@app.get("/api/responses/{story_id}")
def get_responses(story_id: int):
    return db.get_questionnaire_responses(story_id)


@app.post("/api/responses")
async def save_response(request: Request):
    data = await _parse_json(request)
    story_id = data.get("story_id")
    question = data.get("question", "").strip()
    answer = data.get("answer", "").strip()
    if not story_id or not question:
        raise HTTPException(status_code=400, detail="story_id and question required")
    db.save_or_update_response(story_id, question, answer)
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Stories
# ---------------------------------------------------------------------------

@app.get("/api/stories")
def get_all_stories():
    stories = db.get_all_stories()
    for story in stories:
        story["responses"] = db.get_questionnaire_responses(story["id"])
    return stories


@app.get("/api/stories/{story_id}")
def get_story(story_id: int):
    story = db.get_story(story_id)
    if not story:
        raise HTTPException(status_code=404, detail="Story not found")
    story["responses"] = db.get_questionnaire_responses(story_id)
    return story


@app.put("/api/stories/{story_id}")
async def update_story(story_id: int, request: Request):
    data = await _parse_json(request)
    title = data.get("title", "").strip()
    content = data.get("content", "")
    if not title:
        raise HTTPException(status_code=400, detail="Title is required")
    db.update_story(story_id, title, content)
    return {"status": "ok"}


@app.delete("/api/stories/{story_id}")
def delete_story(story_id: int):
    db.delete_story(story_id)
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Conversations (rename / delete)
# ---------------------------------------------------------------------------

@app.put("/api/conversations/{conversation_id}")
async def rename_conversation(conversation_id: int, request: Request):
    data = await _parse_json(request)
    title = data.get("title", "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="title is required")
    db.rename_conversation(conversation_id, title)
    return {"status": "ok"}


@app.delete("/api/conversations/{conversation_id}")
def delete_conversation(conversation_id: int):
    db.delete_conversation(conversation_id)
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Custom chapters
# ---------------------------------------------------------------------------

@app.get("/api/stories/{story_id}/custom-chapters")
def get_custom_chapters(story_id: int):
    return db.get_custom_chapters(story_id)


@app.post("/api/stories/{story_id}/custom-chapters")
async def create_custom_chapter(story_id: int, request: Request):
    data = await _parse_json(request)
    title = data.get("title", "New Chapter").strip()
    chapter = db.create_custom_chapter(story_id, title)
    return chapter


@app.put("/api/custom-chapters/{chapter_id}")
async def update_custom_chapter(chapter_id: int, request: Request):
    data = await _parse_json(request)
    title = data.get("title", "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="title is required")
    db.update_custom_chapter(chapter_id, title)
    return {"status": "ok"}


@app.delete("/api/custom-chapters/{chapter_id}")
def delete_custom_chapter(chapter_id: int):
    db.delete_custom_chapter(chapter_id)
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Conversation / Chat endpoints
# ---------------------------------------------------------------------------

@app.get("/api/chapters")
def get_chapters():
    chapters = []
    for i in range(conversation.get_chapter_count()):
        chapters.append(conversation.get_chapter_info(i))
    return chapters


@app.post("/api/chat")
async def chat(request: Request):
    data = await _parse_json(request)
    story_id = data.get("story_id")
    chapter_index = data.get("chapter_index")
    conversation_id = data.get("conversation_id")
    message = data.get("message", "").strip()
    person_name = data.get("person_name", "Friend")
    custom_chapter_title = data.get("custom_chapter_title")
    custom_chapter_id = data.get("custom_chapter_id")
    language = data.get("language", "en")

    if story_id is None or chapter_index is None:
        raise HTTPException(status_code=400, detail="story_id and chapter_index required")

    # Load specific conversation or latest for chapter
    conv = None
    if conversation_id:
        conv = db.get_conversation_by_id(conversation_id)
        if conv and (
            conv["story_id"] != story_id or conv["chapter_index"] != chapter_index
        ):
            raise HTTPException(
                status_code=400,
                detail="conversation does not belong to this story/chapter",
            )
    if not conv:
        conv = db.get_conversation(story_id, chapter_index)

    if conv:
        messages = conv["messages"]
        extracted = conv["extracted_answers"]
        conv_id = conv["id"]
    else:
        messages = []
        extracted = {}
        conv_id = None

    # Gather context from previous sessions in this chapter
    prior_stories = []
    all_sessions = db.get_chapter_conversations(story_id, chapter_index)
    if conv_id:
        for sess in all_sessions:
            if sess["id"] != conv_id:
                for k, v in sess["extracted_answers"].items():
                    prior_stories.append(v)

    effective_custom_title = custom_chapter_title
    if effective_custom_title is None and not conv_id and all_sessions:
        chapter_info = conversation.get_chapter_info(chapter_index)
        if chapter_info:
            effective_custom_title = chapter_info.get("title")

    # If no messages yet, generate opening message from AI
    if not messages and not message:
        opening = conversation.get_opening_message(
            chapter_index,
            person_name,
            prior_context=prior_stories,
            custom_chapter_title=effective_custom_title,
            language=language,
        )
        messages = [{"role": "assistant", "content": opening, "timestamp": ""}]
        if conv_id:
            db.update_conversation(conv_id, messages, extracted)
        else:
            conv_id = db.create_conversation(
                story_id,
                chapter_index,
                messages,
                extracted,
                custom_chapter_id=custom_chapter_id,
            )
        return {
            "ai_message": opening,
            "messages": messages,
            "extracted_answers": extracted,
            "chapter_info": conversation.get_chapter_info(chapter_index),
            "conversation_id": conv_id,
        }

    if not message:
        raise HTTPException(status_code=400, detail="message is required")

    # Get AI response
    ai_response, updated_messages = conversation.chat(
        person_name,
        chapter_index,
        messages,
        message,
        prior_context=prior_stories,
        custom_chapter_title=effective_custom_title,
        language=language,
    )

    # Extract answers from the updated conversation
    effective_index = -1 if effective_custom_title is not None else chapter_index
    extracted = conversation.extract_answers(effective_index, updated_messages)

    # Save to DB
    chapter_info = conversation.get_chapter_info(chapter_index)
    if conv_id:
        db.update_conversation(conv_id, updated_messages, extracted)
    else:
        conv_id = db.create_conversation(
            story_id,
            chapter_index,
            updated_messages,
            extracted,
            custom_chapter_id=custom_chapter_id,
        )

    return {
        "ai_message": ai_response,
        "messages": updated_messages,
        "extracted_answers": extracted,
        "chapter_info": chapter_info,
        "conversation_id": conv_id,
        "status": "in_progress",
    }


@app.post("/api/conversations/{story_id}/{chapter_index}/new")
async def new_conversation_session(story_id: int, chapter_index: int, request: Request):
    data = await _parse_json(request)
    person_name = data.get("person_name", "Friend")
    custom_chapter_title = data.get("custom_chapter_title")
    custom_chapter_id = data.get("custom_chapter_id")
    language = data.get("language", "en")

    # Gather context from all existing sessions in this chapter
    prior_stories = []
    all_sessions = db.get_chapter_conversations(story_id, chapter_index)
    for sess in all_sessions:
        for k, v in sess["extracted_answers"].items():
            prior_stories.append(v)

    # For guided chapters with existing stories, treat new stories as open-ended
    effective_custom_title = custom_chapter_title
    if effective_custom_title is None and len(all_sessions) > 0:
        chapter_info = conversation.get_chapter_info(chapter_index)
        if chapter_info:
            effective_custom_title = chapter_info.get("title")

    opening = conversation.get_opening_message(
        chapter_index,
        person_name,
        prior_context=prior_stories,
        custom_chapter_title=effective_custom_title,
        language=language,
    )
    messages = [{"role": "assistant", "content": opening, "timestamp": ""}]
    conv_id = db.create_conversation(
        story_id, chapter_index, messages, {}, custom_chapter_id=custom_chapter_id
    )

    return {
        "ai_message": opening,
        "messages": messages,
        "extracted_answers": {},
        "chapter_info": conversation.get_chapter_info(chapter_index),
        "conversation_id": conv_id,
        "session_number": len(all_sessions) + 1,
    }


@app.get("/api/conversations/{story_id}")
def get_conversations(story_id: int):
    convs = db.get_all_conversations(story_id)
    chapters: dict = {}
    for conv in convs:
        ci = conv["chapter_index"]
        if ci not in chapters:
            chapters[ci] = {"sessions": 0, "total_messages": 0, "total_answers": 0}
        chapters[ci]["sessions"] += 1
        chapters[ci]["total_messages"] += len(conv["messages"])
        chapters[ci]["total_answers"] += len(conv["extracted_answers"])

    result = []
    for ci, info in sorted(chapters.items()):
        chapter_info = conversation.get_chapter_info(ci)
        result.append(
            {
                "chapter_index": ci,
                "chapter_info": chapter_info,
                "message_count": info["total_messages"],
                "answers_count": info["total_answers"],
                "session_count": info["sessions"],
                "status": "in_progress"
                if info["total_messages"] > 0
                else "not_started",
            }
        )
    return result


@app.get("/api/conversations/{story_id}/{chapter_index}")
def get_conversation(story_id: int, chapter_index: int):
    sessions = db.get_chapter_conversations(story_id, chapter_index)
    if not sessions:
        return {
            "sessions": [],
            "latest": {
                "messages": [],
                "extracted_answers": {},
                "conversation_id": None,
            },
            "status": "not_started",
            "chapter_info": conversation.get_chapter_info(chapter_index),
        }

    latest = sessions[-1]
    return {
        "sessions": [
            {
                "conversation_id": s["id"],
                "title": s.get("title"),
                "messages": s["messages"],
                "message_count": len(s["messages"]),
                "answers_count": len(s["extracted_answers"]),
                "extracted_answers": s["extracted_answers"],
                "created_at": s.get("created_at", ""),
            }
            for s in sessions
        ],
        "latest": {
            "messages": latest["messages"],
            "extracted_answers": latest["extracted_answers"],
            "conversation_id": latest["id"],
        },
        "status": "in_progress",
        "chapter_info": conversation.get_chapter_info(chapter_index),
    }


# ---------------------------------------------------------------------------
# Voice: transcribe & TTS
# ---------------------------------------------------------------------------

@app.post("/api/transcribe")
async def transcribe(request: Request):
    """Transcribe an audio file to text using ElevenLabs Scribe."""
    try:
        form = await request.form()
    except Exception:
        raise HTTPException(status_code=400, detail="No audio file provided")

    audio_file = form.get("audio")
    if audio_file is None:
        raise HTTPException(status_code=400, detail="No audio file provided")

    audio_data = await audio_file.read()
    filename = getattr(audio_file, "filename", None) or "audio.webm"

    try:
        text = tts.transcribe(audio_data, filename=filename)
        return {"text": text}
    except tts.TTSError as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.post("/api/tts")
async def text_to_speech(request: Request):
    """Convert text to speech via ElevenLabs. Returns MP3 audio."""
    content_type = request.headers.get("content-type", "")
    if content_type and "application/json" not in content_type:
        raise HTTPException(status_code=415, detail="Content-Type must be application/json")

    data = await _parse_json(request)
    text = (data.get("text") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="text is required")

    voice_id = data.get("voice_id")

    try:
        audio_bytes = tts.synthesize(text, voice_id=voice_id)
        return Response(content=audio_bytes, media_type="audio/mpeg")
    except tts.TTSError as e:
        return JSONResponse({"error": str(e)}, status_code=500)


# ---------------------------------------------------------------------------
# Share / Export endpoints
# ---------------------------------------------------------------------------

def _collect_conversations(story_id: int) -> list[dict]:
    """Return all conversations for a story, enriched with chapter title."""
    convs = db.get_all_conversations(story_id)
    result = []
    for conv in convs:
        chapter_info = conversation.get_chapter_info(conv["chapter_index"])
        result.append(
            {
                **conv,
                "chapter_title": chapter_info.get("title") if chapter_info else None,
            }
        )
    return result


@app.get("/api/stories/{story_id}/share/summary")
def get_share_summary(story_id: int):
    """Return AI-generated social summary for a story."""
    story = db.get_story(story_id)
    if not story:
        raise HTTPException(status_code=404, detail="Story not found")
    convs = _collect_conversations(story_id)
    if not convs:
        raise HTTPException(status_code=400, detail="No content to summarize")
    person_name = story.get("person_name") or "Unknown"
    summary = share_module.generate_summary(convs, person_name)
    return {"summary": summary}


@app.post("/api/stories/{story_id}/share/audiobook")
async def download_audiobook(story_id: int, request: Request):
    """Generate and return a full MP3 audiobook of the story."""
    story = db.get_story(story_id)
    if not story:
        raise HTTPException(status_code=404, detail="Story not found")
    convs = _collect_conversations(story_id)
    if not convs:
        raise HTTPException(status_code=400, detail="No content to narrate")

    person_name = story.get("person_name") or "Unknown"
    data = await _parse_json(request)
    voice_id = data.get("voice_id") or None

    try:
        mp3_bytes = share_module.generate_audiobook(convs, person_name, voice_id=voice_id)
    except tts.TTSError as e:
        return JSONResponse({"error": str(e)}, status_code=500)

    safe_name = person_name.replace(" ", "_")
    return Response(
        content=mp3_bytes,
        media_type="audio/mpeg",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}_Story.mp3"'
        },
    )


@app.post("/api/stories/{story_id}/share/reel")
async def download_reel(story_id: int, request: Request):
    """Generate and return a 9:16 MP4 reel for Instagram/YouTube Shorts."""
    story = db.get_story(story_id)
    if not story:
        raise HTTPException(status_code=404, detail="Story not found")
    convs = _collect_conversations(story_id)
    if not convs:
        raise HTTPException(status_code=400, detail="No content to share")

    person_name = story.get("person_name") or "Unknown"
    data = await _parse_json(request)
    voice_id = data.get("voice_id") or None
    summary = (
        data.get("summary") or share_module.generate_summary(convs, person_name)
    )

    try:
        audio_bytes = share_module.synthesize_summary(
            summary, person_name, voice_id=voice_id
        )
        video_bytes = share_module.generate_reel(summary, audio_bytes, person_name)
    except (tts.TTSError, Exception) as e:
        logger.error("Reel generation failed: %s", e)
        return JSONResponse({"error": str(e)}, status_code=500)

    safe_name = person_name.replace(" ", "_")
    return Response(
        content=video_bytes,
        media_type="video/mp4",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}_Reel.mp4"'
        },
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("server:app", host="0.0.0.0", port=5050, reload=True)
