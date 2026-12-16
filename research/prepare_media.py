"""Prepare inspectable media for feature-extraction research.

This utility does not compute CDCP features or predict emotion. Frame sampling,
audio resampling, and their timing must be validated against the training setup.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import wave
from pathlib import Path


def find_ffmpeg(override=None):
    if override:
        return str(override)
    installed = shutil.which("ffmpeg")
    if installed:
        return installed
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError) as exc:
        raise RuntimeError("FFmpeg is unavailable. Provide --ffmpeg or install imageio-ffmpeg.") from exc


def run_ffmpeg(command):
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.PIPE, check=False, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("FFmpeg could not complete media processing.") from exc


def prepare(source, output, ffmpeg=None):
    source, output = Path(source).resolve(), Path(output).resolve()
    if not source.is_file():
        raise ValueError("Input video does not exist.")
    exe = find_ffmpeg(ffmpeg)
    # Refuse to overwrite any previous processing results.
    output.mkdir(parents=True, exist_ok=False)
    frames_dir = output / "frames"
    frames_dir.mkdir()
    base = [exe, "-nostdin", "-v", "error", "-n", "-i", str(source)]
    result = run_ffmpeg(base + ["-map", "0:v:0", "-vf", "fps=1", "-fps_mode", "vfr",
                                 str(frames_dir / "frame_%06d.jpg")])
    if result.returncode:
        raise ValueError("Unable to decode video frames. FFmpeg: " + result.stderr.decode("utf-8", "replace")[-1500:])
    frames = sorted(frames_dir.glob("frame_*.jpg"))
    # A short input can yield no frames at this sampling rate, so that is explicit.
    audio_path = output / "audio_16khz_mono.wav"
    audio_result = run_ffmpeg(base + ["-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000",
                                       "-c:a", "pcm_s16le", str(audio_path)])
    audio = None
    audio_warning = None
    if audio_result.returncode:
        audio_warning = audio_result.stderr.decode("utf-8", "replace")[-1500:].strip()
    else:
        with wave.open(str(audio_path), "rb") as stream:
            audio = {"path": audio_path.name, "sample_rate": stream.getframerate(),
                     "channels": stream.getnchannels(), "samples": stream.getnframes(),
                     "duration_seconds": stream.getnframes() / stream.getframerate()}
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    manifest = {"input_name": source.name, "input_sha256": digest.hexdigest(),
                "audio": audio, "audio_warning": audio_warning,
                "frames": {"directory": "frames", "count": len(frames),
                           "sampling": "FFmpeg fps=1, approximate one frame per second"},
                "note": "Inspection data only. The chosen sampling and resampling are not verified CDCP preprocessing. "
                        "Frame and audio timing are not certified aligned. No emotion prediction is made."}
    (output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("output", type=Path, help="new output directory")
    parser.add_argument("--ffmpeg", help="path to ffmpeg executable")
    args = parser.parse_args()
    try:
        manifest = prepare(args.video, args.output, args.ffmpeg)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(2, f"Preparation failed: {exc}\n")
    print(json.dumps(manifest, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
