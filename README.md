# Webcam Recorder with Audio

A simple Python desktop app for recording webcam video with microphone audio. The app saves recordings as `.mp4` files, rotates files by size, and automatically deletes the oldest recordings once the maximum number of files is exceeded.

The app includes a Tkinter user interface where you can choose:

- Output folder
- Maximum file size per recording
- Maximum number of saved recordings

It also shows an estimated total recording capacity based on the selected file size and number of files.

---

## Features

- Record webcam video
- Record microphone audio
- Save final recordings as `.mp4`
- Overlay timestamp on video frames
- Split recordings when a file-size limit is reached
- Automatically delete the oldest files after the file-count limit is exceeded
- Estimate total recording time in the UI
- Choose output folder from the UI
- Start and stop recording from the UI

---

## How It Works

OpenCV is used to capture and write the webcam video. Since OpenCV does not record microphone audio, the app records audio separately using `sounddevice` and `soundfile`.

For each recording segment, the app temporarily creates:

- a video-only `.mp4` file
- an audio-only `.wav` file

When a segment is finished, FFmpeg combines the temporary video and audio files into a final `.mp4` file with audio. The temporary files are then deleted.

---

## Requirements

### Python

Python 3.10 or newer is recommended.

### Python Packages

Install the required Python packages:

```bash
pip install opencv-python sounddevice soundfile numpy
```

### FFmpeg

FFmpeg must be installed separately and available from your terminal as `ffmpeg`.

Check whether FFmpeg is installed:

```bash
ffmpeg -version
```

If FFmpeg is installed correctly, this command will print version information.

You can also check whether Python can find FFmpeg:

```python
import shutil
print(shutil.which("ffmpeg"))
```

If this prints a file path, the recorder should be able to use FFmpeg.

---

## Installing FFmpeg

For installation instructions, see the official FFmpeg download page:

[https://ffmpeg.org/download.html](https://ffmpeg.org/download.html)

After installing FFmpeg, verify that it is available from your terminal:

```bash
ffmpeg -version
```

---

## Usage

1. Clone this repository:

```bash
git clone https://github.com/YOUR_USERNAME/YOUR_REPOSITORY_NAME.git
cd YOUR_REPOSITORY_NAME
```

2. Install dependencies:

```bash
pip install opencv-python sounddevice soundfile numpy
```

3. Make sure FFmpeg is installed:

```bash
ffmpeg -version
```

4. Run the app:

```bash
python webcam_recorder.py
```

5. In the app:
   - Choose an output folder.
   - Select the maximum file size per recording.
   - Select the maximum number of files to keep.
   - Click **Start recording**.
   - Click **Stop recording** when finished.

---

## Configuration

The default settings are defined near the top of the Python file:

```python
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
```

You can edit these constants to change the default behavior.

---

## File Rotation Behavior

The app saves recordings until the current segment reaches the selected file-size limit. When that happens:

1. The current segment is finalized.
2. Audio and video are combined into a final `.mp4` file.
3. A new recording segment starts automatically.
4. If the total number of saved recordings is greater than the selected maximum, the oldest recording is deleted.

For example, if the maximum number of files is set to `10`, the app keeps the newest 10 recordings and deletes older ones.

---

## Recording-Time Estimate

The UI estimates total recording capacity using a sample-based bitrate estimate. The estimate is approximate because actual file size depends on:

- webcam resolution
- frame rate
- lighting and scene complexity
- audio bitrate
- selected codec
- FFmpeg output behavior

The final `.mp4` file size may be slightly different from the selected limit because the app records temporary video/audio files first and combines them after the segment is closed.

---

## Troubleshooting

### `ffmpeg` is not recognized

FFmpeg is either not installed or not added to your system `PATH`.

Try:

```bash
ffmpeg -version
```

If that fails, install FFmpeg using the guide linked above and make sure FFmpeg is available from your terminal.

After changing your `PATH`, close and reopen your terminal.

---

### No microphone audio is recorded

Check that:

- your microphone is connected
- your operating system allows microphone access
- the default microphone input is correct
- no other app is exclusively using the microphone

You can also test available audio devices with Python:

```python
import sounddevice as sd
print(sd.query_devices())
```

---

### Webcam cannot be opened

If you see an error such as:

```text
Could not open webcam index 0
```

try changing the camera index:

```python
DEFAULT_CAMERA_INDEX = 1
```

or another available index.

---

### Video plays too fast or too slow

The app measures the actual webcam FPS before recording. If playback timing is still off, try lowering the default FPS:

```python
DEFAULT_FPS = 10.0
```

---

### Video writer cannot be opened

If you see an error related to the video writer or codec, try changing the codec:

```python
DEFAULT_FOURCC = "mp4v"
```

Other possible values include:

```python
DEFAULT_FOURCC = "avc1"
DEFAULT_FOURCC = "XVID"
```

Codec support depends on your operating system and installed video backends.

---

## Notes

- The app uses the system's default microphone.
- The app uses the selected/default webcam index.
- Temporary `.video.mp4` and `.audio.wav` files are deleted after the final `.mp4` file is created.
- The app is intended for local recording and file rotation, not live streaming.

---

## License

Choose a license that fits your project. If you are unsure, the MIT License is a common permissive option for small open-source projects.

---

## Acknowledgments

This project uses:

- [OpenCV](https://opencv.org/) for webcam video capture and video writing
- [sounddevice](https://python-sounddevice.readthedocs.io/) for microphone input
- [soundfile](https://python-soundfile.readthedocs.io/) for audio file writing
- [FFmpeg](https://ffmpeg.org/) for combining audio and video
