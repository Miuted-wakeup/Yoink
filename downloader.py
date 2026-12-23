from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
from typing import TextIO

from core import (
    ALL_FORMATS,
    AUDIO_FORMATS,
    AUDIO_QUALITIES,
    VIDEO_FORMATS,
    VIDEO_QUALITIES,
    DownloadOptions,
    download_media,
    get_available_qualities,
    is_audio_format,
)


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _read_urls_file(file_path: Path) -> list[str]:
    if not file_path.is_file():
        raise FileNotFoundError(f"No existe el archivo de URLs: {file_path}")
    urls: list[str] = []
    for raw_line in file_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        urls.append(line)
    return urls


def _ask_download_mode() -> str:
    while True:
        choice = input("\n¿Descargar uno o varios videos? [u/v]: ").strip().lower()
        if choice in {"u", "uno", "1"}:
            return "single"
        if choice in {"v", "varios", "m"}:
            return "batch"
        print("Ingresa 'u' para uno o 'v' para varios.")


def _ask_single_url() -> str:
    while True:
        url = input("Pega el link de YouTube: ").strip()
        if url:
            return url
        print("El link no puede estar vacío. Intenta de nuevo.")


def _ask_batch_urls() -> list[str]:
    urls: list[str] = []
    print("\nIngresa los links de YouTube (deja en blanco para terminar):")
    counter = 1
    while True:
        url = input(f"Link {counter}: ").strip()
        if not url:
            if urls:
                break
            print("Debes ingresar al menos un link.")
            continue
        urls.append(url)
        counter += 1
    return urls


def _ask_format() -> str:
    formats = list(ALL_FORMATS)
    print("\nFormatos disponibles:")
    for idx, fmt in enumerate(formats, start=1):
        kind = "Audio" if is_audio_format(fmt) else "Video"
        print(f"{idx}. {fmt} ({kind})")

    while True:
        choice = input("Elige el formato por número o nombre [1 = mp4]: ").strip().lower()
        if not choice:
            return "mp4"
        if choice in formats:
            return choice
        if choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(formats):
                return formats[idx - 1]
        print("Opción inválida. Intenta de nuevo.")


def _ask_video_quality(urls: list[str], allow_playlist: bool) -> str:
    print(f"\nDetectando calidades para {len(urls)} URL(s)...")
    detected = get_available_qualities(urls, allow_playlist=allow_playlist)
    options = ["best"] + [str(h) for h in detected if str(h) in VIDEO_QUALITIES]
    if len(options) == 1:
        options = list(VIDEO_QUALITIES)

    print("\nCalidades de video disponibles:")
    for idx, q in enumerate(options, start=1):
        label = "Máxima disponible (best)" if q == "best" else f"{q}p"
        print(f"{idx}. {label}")

    while True:
        choice = input("Elige una opción por número [1 = best]: ").strip()
        if not choice:
            return "best"
        if choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(options):
                return options[idx - 1]
        print("Opción fuera de rango. Intenta de nuevo.")


def _ask_audio_quality() -> str:
    labels = {
        "0": "Mejor VBR (0)",
        "320": "320 kbps",
        "256": "256 kbps",
        "192": "192 kbps",
        "128": "128 kbps",
        "96": "96 kbps",
    }
    print("\nCalidades de audio:")
    for idx, q in enumerate(AUDIO_QUALITIES, start=1):
        print(f"{idx}. {labels.get(q, q)}")

    while True:
        choice = input("Elige una opción por número [1 = Mejor VBR]: ").strip()
        if not choice:
            return "0"
        if choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(AUDIO_QUALITIES):
                return AUDIO_QUALITIES[idx - 1]
        print("Opción fuera de rango. Intenta de nuevo.")


def _ask_yes_no(prompt: str, default: bool = False) -> bool:
    suffix = "[S/n]" if default else "[s/N]"
    choice = input(f"{prompt} {suffix}: ").strip().lower()
    if not choice:
        return default
    return choice in {"s", "si", "sí", "y", "yes"}


def _ask_destination_folder() -> Path:
    default_folder = Path.cwd()
    raw_value = input(f"Carpeta destino (Enter para usar {default_folder}): ").strip()
    destination = Path(raw_value).expanduser() if raw_value else default_folder
    destination.mkdir(parents=True, exist_ok=True)
    return destination


