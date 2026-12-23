import sys
from pathlib import Path

from faster_whisper import WhisperModel

SUPPORTED_EXTENSIONS = {
    ".mp4",
    ".mkv",
    ".webm",
    ".mov",
    ".avi",
    ".m4v",
    ".mp3",
    ".m4a",
    ".wav",
}


def ask_source_folder() -> Path:
    default_folder = Path.cwd()
    raw_value = input(f"Carpeta con videos (Enter para usar {default_folder}): ").strip()

    source_folder = Path(raw_value).expanduser() if raw_value else default_folder
    if not source_folder.exists() or not source_folder.is_dir():
        raise FileNotFoundError(f"La carpeta no existe: {source_folder}")

    return source_folder


def get_media_files(source_folder: Path) -> list[Path]:
    files = [
        path
        for path in source_folder.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
    ]
    return sorted(files, key=lambda p: p.name.lower())


def ask_output_folder() -> Path:
    default_folder = Path.cwd() / "transcripciones"
    raw_value = input(f"Carpeta salida (Enter para usar {default_folder}): ").strip()

    output_folder = Path(raw_value).expanduser() if raw_value else default_folder
    output_folder.mkdir(parents=True, exist_ok=True)
    return output_folder


def ask_confirmation(total_files: int) -> bool:
    choice = input(f"Se transcribiran {total_files} archivo(s). Continuar? [s/N]: ").strip().lower()
    return choice in {"s", "si", "y", "yes"}


def get_device_and_compute_type() -> tuple[str, str]:
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda", "float16"
    except Exception:
        pass

    return "cpu", "int8"


def build_model() -> WhisperModel:
    device, compute_type = get_device_and_compute_type()

    print(f"\nCargando modelo whisper large-v3 en {device} ({compute_type})...")
    return WhisperModel("large-v3", device=device, compute_type=compute_type)


def format_timestamp(seconds: float) -> str:
    total_ms = max(0, int(round(seconds * 1000)))
    hours = total_ms // 3600000
    minutes = (total_ms % 3600000) // 60000
    secs = (total_ms % 60000) // 1000
    millis = total_ms % 1000
    return f"{hours:02}:{minutes:02}:{secs:02},{millis:03}"


def write_txt(segments, txt_path: Path) -> None:
    with txt_path.open("w", encoding="utf-8") as txt_file:
        for segment in segments:
            line = segment.text.strip()
            if line:
                txt_file.write(line + "\n")


def write_srt(segments, srt_path: Path) -> None:
    with srt_path.open("w", encoding="utf-8") as srt_file:
        index = 1
        for segment in segments:
            text = segment.text.strip()
            if not text:
                continue

            start = format_timestamp(segment.start)
            end = format_timestamp(segment.end)

            srt_file.write(f"{index}\n")
            srt_file.write(f"{start} --> {end}\n")
            srt_file.write(text + "\n\n")
            index += 1


def transcribe_file(model: WhisperModel, media_path: Path, output_folder: Path) -> None:
    print(f"\nTranscribiendo: {media_path.name}")

    segments_iter, info = model.transcribe(
        str(media_path),
        language="en",
        task="transcribe",
        beam_size=10,
        best_of=10,
        patience=1.2,
        temperature=0,
        condition_on_previous_text=True,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
    )

    segments = list(segments_iter)

    txt_path = output_folder / f"{media_path.stem}.txt"
    srt_path = output_folder / f"{media_path.stem}.srt"

    write_txt(segments, txt_path)
    write_srt(segments, srt_path)

    print(
        f"Listo: {media_path.name} | idioma detectado: {info.language} "
        f"(prob: {info.language_probability:.2f})"
    )
    print(f"Guardado TXT: {txt_path}")
    print(f"Guardado SRT: {srt_path}")


def main() -> None:
    print("Transcriptor de videos (Whisper Large-v3)\n")

    try:
        source_folder = ask_source_folder()
        media_files = get_media_files(source_folder)
        if not media_files:
            print("No se encontraron videos/audio compatibles en la carpeta.")
            sys.exit(1)

        print("\nArchivos detectados:")
        for media_file in media_files:
            print(f"- {media_file.name}")

        if not ask_confirmation(len(media_files)):
            print("Operacion cancelada.")
            sys.exit(0)

        output_folder = ask_output_folder()
        model = build_model()

        for media_file in media_files:
            transcribe_file(model, media_file, output_folder)

        print("\nTranscripcion completada para todos los archivos.")
    except KeyboardInterrupt:
        print("\nOperacion cancelada por el usuario.")
        sys.exit(1)
    except Exception as exc:
        print(f"\nOcurrio un error: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
