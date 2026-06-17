import threading
import time
import subprocess
import shutil
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import cv2
import sounddevice as sd
import soundfile as sf


DEFAULT_OUTPUT_DIR = "webcam_recordings"
DEFAULT_FILE_SIZE_GB = 10
DEFAULT_MAX_FILES = 10

DEFAULT_CAMERA_INDEX = 0
DEFAULT_FPS = 15.0
DEFAULT_WIDTH = 1280
DEFAULT_HEIGHT = 720

DEFAULT_EXTENSION = ".mp4"
DEFAULT_FOURCC = "mp4v"

DEFAULT_AUDIO_SAMPLE_RATE = 44100
DEFAULT_AUDIO_CHANNELS = 1

# Estimate based on your measured sample:
# 1 min 55 sec footage = 31.2 MB
SAMPLE_SECONDS = 1 * 60 + 55
SAMPLE_SIZE_MB = 31.2

# Audio adds some size, so this estimate is intentionally slightly higher.
ESTIMATED_MB_PER_SECOND = (SAMPLE_SIZE_MB / SAMPLE_SECONDS) * 1.10


def format_duration(seconds: float) -> str:
    seconds = int(round(seconds))
    days, remainder = divmod(seconds, 24 * 60 * 60)
    hours, remainder = divmod(remainder, 60 * 60)
    minutes, seconds = divmod(remainder, 60)

    parts = []

    if days:
        parts.append(f"{days} day{'s' if days != 1 else ''}")

    if hours:
        parts.append(f"{hours} hr")

    if minutes:
        parts.append(f"{minutes} min")

    if seconds and not days:
        parts.append(f"{seconds} sec")

    if not parts:
        return "0 sec"

    return " ".join(parts)


def estimate_recording_seconds(file_size_gb: int, max_files: int) -> float:
    total_mb = file_size_gb * 1024 * max_files
    return total_mb / ESTIMATED_MB_PER_SECOND


class AudioRecorder:
    def __init__(
        self,
        filename: Path,
        sample_rate: int = DEFAULT_AUDIO_SAMPLE_RATE,
        channels: int = DEFAULT_AUDIO_CHANNELS,
    ):
        self.filename = filename
        self.sample_rate = sample_rate
        self.channels = channels

        self.sound_file = None
        self.stream = None

    def _callback(self, indata, frames, time_info, status):
        if status:
            print(status)

        if self.sound_file is not None:
            self.sound_file.write(indata.copy())

    def start(self) -> None:
        self.sound_file = sf.SoundFile(
            str(self.filename),
            mode="w",
            samplerate=self.sample_rate,
            channels=self.channels,
            subtype="PCM_16",
        )

        self.stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=self.channels,
            callback=self._callback,
        )

        self.stream.start()

    def stop(self) -> None:
        if self.stream is not None:
            self.stream.stop()
            self.stream.close()
            self.stream = None

        if self.sound_file is not None:
            self.sound_file.close()
            self.sound_file = None


