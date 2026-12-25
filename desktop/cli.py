from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
from typing import TextIO

from desktop import updates
from engine.core import (
    ALL_FORMATS,
    AUDIO_QUALITIES,
    VIDEO_FORMATS,
    DownloadOptions,
    DownloadResult,
    download_media,
    get_available_qualities,
)
from engine.media import AnalysisError, DownloadChoice, MediaAnalysis, MediaKind
from engine.universal import (
    DEFAULT_TEMPLATE,
    CookieSource,
    UniversalOptions,
    analyze_url,
    download_choice,
    pick_choice,
)

# Formats that only make sense after analyzing the link.
ANALYSIS_FORMATS: tuple[str, ...] = ("original", "jpg", "png", "gif")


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


def _ask_urls() -> list[str]:
    urls: list[str] = []
    print("\nPega uno o varios links (deja en blanco para terminar):")
    while True:
        url = input(f"Link {len(urls) + 1}: ").strip()
        if not url:
            if urls:
                return urls
            print("Debes ingresar al menos un link.")
            continue
        urls.extend(url.split())


def _parse_selection(text: str, total: int) -> list[int] | None:
    """Parse "1,3-5" into zero-based positions; None if anything is out of range."""
    selected: list[int] = []
    for token in text.replace(",", " ").split():
        first, _, last = token.partition("-")
        if not first.isdigit() or (last and not last.isdigit()):
            return None
        start, end = int(first), int(last or first)
        if not 1 <= start <= end <= total:
            return None
        selected.extend(i for i in range(start - 1, end) if i not in selected)
    return selected or None


def _describe(choice: DownloadChoice) -> str:
    detail = f"  ({choice.detail})" if choice.detail else ""
    mark = "  [recomendada]" if choice.recommended else ""
    return f"{choice.label}{detail}{mark}"


def _ask_choices(analysis: MediaAnalysis) -> list[DownloadChoice]:
    print(f"\n{analysis.site} · {analysis.title}")
    for number, choice in enumerate(analysis.choices, start=1):
        print(f"{number:>3}. {_describe(choice)}")
    while True:
        text = input("Elige una o varias opciones (ej. 1,3 o 2-4) [Enter = recomendada]: ").strip()
        if not text:
            return [analysis.recommended]
        positions = _parse_selection(text, len(analysis.choices))
        if positions is not None:
            return [analysis.choices[i] for i in positions]
        print("Opción inválida. Intenta de nuevo.")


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
    raw_value = input(f"Carpeta destino (Enter para usar {default_folder}): ").strip().strip('"')
    destination = Path(raw_value).expanduser() if raw_value else default_folder
    destination.mkdir(parents=True, exist_ok=True)
    return destination


def _ask_session() -> CookieSource:
    value = input(
        "Para reintentar con tu sesión escribe la ruta de cookies.txt o 'firefox' "
        "(Enter para omitir): "
    ).strip().strip('"')
    if not value:
        return CookieSource()
    if value.lower() == "firefox":
        return CookieSource("firefox")
    return CookieSource("file", value)


def _interactive_analysis(
    url: str, cookies: CookieSource, allow_playlist: bool
) -> tuple[MediaAnalysis, CookieSource] | None:
    while True:
        try:
            analysis = analyze_url(
                url, cookies=cookies, allow_playlist=allow_playlist, log_cb=_print_log
            )
            return analysis, cookies
        except AnalysisError as exc:
            _print_log("error", str(exc))
            if not exc.needs_login or cookies.kind != "none":
                return None
            cookies = _ask_session()
            if cookies.kind == "none":
                return None


def _print_log(level: str, msg: str) -> None:
    prefix = {"warning": "⚠ ", "error": "✗ ", "success": "✓ "}.get(level, "")
    print(f"{prefix}{msg}")


def run_interactive(cookies: CookieSource | None = None) -> int:
    _configure_stdio()
    cookies = cookies or CookieSource()
    print("Yoink by Muted (yt-dlp + gallery-dl + ffmpeg)")

    urls = _ask_urls()
    allow_playlist = _ask_yes_no("¿Permitir descargar playlist completa si el link es una lista?")

    selections: list[tuple[MediaAnalysis, list[DownloadChoice], CookieSource]] = []
    failed = 0
    for url in urls:
        found = _interactive_analysis(url, cookies, allow_playlist)
        if found is None:
            failed += 1
            continue
        analysis, used_cookies = found
        selections.append((analysis, _ask_choices(analysis), used_cookies))
    if not selections:
        print("\n⚠ No hay nada para descargar.")
        return 1

    chosen = [choice for _, choices, _ in selections for choice in choices]
    has_audio = any(c.kind is MediaKind.AUDIO for c in chosen)
    has_video = any(c.kind is MediaKind.VIDEO for c in chosen)
    options = UniversalOptions()
    if has_audio:
        options.audio_quality = _ask_audio_quality()
    destination = _ask_destination_folder()
    if has_audio or has_video:
        options.embed_metadata = _ask_yes_no("¿Incrustar metadatos?")
        options.embed_thumbnail = _ask_yes_no("¿Incrustar miniatura (portada)?")
    if has_video:
        options.download_subtitles = _ask_yes_no("¿Descargar subtítulos (es, en)?")

    ok = failed == 0
    for analysis, choices, used_cookies in selections:
        options.cookies = used_cookies
        for choice in choices:
            print(f"\nDescargando: {choice.label} · {analysis.title}")
            result = download_choice(analysis, choice, destination, options, log_cb=_print_log)
            ok = ok and result.success
    if ok:
        print("\n✓ Todas las descargas completadas.")
        return 0
    print("\n⚠ Algunas descargas fallaron.")
    return 1


