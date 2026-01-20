import os
import argparse
import whisper
import time
import sounddevice as sd
from scipy.io.wavfile import write
from notion_client import Client
from dotenv import load_dotenv

# .env 파일에서 환경 변수 로드
load_dotenv()

NOTION_API_KEY = os.getenv("NOTION_API_KEY")
NOTION_DATABASE_ID = os.getenv("NOTION_DATABASE_ID")

if not NOTION_API_KEY or not NOTION_DATABASE_ID:
    print("Error: NOTION_API_KEY or NOTION_DATABASE_ID not found in .env file.")
    exit(1)

# Notion 클라이언트 초기화
notion = Client(auth=NOTION_API_KEY)

def record_audio(duration, output_filename):
    """
    지정된 시간 동안 오디오를 녹음하고 파일로 저장합니다.
    """
    sample_rate = 44100  # 샘플링 속도
    print(f"{duration}초 동안 녹음을 시작합니다...")
    recording = sd.rec(int(duration * sample_rate), samplerate=sample_rate, channels=1)
    sd.wait()  # 녹음이 끝날 때까지 대기
    write(output_filename, sample_rate, recording)  # WAV 파일로 저장
    print(f"녹음이 완료되어 '{output_filename}' 파일로 저장되었습니다.")
    return output_filename

def transcribe_audio(audio_path):
    """
    오디오 파일을 Whisper 모델을 사용하여 텍스트로 전사합니다.
    """
    print(f"음성 파일 전사 중: {audio_path} (모델 로딩 및 전사에 시간이 걸릴 수 있습니다)...")
    # 'base' 모델은 가장 빠르지만 정확도가 낮습니다.
    # 더 나은 결과를 원하시면 'tiny', 'small', 'medium', 'large' 등으로 변경하여 테스트해보세요.
    # 모델이 클수록 정확하지만, 요구 사양과 처리 시간이 늘어납니다.
    model = whisper.load_model("base")
    result = model.transcribe(audio_path, verbose=True) # verbose=True로 진행률 표시
    return result["text"]

def upload_to_notion(title, content, database_id):
    """
    전사된 텍스트를 Notion 데이터베이스에 새 페이지로 업로드합니다.
    긴 텍스트는 2000자 단위로 나누어 여러 단락으로 저장합니다.
    """
    print(f"Notion에 '{title}' 업로드 중...")

    # Notion API의 블록당 텍스트 길이 제한(2000자)에 맞춰 텍스트를 분할하여 블록 리스트 생성
    children_blocks = []
    if content:
        for i in range(0, len(content), 2000):
            chunk = content[i:i+2000]
            children_blocks.append(
                {
                    "object": "block",
                    "type": "paragraph",
                    "paragraph": {
                        "rich_text": [
                            {
                                "type": "text",
                                "text": {
                                    "content": chunk
                                }
                            }
                        ]
                    }
                }
            )
    else:
        children_blocks.append(
            {
                "object": "block",
                "type": "paragraph",
                "paragraph": {
                    "rich_text": [
                        { "type": "text", "text": { "content": "" } }
                    ]
                }
            }
        )
    
    try:
        notion.pages.create(
            parent={"database_id": database_id},
            properties={
                "Name": {
                    "title": [
                        {
                            "text": {
                                "content": title
                            }
                        }
                    ]
                }
            },
            children=children_blocks
        )
        print(f"'{title}'이 Notion에 성공적으로 업로드되었습니다.")
    except Exception as e:
        print(f"Notion 업로드 중 오류 발생: {e}")

def main():
    parser = argparse.ArgumentParser(description="음성을 녹음 또는 전사하여 Notion에 업로드합니다.")
    parser.add_argument("audio_file", type=str, nargs='?', default=None, help="전사할 오디오 파일의 경로 (녹음 시에는 사용 안 함)")
    parser.add_argument("--record", action="store_true", help="이 플래그를 사용하면 오디오를 녹음합니다.")
    parser.add_argument("--duration", type=int, default=10, help="녹음할 시간(초). --record 플래그와 함께 사용합니다.")
    
    args = parser.parse_args()

    audio_to_process = None

    if args.record:
        # 녹음 모드
        filename = f"recording_{int(time.time())}.wav"
        audio_to_process = record_audio(duration=args.duration, output_filename=filename)
    elif args.audio_file:
        # 파일 전사 모드
        if not os.path.exists(args.audio_file):
            print(f"오류: 파일이 존재하지 않습니다 - {args.audio_file}")
            exit(1)
        audio_to_process = args.audio_file
    else:
        parser.print_help()
        print("\n오류: 전사할 파일을 지정하거나, --record 옵션을 사용해 녹음을 시작하세요.")
        exit(1)

    # 공통 처리 로직
    file_name = os.path.splitext(os.path.basename(audio_to_process))[0]

    transcribed_text = transcribe_audio(audio_to_process)
    print("\n--- 전사된 텍스트 ---")
    print(transcribed_text)
    print("---------------------\n")

    upload_to_notion(file_name, transcribed_text, NOTION_DATABASE_ID)

if __name__ == "__main__":
    main()