class WebcamRecorder:
    def __init__(
        self,
        output_dir: str,
        max_file_size_gb: float,
        max_files: int,
        camera_index: int = DEFAULT_CAMERA_INDEX,
        fps: float = DEFAULT_FPS,
        width: int | None = DEFAULT_WIDTH,
        height: int | None = DEFAULT_HEIGHT,
        extension: str = DEFAULT_EXTENSION,
        fourcc_name: str = DEFAULT_FOURCC,
        audio_sample_rate: int = DEFAULT_AUDIO_SAMPLE_RATE,
        audio_channels: int = DEFAULT_AUDIO_CHANNELS,
        status_callback=None,
    ):
        self.output_dir = Path(output_dir)
        self.max_file_size_bytes = int(max_file_size_gb * 1024**3)
        self.max_files = max_files

        self.camera_index = camera_index
        self.fps = fps
        self.width = width
        self.height = height

        self.extension = extension
        self.fourcc_name = fourcc_name

        self.audio_sample_rate = audio_sample_rate
        self.audio_channels = audio_channels

        self.status_callback = status_callback

        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None

    def log(self, message: str) -> None:
        print(message)

        if self.status_callback is not None:
            self.status_callback(message)

    def measure_actual_fps(self, cap, seconds: float = 3.0) -> float:
        """
        Measures how many frames the camera can actually deliver per second.
        This helps prevent saved videos from playing faster than real time.
        """
        start = time.time()
        frames = 0

        while time.time() - start < seconds:
            ret, _ = cap.read()

            if ret:
                frames += 1

        elapsed = time.time() - start

        if elapsed <= 0 or frames == 0:
            return self.fps

        measured_fps = frames / elapsed
        safe_fps = min(self.fps, measured_fps)
        safe_fps = max(1.0, safe_fps)

        return safe_fps

    def start(self) -> None:
        if self.thread is not None and self.thread.is_alive():
            return

        self.stop_event.clear()
        self.thread = threading.Thread(target=self._record_loop, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()

    def make_base_filename(self) -> str:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"webcam_{timestamp}"

    def get_video_files(self) -> list[Path]:
        return sorted(
            [
                p
                for p in self.output_dir.glob(f"*{self.extension}")
                if not p.name.endswith(".video.mp4")
                and not p.name.endswith(".tmp.mp4")
            ],
            key=lambda p: p.stat().st_mtime,
        )

    def delete_old_files_if_needed(self) -> None:
        video_files = self.get_video_files()

        while len(video_files) > self.max_files:
            oldest = video_files.pop(0)

            try:
                oldest.unlink()
                self.log(f"Deleted oldest recording: {oldest.name}")
            except OSError as exc:
                self.log(f"Could not delete {oldest.name}: {exc}")

    def create_writer(
        self,
        filename: Path,
        fps: float,
        frame_size: tuple[int, int],
    ) -> cv2.VideoWriter:
        fourcc = cv2.VideoWriter_fourcc(*self.fourcc_name)
        writer = cv2.VideoWriter(str(filename), fourcc, fps, frame_size)

        if not writer.isOpened():
            raise RuntimeError(
                f"Could not open video writer for {filename}. "
                f"Try another codec such as mp4v, avc1, H264, or XVID."
            )

        return writer

    @staticmethod
    def overlay_timestamp(frame):
        now_text = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        font = cv2.FONT_HERSHEY_SIMPLEX
        font_scale = 0.8
        thickness = 2
        margin = 12

        text_size, _ = cv2.getTextSize(now_text, font, font_scale, thickness)
        text_width, text_height = text_size

        x = margin
        y = margin + text_height

        cv2.rectangle(
            frame,
            (x - 6, y - text_height - 6),
            (x + text_width + 6, y + 6),
            (0, 0, 0),
            thickness=-1,
        )

        cv2.putText(
            frame,
            now_text,
            (x, y),
            font,
            font_scale,
            (255, 255, 255),
            thickness,
            cv2.LINE_AA,
        )

        return frame

    def check_ffmpeg(self) -> None:
        if shutil.which("ffmpeg") is None:
            raise RuntimeError(
                "FFmpeg was not found. Please install FFmpeg and make sure "
                "the ffmpeg command is available from your terminal."
            )

    def mux_audio_video(
        self,
        video_file: Path,
        audio_file: Path,
        output_file: Path,
    ) -> None:
        """
        Combines the temporary video-only file and audio-only WAV file into
        a final MP4 with audio.
        """
        temp_output = output_file.with_suffix(".tmp.mp4")

        command = [
            "ffmpeg",
            "-y",
            "-i",
            str(video_file),
            "-i",
            str(audio_file),
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-shortest",
            str(temp_output),
        ]

        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        if result.returncode != 0:
            raise RuntimeError(
                "FFmpeg failed while combining audio and video:\n"
                f"{result.stderr}"
            )

        temp_output.replace(output_file)

    def cleanup_temp_files(self, *files: Path) -> None:
        for file in files:
            try:
                if file.exists():
                    file.unlink()
            except OSError as exc:
                self.log(f"Could not delete temporary file {file.name}: {exc}")

    def current_segment_size(self, video_file: Path, audio_file: Path) -> int:
        size = 0

        if video_file.exists():
            size += video_file.stat().st_size

        if audio_file.exists():
            size += audio_file.stat().st_size

        return size

    def start_new_segment(
        self,
        actual_fps: float,
        frame_size: tuple[int, int],
    ):
        base_name = self.make_base_filename()

        final_file = self.output_dir / f"{base_name}{self.extension}"
        temp_video_file = self.output_dir / f"{base_name}.video.mp4"
        temp_audio_file = self.output_dir / f"{base_name}.audio.wav"

        writer = self.create_writer(temp_video_file, actual_fps, frame_size)

        audio_recorder = AudioRecorder(
            temp_audio_file,
            sample_rate=self.audio_sample_rate,
            channels=self.audio_channels,
        )
        audio_recorder.start()

        self.log(f"Started recording: {final_file.name}")

        return final_file, temp_video_file, temp_audio_file, writer, audio_recorder

    def finalize_segment(
        self,
        final_file: Path,
        temp_video_file: Path,
        temp_audio_file: Path,
        writer,
        audio_recorder: AudioRecorder,
    ) -> None:
        if writer is not None:
            writer.release()

        if audio_recorder is not None:
            audio_recorder.stop()

        if temp_video_file.exists() and temp_audio_file.exists():
            self.log(f"Combining audio and video: {final_file.name}")
            self.mux_audio_video(temp_video_file, temp_audio_file, final_file)
            self.log(f"Saved recording with audio: {final_file.name}")

        self.cleanup_temp_files(temp_video_file, temp_audio_file)

    def _record_loop(self) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.delete_old_files_if_needed()

        cap = None
        writer = None
        audio_recorder = None

        final_file = None
        temp_video_file = None
        temp_audio_file = None

        try:
            self.check_ffmpeg()

            cap = cv2.VideoCapture(self.camera_index)

            if not cap.isOpened():
                raise RuntimeError(f"Could not open webcam index {self.camera_index}")

            if self.width is not None:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)

            if self.height is not None:
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)

            actual_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            actual_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            frame_size = (actual_width, actual_height)

            self.log("Measuring actual webcam FPS...")
            actual_fps = self.measure_actual_fps(cap, seconds=3.0)

            self.log(
                f"Recording at {actual_width}x{actual_height}, "
                f"{actual_fps:.2f} FPS with audio"
            )
            self.log(f"Saving to: {self.output_dir.resolve()}")

            (
                final_file,
                temp_video_file,
                temp_audio_file,
                writer,
                audio_recorder,
            ) = self.start_new_segment(actual_fps, frame_size)

            frame_interval = 1.0 / actual_fps
            last_size_check = time.time()

            while not self.stop_event.is_set():
                loop_start = time.time()

                ret, frame = cap.read()

                if not ret:
                    self.log("Failed to read frame. Retrying...")
                    time.sleep(0.1)
                    continue

                frame = self.overlay_timestamp(frame)
                writer.write(frame)

                now = time.time()

                # Check file size about once per second instead of every frame.
                if now - last_size_check >= 1.0:
                    last_size_check = now

                    current_size = self.current_segment_size(
                        temp_video_file,
                        temp_audio_file,
                    )

                    if current_size >= self.max_file_size_bytes:
                        self.log(f"File size limit reached: {final_file.name}")

                        self.finalize_segment(
                            final_file,
                            temp_video_file,
                            temp_audio_file,
                            writer,
                            audio_recorder,
                        )

                        self.delete_old_files_if_needed()

                        (
                            final_file,
                            temp_video_file,
                            temp_audio_file,
                            writer,
                            audio_recorder,
                        ) = self.start_new_segment(actual_fps, frame_size)

                elapsed = time.time() - loop_start
                sleep_time = frame_interval - elapsed

                if sleep_time > 0:
                    time.sleep(sleep_time)

            self.log("Stopping recording...")

            if writer is not None and audio_recorder is not None:
                self.finalize_segment(
                    final_file,
                    temp_video_file,
                    temp_audio_file,
                    writer,
                    audio_recorder,
                )

                writer = None
                audio_recorder = None

        except Exception as exc:
            self.log(f"Error: {exc}")

        finally:
            if writer is not None:
                writer.release()

            if audio_recorder is not None:
                audio_recorder.stop()

            if cap is not None:
                cap.release()

            cv2.destroyAllWindows()

            if temp_video_file is not None and temp_audio_file is not None:
                self.cleanup_temp_files(temp_video_file, temp_audio_file)

            self.delete_old_files_if_needed()
            self.log("Recording stopped cleanly.")


class RecorderApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Webcam Recorder with Audio")
        self.root.geometry("540x440")
        self.root.minsize(540, 440)

        self.recorder: WebcamRecorder | None = None

        self.output_dir_var = tk.StringVar(value=DEFAULT_OUTPUT_DIR)
        self.file_size_var = tk.IntVar(value=DEFAULT_FILE_SIZE_GB)
        self.max_files_var = tk.IntVar(value=DEFAULT_MAX_FILES)

        self.status_var = tk.StringVar(value="Ready.")

        self._build_ui()

    def _build_ui(self) -> None:
        main = ttk.Frame(self.root, padding=16)
        main.pack(fill="both", expand=True)

        title = ttk.Label(
            main,
            text="Webcam Recorder with Audio",
            font=("Segoe UI", 16, "bold"),
        )
        title.pack(anchor="w", pady=(0, 12))

        output_frame = ttk.LabelFrame(main, text="Output folder", padding=12)
        output_frame.pack(fill="x", pady=(0, 12))

        output_row = ttk.Frame(output_frame)
        output_row.pack(fill="x")

        output_entry = ttk.Entry(
            output_row,
            textvariable=self.output_dir_var,
        )
        output_entry.pack(side="left", fill="x", expand=True)

        browse_button = ttk.Button(
            output_row,
            text="Browse",
            command=self.browse_output_folder,
        )
        browse_button.pack(side="left", padx=(8, 0))

        settings_frame = ttk.LabelFrame(main, text="Recording limits", padding=12)
        settings_frame.pack(fill="x", pady=(0, 12))

        self.file_size_label = ttk.Label(settings_frame)
        self.file_size_label.pack(anchor="w")

        self.file_size_slider = ttk.Scale(
            settings_frame,
            from_=1,
            to=100,
            orient="horizontal",
            command=self.on_file_size_slider,
        )
        self.file_size_slider.pack(fill="x", pady=(0, 12))

        self.max_files_label = ttk.Label(settings_frame)
        self.max_files_label.pack(anchor="w")

        self.max_files_slider = ttk.Scale(
            settings_frame,
            from_=1,
            to=50,
            orient="horizontal",
            command=self.on_max_files_slider,
        )
        self.max_files_slider.pack(fill="x")

        self.estimate_label = ttk.Label(
            settings_frame,
            text="Estimated total recording time: calculating...",
            font=("Segoe UI", 10, "bold"),
        )
        self.estimate_label.pack(anchor="w", pady=(12, 0))

        audio_note = ttk.Label(
            settings_frame,
            text=(
                "Audio: default microphone, "
                f"{DEFAULT_AUDIO_SAMPLE_RATE} Hz, "
                f"{DEFAULT_AUDIO_CHANNELS} channel"
            ),
        )
        audio_note.pack(anchor="w", pady=(6, 0))

        self.file_size_slider.set(self.file_size_var.get())
        self.max_files_slider.set(self.max_files_var.get())

        self.update_slider_labels()

        buttons = ttk.Frame(main)
        buttons.pack(fill="x", pady=(4, 12))

        self.start_button = ttk.Button(
            buttons,
            text="Start recording",
            command=self.start_recording,
        )
        self.start_button.pack(side="left", fill="x", expand=True)

        self.stop_button = ttk.Button(
            buttons,
            text="Stop recording",
            command=self.stop_recording,
            state="disabled",
        )
        self.stop_button.pack(side="left", fill="x", expand=True, padx=(8, 0))

        status_frame = ttk.LabelFrame(main, text="Status", padding=12)
        status_frame.pack(fill="both", expand=True)

        status_label = ttk.Label(
            status_frame,
            textvariable=self.status_var,
            wraplength=480,
            justify="left",
        )
        status_label.pack(anchor="nw", fill="both", expand=True)

    def browse_output_folder(self) -> None:
        folder = filedialog.askdirectory()

        if folder:
            self.output_dir_var.set(folder)

    def on_file_size_slider(self, value: str) -> None:
        self.file_size_var.set(round(float(value)))
        self.update_slider_labels()

    def on_max_files_slider(self, value: str) -> None:
        self.max_files_var.set(round(float(value)))
        self.update_slider_labels()

    def update_slider_labels(self) -> None:
        file_size_gb = self.file_size_var.get()
        max_files = self.max_files_var.get()

        if hasattr(self, "file_size_label"):
            self.file_size_label.config(
                text=f"File size limit: {file_size_gb} GB per file"
            )

        if hasattr(self, "max_files_label"):
            self.max_files_label.config(
                text=f"Maximum number of files: {max_files}"
            )

        if hasattr(self, "estimate_label"):
            total_seconds = estimate_recording_seconds(file_size_gb, max_files)
            total_duration = format_duration(total_seconds)

            per_file_seconds = estimate_recording_seconds(file_size_gb, 1)
            per_file_duration = format_duration(per_file_seconds)

            self.estimate_label.config(
                text=(
                    f"Estimated total recording time: {total_duration} "
                    f"({per_file_duration} per file)"
                )
            )

    def set_status_threadsafe(self, message: str) -> None:
        self.root.after(0, lambda: self.status_var.set(message))

    def start_recording(self) -> None:
        output_dir = self.output_dir_var.get().strip()

        if not output_dir:
            messagebox.showerror(
                "Missing output folder",
                "Please choose an output folder.",
            )
            return

        self.recorder = WebcamRecorder(
            output_dir=output_dir,
            max_file_size_gb=self.file_size_var.get(),
            max_files=self.max_files_var.get(),
            camera_index=DEFAULT_CAMERA_INDEX,
            fps=DEFAULT_FPS,
            width=DEFAULT_WIDTH,
            height=DEFAULT_HEIGHT,
            extension=DEFAULT_EXTENSION,
            fourcc_name=DEFAULT_FOURCC,
            audio_sample_rate=DEFAULT_AUDIO_SAMPLE_RATE,
            audio_channels=DEFAULT_AUDIO_CHANNELS,
            status_callback=self.set_status_threadsafe,
        )

        self.recorder.start()

        self.start_button.config(state="disabled")
        self.stop_button.config(state="normal")

        total_seconds = estimate_recording_seconds(
            self.file_size_var.get(),
            self.max_files_var.get(),
        )

        self.status_var.set(
            f"Recording started with audio. "
            f"Estimated total capacity: {format_duration(total_seconds)}."
        )

    def stop_recording(self) -> None:
        if self.recorder is not None:
            self.recorder.stop()

        self.start_button.config(state="normal")
        self.stop_button.config(state="disabled")
        self.status_var.set("Stopping recording...")

    def on_close(self) -> None:
        if self.recorder is not None:
            self.recorder.stop()

        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    app = RecorderApp(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()


if __name__ == "__main__":
    main()