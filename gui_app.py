import logging
import os
import sys
import traceback

# --- 파일 로깅 설정 (가장 먼저 실행) ---
# 실행 파일의 위치를 기준으로 로그 파일을 생성합니다.
log_folder = os.path.dirname(sys.argv[0])
log_file = os.path.join(log_folder, 'debug.log')

# 이전 로그 파일 삭제
if os.path.exists(log_file):
    os.remove(log_file)

logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(levelname)s - %(message)s',
    filename=log_file,
    filemode='w'
)

def handle_exception(exc_type, exc_value, exc_traceback):
    """모든 예외를 로그 파일에 기록하는 핸들러"""
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return
    logging.error("Unhandled exception:", exc_info=(exc_type, exc_value, exc_traceback))

sys.excepthook = handle_exception

logging.info("--- Application starting ---")
logging.info(f"Python version: {sys.version}")
logging.info(f"Execution path: {sys.argv[0]}")
logging.info(f"Current working directory: {os.getcwd()}")
# --- 로깅 설정 끝 ---


try:
    logging.info("Importing libraries...")
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext
    import threading
    import queue
    import time
    import whisper
    import sounddevice as sd
    from scipy.io.wavfile import write
    from notion_client import Client
    from dotenv import load_dotenv
    logging.info("All libraries imported successfully.")

    # 기존 스크립트의 핵심 로직
    # --------------------------------------------------
    logging.info("Loading .env file...")
    load_dotenv()
    NOTION_API_KEY = os.getenv("NOTION_API_KEY")
    NOTION_DATABASE_ID = os.getenv("NOTION_DATABASE_ID")
    logging.info(f"Notion API Key Loaded: {'Yes' if NOTION_API_KEY else 'No'}")
    logging.info(f"Notion DB ID Loaded: {'Yes' if NOTION_DATABASE_ID else 'No'}")

    notion = None
    if NOTION_API_KEY and NOTION_DATABASE_ID:
        logging.info("Initializing Notion client...")
        notion = Client(auth=NOTION_API_KEY)
        logging.info("Notion client initialized.")

    def record_audio(duration, output_filename, status_queue):
        # ... (이하 로직은 이전과 동일, 내부 print는 status_queue.put으로 대체)
        sample_rate = 44100
        status_queue.put(f"{duration}초 동안 녹음을 시작합니다...")
        logging.info(f"Recording for {duration} seconds.")
        recording = sd.rec(int(duration * sample_rate), samplerate=sample_rate, channels=1)
        sd.wait()
        write(output_filename, sample_rate, recording)
        status_queue.put(f"녹음이 완료되어 '{output_filename}' 파일로 저장되었습니다.")
        logging.info(f"Recording saved to {output_filename}.")
        return output_filename

    def transcribe_audio(audio_path, status_queue):
        status_queue.put(f"음성 파일 전사 중: {audio_path}")
        status_queue.put("(모델 로딩 및 전사에 시간이 걸릴 수 있습니다...)")
        logging.info(f"Starting transcription for {audio_path}")
        model = whisper.load_model("base")
        logging.info("Whisper model 'base' loaded.")
        result = model.transcribe(audio_path, verbose=False)
        status_queue.put("전사 완료.")
        logging.info("Transcription finished.")
        return result["text"]

    def upload_to_notion(title, content, database_id, status_queue):
        if not notion:
            msg = "Notion 클라이언트가 초기화되지 않았습니다."
            status_queue.put(msg)
            logging.error(msg)
            return
        status_queue.put(f"Notion에 '{title}' 업로드 중...")
        logging.info(f"Uploading '{title}' to Notion.")
        children_blocks = []
        if content:
            for i in range(0, len(content), 2000):
                chunk = content[i:i+2000]
                children_blocks.append({"object": "block", "type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "text": {"content": chunk}}]}})
        else:
            children_blocks.append({"object": "block", "type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "text": {"content": ""}}]}})
        
        notion.pages.create(parent={"database_id": database_id}, properties={"Name": {"title": [{"text": {"content": title}}]}}, children=children_blocks)
        status_queue.put(f"'{title}'이 Notion에 성공적으로 업로드되었습니다.")
        logging.info(f"Successfully uploaded '{title}'.")
    # --------------------------------------------------

    class App:
        # ... (App 클래스 코드는 이전과 동일)
        def __init__(self, root):
            self.root = root
            self.root.title("Notion 회의록 자동화")
            self.root.geometry("500x400")

            self.status_queue = queue.Queue()
            
            self.mode = tk.StringVar(value="file")
            tk.Radiobutton(root, text="파일 변환", variable=self.mode, value="file", command=self.toggle_mode).pack(anchor=tk.W, padx=10, pady=5)
            tk.Radiobutton(root, text="실시간 녹음", variable=self.mode, value="record", command=self.toggle_mode).pack(anchor=tk.W, padx=10)

            self.file_frame = tk.Frame(root)
            self.file_path = tk.StringVar()
            tk.Button(self.file_frame, text="파일 선택", command=self.select_file).pack(side=tk.LEFT, padx=5)
            tk.Label(self.file_frame, textvariable=self.file_path, wraplength=380).pack(side=tk.LEFT)
            
            self.record_frame = tk.Frame(root)
            tk.Label(self.record_frame, text="녹음 시간(초):").pack(side=tk.LEFT, padx=5)
            self.duration_entry = tk.Entry(self.record_frame, width=10)
            self.duration_entry.pack(side=tk.LEFT)
            self.duration_entry.insert(0, "60")

            self.toggle_mode()

            self.start_button = tk.Button(root, text="작업 시작", command=self.start_task, font=("", 12))
            self.start_button.pack(pady=10)

            self.status_text = scrolledtext.ScrolledText(root, wrap=tk.WORD, height=15)
            self.status_text.pack(padx=10, pady=10, fill=tk.BOTH, expand=True)

            self.process_queue()

        def toggle_mode(self):
            if self.mode.get() == "file":
                self.record_frame.pack_forget()
                self.file_frame.pack(pady=5, padx=5)
            else:
                self.file_frame.pack_forget()
                self.record_frame.pack(pady=5, padx=5)

        def select_file(self):
            path = filedialog.askopenfilename()
            if path:
                self.file_path.set(path)
                logging.info(f"File selected: {path}")

        def process_queue(self):
            try:
                message = self.status_queue.get_nowait()
                self.status_text.insert(tk.END, message + '\n')
                self.status_text.see(tk.END)
            except queue.Empty:
                pass
            self.root.after(100, self.process_queue)

        def start_task(self):
            self.start_button.config(state=tk.DISABLED)
            self.status_text.delete(1.0, tk.END)
            
            if self.mode.get() == "file":
                file_to_process = self.file_path.get()
                if not file_to_process:
                    messagebox.showerror("오류", "파일을 선택해주세요.")
                    self.start_button.config(state=tk.NORMAL)
                    return
                thread = threading.Thread(target=self.run_file_task, args=(file_to_process,), daemon=True)

            else: # record mode
                try:
                    duration = int(self.duration_entry.get())
                    if duration <= 0:
                        raise ValueError
                    thread = threading.Thread(target=self.run_record_task, args=(duration,), daemon=True)
                except ValueError:
                    messagebox.showerror("오류", "녹음 시간을 올바른 숫자로 입력해주세요.")
                    self.start_button.config(state=tk.NORMAL)
                    return
            
            thread.start()

        def run_file_task(self, file_path):
            try:
                file_name = os.path.splitext(os.path.basename(file_path))[0]
                transcribed_text = transcribe_audio(file_path, self.status_queue)
                upload_to_notion(file_name, transcribed_text, NOTION_DATABASE_ID, self.status_queue)
            finally:
                self.start_button.config(state=tk.NORMAL)

        def run_record_task(self, duration):
            try:
                filename = f"recording_{int(time.time())}.wav"
                audio_file = record_audio(duration, filename, self.status_queue)
                file_name = os.path.splitext(os.path.basename(audio_file))[0]
                transcribed_text = transcribe_audio(audio_file, self.status_queue)
                upload_to_notion(file_name, transcribed_text, NOTION_DATABASE_ID, self.status_queue)
            finally:
                self.start_button.config(state=tk.NORMAL)

    if __name__ == "__main__":
        logging.info("Starting GUI main loop.")
        if not all([NOTION_API_KEY, NOTION_DATABASE_ID, notion]):
            logging.error("Notion environment variables not set correctly.")
            messagebox.showerror("환경설정 오류", ".env 파일에 Notion API 키와 데이터베이스 ID가 올바르게 설정되었는지 확인해주세요.")
        else:
            root = tk.Tk()
            app = App(root)
            root.mainloop()
        logging.info("--- Application finished normally ---")

except Exception as e:
    # 이 블록은 라이브러리 임포트 실패 등 최상위 레벨 오류를 잡기 위함
    logging.error("A critical error occurred during initialization.")
    logging.exception(e)
    try:
        # GUI 라이브러리가 로드되었을 경우에만 메시지 박스 표시 시도
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("치명적 오류", f"프로그램 초기화 중 오류가 발생했습니다.\n\n{e}\n\n자세한 내용은 debug.log 파일을 확인하세요.")
    except:
        pass