def run_interactive() -> int:
    print("YouTube Downloader (yt-dlp + ffmpeg)")

    mode = _ask_download_mode()
    urls = [_ask_single_url()] if mode == "single" else _ask_batch_urls()
    allow_playlist = _ask_yes_no("¿Permitir descargar playlist completa si el link es una lista?", default=False)
    media_format = _ask_format()

    if is_audio_format(media_format):
        video_quality = "best"
        audio_quality = _ask_audio_quality()
    else:
        video_quality = _ask_video_quality(urls, allow_playlist=allow_playlist)
        audio_quality = "0"

    destination_folder = _ask_destination_folder()
    embed_metadata = _ask_yes_no("¿Incrustar metadatos?", default=False)
    embed_thumbnail = _ask_yes_no("¿Incrustar miniatura (portada)?", default=False)
    download_subtitles = (
        False
        if is_audio_format(media_format)
        else _ask_yes_no("¿Descargar subtítulos (es, en)?", default=False)
    )

    options = DownloadOptions(
        urls=urls,
        output_dir=destination_folder,
        media_format=media_format,
        video_quality=video_quality,
        audio_quality=audio_quality,
        allow_playlist=allow_playlist,
        embed_metadata=embed_metadata,
        embed_thumbnail=embed_thumbnail,
        download_subtitles=download_subtitles,
    )

    def _log(level: str, msg: str) -> None:
        prefix = {"warning": "⚠ ", "error": "✗ ", "success": "✓ "}.get(level, "")
        print(f"{prefix}{msg}")

    print(f"\nDescargando {len(urls)} elemento(s) en {media_format} hacia: {destination_folder}")
    results = download_media(options, log_cb=_log)
    ok = all(r.success for r in results)
    if ok:
        print("\n✓ Todas las descargas completadas.")
        return 0
    print("\n⚠ Algunas descargas fallaron.")
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ytdl",
        description=(
            "Descargador rápido de videos y audio de YouTube (yt-dlp + ffmpeg). "
            "Si se ejecuta sin argumentos, inicia el modo interactivo."
        ),
    )
    parser.add_argument(
        "urls",
        nargs="*",
        help="Una o más URLs de YouTube a descargar.",
    )
    parser.add_argument(
        "--urls-file",
        type=Path,
        default=None,
        help="Archivo de texto con URLs (una por línea; ignora líneas vacías y #).",
    )
    parser.add_argument(
        "-f",
        "--format",
        dest="media_format",
        choices=ALL_FORMATS,
        default="mp4",
        help="Formato de salida (video: mp4, mkv, webm; audio: mp3, m4a, wav, flac, opus). Default: mp4.",
    )
    parser.add_argument(
        "-q",
        "--quality",
        dest="video_quality",
        choices=VIDEO_QUALITIES,
        default="best",
        help="Calidad máxima de video (best, 2160, 1440, 1080, 720, 480, 360, 240). Default: best.",
    )
    parser.add_argument(
        "--audio-quality",
        choices=AUDIO_QUALITIES,
        default="0",
        help="Calidad de audio para extracción (0=mejor VBR, 320, 256, 192, 128, 96). Default: 0.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("."),
        help="Carpeta destino. Default: carpeta actual.",
    )
    parser.add_argument(
        "--playlist",
        action="store_true",
        help="Permitir descargar listas de reproducción completas.",
    )
    parser.add_argument(
        "--embed-metadata",
        action="store_true",
        help="Incrustar metadatos en el archivo final.",
    )
    parser.add_argument(
        "--embed-thumbnail",
        action="store_true",
        help="Incrustar miniatura como portada (no aplica a WAV/WEBM).",
    )
    parser.add_argument(
        "--subtitles",
        action="store_true",
        help="Descargar subtítulos (solo video).",
    )
    parser.add_argument(
        "--sub-lang",
        default="es,en",
        help="Idiomas de subtítulos separados por coma. Default: es,en.",
    )
    parser.add_argument(
        "--template",
        default="%(title)s.%(ext)s",
        help="Plantilla de nombre de archivo yt-dlp. Default: %%(title)s.%%(ext)s.",
    )
    parser.add_argument(
        "--list-qualities",
        action="store_true",
        help="Lista las resoluciones de video disponibles sin descargar.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Imprime el resultado final en formato JSON limpio por stdout.",
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Fuerza el modo interactivo por consola.",
    )
    return parser


def _make_cli_logger(stream: TextIO) -> callable:
    def _log(level: str, msg: str) -> None:
        prefix = {"warning": "WARN: ", "error": "ERR: ", "success": "OK: "}.get(level, "")
        print(f"{prefix}{msg}", file=stream, flush=True)

    return _log


def run_cli(args: argparse.Namespace) -> int:
    urls: list[str] = [u.strip() for u in args.urls if u.strip()]
    if args.urls_file is not None:
        urls.extend(_read_urls_file(args.urls_file))

    if not urls:
        msg = "Debes especificar al menos una URL o --urls-file."
        if args.json:
            print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False))
        else:
            print(f"Error: {msg}", file=sys.stderr)
        return 2

    if args.list_qualities:
        qualities = get_available_qualities(urls, allow_playlist=args.playlist)
        if args.json:
            print(json.dumps({"ok": True, "qualities": qualities}, ensure_ascii=False))
        else:
            if qualities:
                print("Resoluciones disponibles:", ", ".join(f"{q}p" for q in qualities))
            else:
                print("No se detectaron resoluciones de video.")
        return 0

    log_stream = sys.stderr if args.json else sys.stdout
    options = DownloadOptions(
        urls=urls,
        output_dir=args.output.expanduser(),
        media_format=args.media_format,
        video_quality=args.video_quality,
        audio_quality=args.audio_quality,
        allow_playlist=args.playlist,
        embed_metadata=args.embed_metadata,
        embed_thumbnail=args.embed_thumbnail,
        download_subtitles=args.subtitles,
        subtitle_langs=args.sub_lang,
        filename_template=args.template,
    )

    results = download_media(options, log_cb=_make_cli_logger(log_stream))
    all_ok = all(r.success for r in results)

    if args.json:
        payload = {
            "ok": all_ok,
            "format": options.media_format,
            "output_dir": str(options.output_dir),
            "results": [asdict(r) for r in results],
        }
        print(json.dumps(payload, ensure_ascii=False))
    else:
        ok_count = sum(1 for r in results if r.success)
        print(f"\nResumen: {ok_count}/{len(results)} completado(s).")

    return 0 if all_ok else 1


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    raw_argv = sys.argv[1:] if argv is None else argv

    if not raw_argv:
        return run_interactive()

    parser = build_parser()
    args = parser.parse_args(raw_argv)

    if args.interactive:
        return run_interactive()

    return run_cli(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nOperación cancelada por el usuario.", file=sys.stderr)
        sys.exit(130)
    except Exception as exc:
        print(f"\nError: {exc}", file=sys.stderr)
        sys.exit(1)
