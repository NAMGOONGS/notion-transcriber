import os
import time
import shutil
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, UploadFile, File, BackgroundTasks, HTTPException

# --- 기존 로직 임포트 ---
# (GUI 관련 코드를 제외한 핵심 로직)
import whisper
import sounddevice as sd
from scipy.io.wavfile import write
from notion_client import Client
from dotenv import load_dotenv

# --- 로깅 설정 ---
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# --- .env 및 Notion 클라이언트 초기화 ---
load_dotenv()
NOTION_API_KEY = os.getenv("NOTION_API_KEY")
NOTION_DATABASE_ID = os.getenv("NOTION_DATABASE_ID")
notion = None
if NOTION_API_KEY and NOTION_DATABASE_ID:
    notion = Client(auth=NOTION_API_KEY)

# --- 핵심 작업 함수들 ---
def transcribe_audio(audio_path):
    logging.info(f"Starting transcription for {audio_path}")
    model = whisper.load_model("base")
    logging.info("Whisper model 'base' loaded.")
    result = model.transcribe(audio_path, verbose=True)
    logging.info("Transcription finished.")
    return result["text"]

def upload_to_notion(title, content):
    if not notion:
        logging.error("Notion client is not initialized. Check .env file.")
        return
    logging.info(f"Uploading '{title}' to Notion.")
    
    # 데이터베이스의 '제목' 속성 이름 동적 확인
    try:
        db_info = notion.databases.retrieve(database_id=NOTION_DATABASE_ID)
        title_property_name = next(
            (name for name, prop in db_info["properties"].items() if prop["type"] == "title"), None
        )
        if not title_property_name:
            logging.error("Could not find a 'Title' property in the database.")
            return
    except Exception as e:
        logging.error(f"Failed to retrieve database schema: {e}")
        return

    children_blocks = []
    if content:
        for i in range(0, len(content), 2000):
            chunk = content[i:i+2000]
            children_blocks.append({"object": "block", "type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "text": {"content": chunk}}]}})
    else:
        children_blocks.append({"object": "block", "type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "text": {"content": ""}}]}})
    
    try:
        notion.pages.create(
            parent={"database_id": NOTION_DATABASE_ID},
            properties={title_property_name: {"title": [{"text": {"content": title}}]}},
            children=children_blocks
        )
        logging.info(f"Successfully uploaded '{title}'.")
    except Exception as e:
        logging.error(f"Error uploading to Notion: {e}")

def process_audio_task(file_path: str):
    """오디오 파일을 변환하고 업로드하는 전체 작업"""
    try:
        logging.info(f"Background task started for {file_path}")
        transcribed_text = transcribe_audio(file_path)
        file_name = os.path.splitext(os.path.basename(file_path))[0]
        upload_to_notion(file_name, transcribed_text)
    except Exception as e:
        logging.error(f"Error in background task for {file_path}: {e}")
    finally:
        # 임시 파일 정리
        if "temp_upload" in file_path and os.path.exists(file_path):
            os.remove(file_path)
            logging.info(f"Removed temporary file: {file_path}")

def record_and_process_task(duration: int):
    """오디오를 녹음하고 변환, 업로드하는 전체 작업"""
    try:
        filename = f"recording_{int(time.time())}.wav"
        logging.info(f"Starting recording for {duration} seconds to {filename}.")
        sample_rate = 44100
        recording = sd.rec(int(duration * sample_rate), samplerate=sample_rate, channels=1)
        sd.wait()
        write(filename, sample_rate, recording)
        logging.info("Recording finished.")
        
        # 녹음된 파일로 변환/업로드 작업 실행
        process_audio_task(filename)
    except Exception as e:
        logging.error(f"Error in recording task: {e}")

# --- FastAPI 앱 설정 ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    # 앱 시작 시
    if not notion:
        logging.warning("Notion client could not be initialized. API endpoints will fail.")
    os.makedirs("temp", exist_ok=True)
    yield
    # 앱 종료 시
    shutil.rmtree("temp")

app = FastAPI(lifespan=lifespan)

@app.get("/")
def read_root():
    return {"status": "Notion Transcriber Server is running."}

@app.post("/transcribe-file/")
async def create_upload_file(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    temp_path = os.path.join("temp", f"temp_upload_{file.filename}")
    with open(temp_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    
    background_tasks.add_task(process_audio_task, temp_path)
    
    return {"message": f"File '{file.filename}' received. Transcription started in the background."}

@app.post("/record-and-transcribe/")
async def create_record_task(background_tasks: BackgroundTasks, duration: int = 60):
    if duration <= 0:
        raise HTTPException(status_code=400, detail="Duration must be a positive integer.")
    
    background_tasks.add_task(record_and_process_task, duration)
    
    return {"message": f"Recording for {duration} seconds started in the background."}