def _quality(value: str) -> str:
    text = value.strip().lower()
    if text == "best" or (text.isascii() and text.isdigit() and int(text) > 0):
        return text
    raise argparse.ArgumentTypeError("usa 'best' o una altura en píxeles (ej. 1080)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ytdl",
        description=(
            "Yoink by Muted: descarga videos, audio, imágenes y GIF de cualquier red "
            "(yt-dlp + gallery-dl + ffmpeg). Sin -f analiza el link y descarga la opción "
            "recomendada. Sin argumentos inicia el modo interactivo."
        ),
    )
    parser.add_argument(
        "urls",
        nargs="*",
        help="Una o más URLs a descargar.",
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
        choices=ALL_FORMATS + ANALYSIS_FORMATS,
        default=None,
        help=(
            "Formato de salida (video: mp4, mkv, webm; audio: mp3, m4a, wav, flac, opus; "
            "según el contenido: original, jpg, png, gif). Default: la opción recomendada."
        ),
    )
    parser.add_argument(
        "-q",
        "--quality",
        dest="video_quality",
        type=_quality,
        default="best",
        help="Calidad máxima de video: best o una altura (2160, 1080, 720...). Default: best.",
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
        default=DEFAULT_TEMPLATE,
        help="Plantilla de nombre de archivo yt-dlp. Default: %%(title)s.%%(ext)s.",
    )
    parser.add_argument(
        "--list-qualities",
        action="store_true",
        help="Lista las resoluciones de video disponibles sin descargar.",
    )
    parser.add_argument(
        "--list",
        dest="list_options",
        action="store_true",
        help="Analiza los links y lista las opciones de descarga con su id, sin descargar.",
    )
    parser.add_argument(
        "--option",
        dest="option_ids",
        action="append",
        default=[],
        metavar="ID",
        help="Id de una opción de --list (repetible o separado por comas).",
    )
    session = parser.add_mutually_exclusive_group()
    session.add_argument(
        "--cookies",
        type=Path,
        default=None,
        metavar="ARCHIVO",
        help="Usar tu sesión desde un archivo cookies.txt (no se modifica).",
    )
    session.add_argument(
        "--cookies-from-browser",
        choices=("firefox",),
        default=None,
        help="Usar tu sesión de Firefox.",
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
    parser.add_argument(
        "--update",
        action="store_true",
        help="Actualiza el motor de descargas y dice si hay una versión nueva de Yoink.",
    )
    return parser


def _make_cli_logger(stream: TextIO) -> callable:
    def _log(level: str, msg: str) -> None:
        prefix = {"warning": "WARN: ", "error": "ERR: ", "success": "OK: "}.get(level, "")
        print(f"{prefix}{msg}", file=stream, flush=True)

    return _log


def _cookie_source(args: argparse.Namespace) -> CookieSource:
    if args.cookies is not None:
        path = args.cookies.expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"No existe el archivo de cookies: {path}")
        return CookieSource("file", str(path))
    if args.cookies_from_browser:
        return CookieSource(args.cookies_from_browser)
    return CookieSource()


def _fail(args: argparse.Namespace, message: str) -> int:
    if args.json:
        print(json.dumps({"ok": False, "error": message}, ensure_ascii=False))
    else:
        print(f"Error: {message}", file=sys.stderr)
    return 2


def _choice_payload(choice: DownloadChoice) -> dict[str, object]:
    return {
        "id": choice.id,
        "kind": choice.kind.value,
        "label": choice.label,
        "detail": choice.detail,
        "format": choice.target,
        "recommended": choice.recommended,
    }


