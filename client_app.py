import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, simpledialog
import threading
import queue
import requests
import os
import time

class ClientApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Notion Transcriber Client")
        self.root.geometry("600x500")

        self.status_queue = queue.Queue()
        self.server_ip = tk.StringVar(value="121.167.96.140") # Default to the IP provided by the user
        
        # --- UI Elements ---
        # Server IP Input
        tk.Label(root, text="Server IP Address:").pack(anchor=tk.W, padx=10, pady=5)
        tk.Entry(root, textvariable=self.server_ip, width=30).pack(anchor=tk.W, padx=10)

        # Mode Selection
        self.mode = tk.StringVar(value="file")
        tk.Radiobutton(root, text="파일 전사 (오디오 파일 업로드)", variable=self.mode, value="file", command=self.toggle_mode).pack(anchor=tk.W, padx=10, pady=5)
        tk.Radiobutton(root, text="서버에서 녹음 시작", variable=self.mode, value="record", command=self.toggle_mode).pack(anchor=tk.W, padx=10)

        # File Mode Frame
        self.file_frame = tk.Frame(root)
        self.file_path = tk.StringVar()
        tk.Button(self.file_frame, text="파일 선택", command=self.select_file).pack(side=tk.LEFT, padx=5)
        tk.Label(self.file_frame, textvariable=self.file_path, wraplength=450).pack(side=tk.LEFT)
        
        # Record Mode Frame
        self.record_frame = tk.Frame(root)
        tk.Label(self.record_frame, text="녹음 시간(초):").pack(side=tk.LEFT, padx=5)
        self.duration_entry = tk.Entry(self.record_frame, width=10)
        self.duration_entry.pack(side=tk.LEFT)
        self.duration_entry.insert(0, "60")

        self.toggle_mode() # Set initial mode

        # Start Button
        self.start_button = tk.Button(root, text="작업 시작", command=self.start_task, font=("", 12))
        self.start_button.pack(pady=10)

        # Status Log
        self.status_text = scrolledtext.ScrolledText(root, wrap=tk.WORD, height=15)
        self.status_text.pack(padx=10, pady=10, fill=tk.BOTH, expand=True)

        self.process_queue() # Start checking the queue for status updates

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
            self.status_queue.put(f"파일 선택됨: {os.path.basename(path)}")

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
        self.status_queue.put("작업 요청 중...")

        server_address = self.server_ip.get()
        if not server_address:
            messagebox.showerror("오류", "서버 IP 주소를 입력해주세요.")
            self.start_button.config(state=tk.NORMAL)
            return

        if self.mode.get() == "file":
            file_to_upload = self.file_path.get()
            if not file_to_upload or not os.path.exists(file_to_upload):
                messagebox.showerror("오류", "유효한 오디오 파일을 선택해주세요.")
                self.start_button.config(state=tk.NORMAL)
                return
            thread = threading.Thread(target=self.send_transcribe_file_request, args=(server_address, file_to_upload,), daemon=True)

        else: # record mode
            try:
                duration = int(self.duration_entry.get())
                if duration <= 0:
                    raise ValueError
                thread = threading.Thread(target=self.send_record_request, args=(server_address, duration,), daemon=True)
            except ValueError:
                messagebox.showerror("오류", "녹음 시간을 올바른 숫자로 입력해주세요.")
                self.start_button.config(state=tk.NORMAL)
                return
        
        thread.start()

    def send_transcribe_file_request(self, server_address, file_path):
        try:
            url = f"http://{server_address}:8000/transcribe-file/"
            self.status_queue.put(f"서버 '{server_address}'에 파일 업로드 요청 중...")
            with open(file_path, "rb") as f:
                files = {'file': (os.path.basename(file_path), f, 'audio/wav')} # Assuming wav, but can be m4a/mp3 etc.
                response = requests.post(url, files=files)
            
            response.raise_for_status() # Raise an exception for bad status codes
            response_json = response.json()
            self.status_queue.put(f"서버 응답: {response_json.get('message', '응답 없음')}")
            self.status_queue.put("파일 전사 요청 완료. 서버에서 백그라운드 작업을 처리합니다.")
        except requests.exceptions.ConnectionError:
            self.status_queue.put(f"오류: 서버 '{server_address}:8000'에 연결할 수 없습니다. 서버가 실행 중인지, IP 주소가 올바른지 확인하세요.")
        except requests.exceptions.RequestException as e:
            self.status_queue.put(f"오류 발생: {e}")
            if hasattr(e, 'response') and e.response is not None:
                self.status_queue.put(f"서버 오류 상세: {e.response.text}")
        except Exception as e:
            self.status_queue.put(f"예상치 못한 오류: {e}")
        finally:
            self.start_button.config(state=tk.NORMAL)

    def send_record_request(self, server_address, duration):
        try:
            url = f"http://{server_address}:8000/record-and-transcribe/"
            self.status_queue.put(f"서버 '{server_address}'에 녹음 요청 중 (시간: {duration}초)...")
            params = {"duration": duration}
            response = requests.post(url, params=params)
            
            response.raise_for_status()
            response_json = response.json()
            self.status_queue.put(f"서버 응답: {response_json.get('message', '응답 없음')}")
            self.status_queue.put("녹음 및 전사 요청 완료. 서버에서 백그라운드 작업을 처리합니다.")
        except requests.exceptions.ConnectionError:
            self.status_queue.put(f"오류: 서버 '{server_address}:8000'에 연결할 수 없습니다. 서버가 실행 중인지, IP 주소가 올바른지 확인하세요.")
        except requests.exceptions.RequestException as e:
            self.status_queue.put(f"오류 발생: {e}")
            if hasattr(e, 'response') and e.response is not None:
                self.status_queue.put(f"서버 오류 상세: {e.response.text}")
        except Exception as e:
            self.status_queue.put(f"예상치 못한 오류: {e}")
        finally:
            self.start_button.config(state=tk.NORMAL)

if __name__ == "__main__":
    root = tk.Tk()
    app = ClientApp(root)
    root.mainloop()