def _run_list(args: argparse.Namespace, urls: list[str], cookies: CookieSource) -> int:
    log_cb = _make_cli_logger(sys.stderr)
    reports: list[dict[str, object]] = []
    for url in urls:
        try:
            analysis = analyze_url(
                url, cookies=cookies, allow_playlist=args.playlist, log_cb=log_cb
            )
        except AnalysisError as exc:
            reports.append(
                {"url": url, "ok": False, "error": str(exc), "needs_login": exc.needs_login}
            )
            if not args.json:
                print(f"\n{url}\n  Error: {exc}")
            continue
        reports.append(
            {
                "url": analysis.url,
                "ok": True,
                "site": analysis.site,
                "title": analysis.title,
                "truncated": analysis.truncated,
                "choices": [_choice_payload(c) for c in analysis.choices],
            }
        )
        if not args.json:
            print(f"\n{analysis.site} · {analysis.title}")
            for choice in analysis.choices:
                print(f"  {choice.id:<18} {_describe(choice)}")
    ok = all(r["ok"] for r in reports)
    if args.json:
        print(json.dumps({"ok": ok, "results": reports}, ensure_ascii=False))
    return 0 if ok else 1


def _download_analyzed(
    args: argparse.Namespace, url: str, cookies: CookieSource, option_ids: list[str]
) -> list[DownloadResult]:
    log_cb = _make_cli_logger(sys.stderr if args.json else sys.stdout)
    media_format = args.media_format
    try:
        analysis = analyze_url(url, cookies=cookies, allow_playlist=args.playlist, log_cb=log_cb)
        if option_ids:
            unknown = [i for i in option_ids if analysis.choice(i) is None]
            if unknown:
                available = ", ".join(c.id for c in analysis.choices)
                raise AnalysisError(
                    f"Opción no disponible: {', '.join(unknown)}. Disponibles: {available}"
                )
            choices = [analysis.choice(i) for i in option_ids]
        else:
            wanted = media_format if media_format in ANALYSIS_FORMATS else None
            choices = [pick_choice(analysis, wanted, args.video_quality)]
    except AnalysisError as exc:
        log_cb("error", str(exc))
        return [DownloadResult(url=url, success=False, error=str(exc))]

    options = UniversalOptions(
        video_format=media_format if media_format in VIDEO_FORMATS else "mp4",
        audio_quality=args.audio_quality,
        embed_metadata=args.embed_metadata,
        embed_thumbnail=args.embed_thumbnail,
        download_subtitles=args.subtitles,
        subtitle_langs=args.sub_lang,
        filename_template=args.template,
        cookies=cookies,
    )
    output_dir = args.output.expanduser()
    return [
        download_choice(analysis, choice, output_dir, options, log_cb=log_cb)
        for choice in choices
    ]


def run_cli(args: argparse.Namespace) -> int:
    _configure_stdio()
    urls: list[str] = [u.strip() for u in args.urls if u.strip()]
    if args.urls_file is not None:
        urls.extend(_read_urls_file(args.urls_file))

    if not urls:
        return _fail(args, "Debes especificar al menos una URL o --urls-file.")
    try:
        cookies = _cookie_source(args)
        cookies_text = cookies.read_text()
    except OSError as exc:
        return _fail(args, str(exc))
    from_browser = "firefox" if cookies.kind == "firefox" else None

    if args.list_qualities:
        qualities = get_available_qualities(
            urls,
            allow_playlist=args.playlist,
            cookies_text=cookies_text,
            cookies_from_browser=from_browser,
        )
        if args.json:
            print(json.dumps({"ok": True, "qualities": qualities}, ensure_ascii=False))
        else:
            if qualities:
                print("Resoluciones disponibles:", ", ".join(f"{q}p" for q in qualities))
            else:
                print("No se detectaron resoluciones de video.")
        return 0

    if args.list_options:
        return _run_list(args, urls, cookies)

    option_ids = [i.strip() for value in args.option_ids for i in value.split(",") if i.strip()]
    output_dir = args.output.expanduser()

    if args.media_format in ALL_FORMATS and not option_ids:
        # An explicit video or audio format goes straight to yt-dlp, as it always did.
        options = DownloadOptions(
            urls=urls,
            output_dir=output_dir,
            media_format=args.media_format,
            video_quality=args.video_quality,
            audio_quality=args.audio_quality,
            allow_playlist=args.playlist,
            embed_metadata=args.embed_metadata,
            embed_thumbnail=args.embed_thumbnail,
            download_subtitles=args.subtitles,
            subtitle_langs=args.sub_lang,
            filename_template=args.template,
            cookies_text=cookies_text,
            cookies_from_browser=from_browser,
        )
        log_stream = sys.stderr if args.json else sys.stdout
        results = download_media(options, log_cb=_make_cli_logger(log_stream))
    else:
        results = [
            r for url in urls for r in _download_analyzed(args, url, cookies, option_ids)
        ]
    all_ok = all(r.success for r in results)

    if args.json:
        payload = {
            "ok": all_ok,
            "format": args.media_format or "auto",
            "output_dir": str(output_dir),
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

    if args.update:
        return updates.main(raw_argv)
    if args.interactive:
        try:
            cookies = _cookie_source(args)
        except OSError as exc:
            return _fail(args, str(exc))
        return run_interactive(cookies)

    return run_cli(args)


def run() -> int:
    try:
        return main()
    except KeyboardInterrupt:
        print("\nOperación cancelada por el usuario.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"\nError: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(run())
