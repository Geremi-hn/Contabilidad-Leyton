"""Lanzador de aplicación de escritorio nativa (pywebview) y servidor interno para ContabilidadPCGE.exe."""

from __future__ import annotations

import argparse
import atexit
import html
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path
from typing import IO, Sequence


def _reejecutar_con_venv_si_falta_dependencias() -> None:
    """Fuera de PyInstaller: si faltan streamlit/webview, relanza con .venv del proyecto."""
    if getattr(sys, "frozen", False):
        return
    import importlib.util

    if all(importlib.util.find_spec(m) is not None for m in ("streamlit", "webview")):
        return

    raiz = Path(__file__).resolve().parent
    venv_dir = raiz / ".venv"
    # Solo se relanza una vez y nunca desde el propio .venv (evita el bucle python.exe <-> pythonw.exe).
    ya_relanzado = os.environ.get("CONTABILIDAD_REEXEC") == "1"
    en_venv = Path(sys.prefix).resolve() == venv_dir.resolve()
    if not ya_relanzado and not en_venv:
        for nombre in ("python.exe", "pythonw.exe"):
            venv_py = venv_dir / "Scripts" / nombre
            if venv_py.is_file():
                entorno = {**os.environ, "CONTABILIDAD_REEXEC": "1"}
                codigo = subprocess.call(
                    [str(venv_py), str(Path(__file__).resolve()), *sys.argv[1:]], env=entorno
                )
                sys.exit(codigo)

    mensaje = (
        "Faltan dependencias (streamlit / pywebview) en este Python y no se encontró "
        "un entorno .venv utilizable. Ejecuta run.bat para crear el entorno e instalar "
        "las dependencias."
    )
    print(mensaje, file=sys.stderr)
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, mensaje, "Contabilidad Financiera PCGE", 0x10)
        except Exception:
            pass
    sys.exit(1)


_reejecutar_con_venv_si_falta_dependencias()

_SRC_DIR = Path(__file__).resolve().parent / "src"
if _SRC_DIR.is_dir() and str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

_STDIO_HANDLES: list[IO[str]] = []

_HTML_CARGA = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8" />
<style>
  html, body {
    margin: 0;
    padding: 0;
    width: 100%;
    height: 100%;
    background: #f5f7fb;
    color: #1a2433;
    font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, sans-serif;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .card {
    background: #ffffff;
    border: 1px solid #d9e3ef;
    border-radius: 16px;
    padding: 36px 44px;
    text-align: center;
    box-shadow: 0 10px 30px rgba(31, 78, 121, 0.08);
    max-width: 440px;
  }
  .spinner {
    width: 42px;
    height: 42px;
    margin: 0 auto 18px auto;
    border: 4px solid #dce6f2;
    border-top-color: #1f4e79;
    border-radius: 50%;
    animation: spin 0.85s linear infinite;
  }
  @keyframes spin {
    to { transform: rotate(360deg); }
  }
  h1 {
    margin: 0 0 8px 0;
    font-size: 20px;
    font-weight: 700;
    color: #1f4e79;
  }
  p {
    margin: 0;
    font-size: 14px;
    color: #526277;
  }
</style>
</head>
<body>
  <div class="card">
    <div class="spinner"></div>
    <h1>Contabilidad Financiera PCGE</h1>
    <p>Iniciando motor contable...</p>
  </div>
</body>
</html>
"""


def _asegurar_stdio(log_path: Path | None = None) -> None:
    """Redirige stdout/stderr si son None (builds console=False en Windows)."""
    if sys.stdout is not None and sys.stderr is not None:
        return

    handle: IO[str]
    try:
        if log_path is not None:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            handle = open(log_path, "a", encoding="utf-8", errors="replace", buffering=1)
        else:
            handle = open(os.devnull, "w", encoding="utf-8", errors="replace")
    except OSError:
        handle = open(os.devnull, "w", encoding="utf-8", errors="replace")

    _STDIO_HANDLES.append(handle)
    if sys.stdout is None:
        sys.stdout = handle
    if sys.stderr is None:
        sys.stderr = handle


def ejecutar_autoverificacion() -> int:
    """Valida catálogo, recursos empaquetados, pywebview y motor ML en un directorio temporal."""
    import joblib  # noqa: F401
    import openpyxl  # noqa: F401
    import reportlab  # noqa: F401
    import sklearn  # noqa: F401
    import streamlit  # noqa: F401
    import webview  # noqa: F401

    from contabilidad.config import (
        RUTA_APP,
        RUTA_CATALOGO_PCGE,
        RUTA_SEED_OPERACIONES,
        obtener_ruta_db,
        obtener_ruta_modelos_ml,
    )
    from contabilidad.db.database import RUTA_SCHEMA_SQL
    from contabilidad.domain.pcge import obtener_catalogo
    from contabilidad.ml.hybrid import MotorAprendizajeHibrido

    for etiqueta, ruta in (
        ("app.py", RUTA_APP),
        ("pcge_catalogo.json", RUTA_CATALOGO_PCGE),
        ("seed_operaciones.json", RUTA_SEED_OPERACIONES),
        ("schema.sql", RUTA_SCHEMA_SQL),
    ):
        if not ruta.is_file():
            print(f"ERROR: Falta recurso empaquetado {etiqueta} en {ruta}", file=sys.stderr)
            return 1

    cuentas = obtener_catalogo().listar_cuentas()
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        motor = MotorAprendizajeHibrido(
            db_path=tmp_path / "check.db",
            models_dir=tmp_path / "models",
        )
        version = motor.obtener_version_activa()

    print(f"OK | Catálogo PCGE: {len(cuentas)} cuentas")
    print(f"OK | Modelo semilla ML: {version.version_tag}")
    print(f"OK | Datos persistentes: {obtener_ruta_db().parent}")
    print(f"OK | Modelos persistentes: {obtener_ruta_modelos_ml()}")
    return 0


def _avisar(mensaje: str) -> None:
    """Deja el mensaje en el log (stderr) y, en Windows, lo muestra en un MessageBox."""
    print(mensaje, file=sys.stderr)  # va al log si no hay consola (ver _asegurar_stdio)
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, mensaje, "Contabilidad Financiera PCGE", 0x30)
        except Exception:
            pass


def _abrir_consola_propia() -> bool:
    """En el .exe sin consola (windowed) abre una consola PROPIA con AllocConsole().

    No se usa AttachConsole(-1): el cmd/PowerShell padre no espera a un exe GUI y seguiría leyendo el
    teclado, de modo que la contraseña se repartiría con el shell (podría ejecutarse como comando o quedar
    en el historial). La consola nueva no la lee ningún shell. Fuera del .exe congelado no hace nada.
    Devuelve True si se abrió la consola propia; lanza OSError si no se pudo.
    """
    if not (sys.platform == "win32" and getattr(sys, "frozen", False)):
        return False
    import ctypes

    kernel32 = ctypes.windll.kernel32
    if not kernel32.GetConsoleWindow() and not kernel32.AllocConsole():
        raise OSError("AllocConsole devolvió 0")
    try:
        kernel32.SetConsoleOutputCP(65001)
        kernel32.SetConsoleCP(65001)
    except Exception:
        pass
    sys.stdin = open("CONIN$", "r", encoding="utf-8", errors="replace")
    sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
    sys.stderr = sys.stdout
    return True


def ejecutar_reset_password(usuario: str) -> int:
    """Restablece la contraseña de ``usuario`` (misma función que ``python -m contabilidad.cli reset-password``).

    En el .exe abre su propia ventana de consola (ver ``_abrir_consola_propia``), pide la contraseña allí y
    espera a que se pulse Enter antes de cerrarla. Si no se puede abrir la consola (o no hay terminal
    interactiva) escribe un mensaje en el log y muestra un aviso, sin tocar la base de datos (código 2).
    """
    propia = False
    try:
        propia = _abrir_consola_propia()
    except Exception as err:
        _avisar(
            "No se pudo abrir la ventana de consola para restablecer la contraseña "
            f"({type(err).__name__}: {err}). Use en su lugar: python -m contabilidad.cli reset-password "
            f'--usuario "{usuario}"'
        )
        return 2
    if not (sys.stdin is not None and sys.stdout is not None and sys.stdin.isatty()):
        _avisar(
            "Para restablecer una contraseña se necesita una consola interactiva. Ejecute: "
            f'ContabilidadPCGE.exe --reset-password "{usuario}" (se abrirá su propia ventana).'
        )
        return 2
    from contabilidad.cli import restablecer_password_consola

    try:
        codigo = restablecer_password_consola(usuario)
    except Exception as err:  # la ventana propia se cierra al terminar: no perder el error
        print(f"ERROR inesperado: {type(err).__name__}: {err}", file=sys.stderr)
        codigo = 1
    if propia:
        try:
            input("\nPresione Enter para cerrar esta ventana...")
        except (EOFError, OSError):
            pass
    return codigo


def _elegir_puerto_disponible(puerto_inicial: int, intentos: int = 30) -> int:
    """Devuelve el primer puerto TCP libre en 127.0.0.1 a partir de puerto_inicial."""
    # Sin SO_REUSEADDR: en Windows permitiría "enlazar" un puerto ya ocupado por otra instancia.
    for puerto in range(puerto_inicial, puerto_inicial + intentos):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", puerto))
                return puerto
            except OSError:
                continue
    raise RuntimeError(
        f"No hay puertos libres entre {puerto_inicial} y {puerto_inicial + intentos - 1}."
    )


def _pausar_si_interactivo() -> None:
    """Mantiene abierta la ventana de consola en caso de error al ejecutar en modo terminal."""
    if getattr(sys, "stdin", None) is not None and sys.stdin.isatty():
        try:
            input("\nPresiona Enter para cerrar esta ventana...")
        except EOFError:
            pass


def _ejecutar_servidor_streamlit(puerto: int, headless: bool, host: str | None = None) -> int:
    """Ejecuta Streamlit en el proceso actual con la configuración del tema claro."""
    os.environ.setdefault("STREAMLIT_SERVER_SHOW_EMAIL_PROMPT", "false")
    os.environ.setdefault("STREAMLIT_BROWSER_GATHER_USAGE_STATS", "false")

    from contabilidad.config import RUTA_APP, obtener_ruta_db

    try:
        from streamlit.web import cli as stcli

        argv_st = [
            "streamlit",
            "run",
            str(RUTA_APP),
            "--global.developmentMode=false",
            "--browser.gatherUsageStats=false",
            "--server.showEmailPrompt=false",
            "--server.fileWatcherType=none",
            "--client.toolbarMode=minimal",
            "--client.showErrorDetails=false",
            "--runner.fastReruns=true",
            "--theme.base=light",
            "--theme.primaryColor=#1b4965",
            "--theme.backgroundColor=#f4f7fb",
            "--theme.secondaryBackgroundColor=#eaf0f7",
            "--theme.textColor=#162130",
            f"--server.port={puerto}",
            f"--server.headless={'true' if headless else 'false'}",
        ]
        if host:
            argv_st.append(f"--server.address={host}")

        sys.argv = argv_st
        return int(stcli.main() or 0)
    except KeyboardInterrupt:
        return 0
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 0
        if code != 0:
            print(f"\nEl servidor finalizo con codigo {code}.", file=sys.stderr, flush=True)
            _pausar_si_interactivo()
        return code
    except Exception:
        detalle = traceback.format_exc()
        print("\nERROR AL INICIAR CONTABILIDAD PCGE:\n" + detalle, file=sys.stderr, flush=True)
        try:
            log_path = obtener_ruta_db().parent / "ultimo_error.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text(detalle, encoding="utf-8")
            print(f"Detalle guardado en: {log_path}", file=sys.stderr, flush=True)
        except OSError:
            pass
        _pausar_si_interactivo()
        return 1


def _iniciar_servidor_interno(puerto: int, log_path: Path) -> tuple[subprocess.Popen[bytes], IO[str]]:
    """Lanza el servidor Streamlit oculto en segundo plano en localhost."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = open(log_path, "a", encoding="utf-8", errors="replace", buffering=1)

    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--_internal-server", "--port", str(puerto)]
    else:
        cmd = [sys.executable, str(Path(__file__).resolve()), "--_internal-server", "--port", str(puerto)]

    env = os.environ.copy()
    env["STREAMLIT_SERVER_SHOW_EMAIL_PROMPT"] = "false"
    env["STREAMLIT_BROWSER_GATHER_USAGE_STATS"] = "false"

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        env=env,
        creationflags=creationflags,
    )
    return proc, log_file


def _detener_proceso(proc: subprocess.Popen[bytes] | None) -> None:
    """Termina de forma limpia el subproceso del servidor interno."""
    if proc is None:
        return
    try:
        if proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
    except OSError:
        pass


def _html_error_escritorio(mensaje: str, log_path: Path) -> str:
    """Genera una tarjeta HTML informativa cuando el backend no pudo iniciar."""
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8" />
<style>
  html, body {{
    margin: 0; padding: 0; width: 100%; height: 100%;
    background: #f5f7fb; color: #1a2433;
    font-family: "Segoe UI", sans-serif;
    display: flex; align-items: center; justify-content: center;
  }}
  .err {{
    background: #ffffff; border: 1px solid #f0b8b8; border-radius: 14px;
    padding: 28px 34px; max-width: 560px;
    box-shadow: 0 8px 24px rgba(180, 40, 40, 0.08);
  }}
  h1 {{ margin: 0 0 10px 0; font-size: 19px; color: #9c2b2b; }}
  p {{ margin: 0 0 10px 0; font-size: 14px; line-height: 1.5; }}
  code {{
    display: block; background: #f3f6fa; padding: 10px; border-radius: 8px;
    font-size: 12px; word-break: break-all; color: #1f4e79;
  }}
</style>
</head>
<body>
  <div class="err">
    <h1>No se pudo iniciar Contabilidad Financiera PCGE</h1>
    <p>{html.escape(mensaje)}</p>
    <p>Revisa el registro de diagnóstico en:</p>
    <code>{html.escape(str(log_path))}</code>
  </div>
</body>
</html>
"""


def _esperar_y_cargar(
    win: object,
    url: str,
    health_url: str,
    proc: subprocess.Popen[bytes],
    log_path: Path,
) -> None:
    """Espera a que el servidor interno responda HTTP 200 y carga la UI en WebView2."""
    limite = time.monotonic() + 40.0
    # Sin proxy: con proxy corporativo, urllib podría enviar 127.0.0.1 al proxy.
    abridor = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    while time.monotonic() < limite:
        codigo = proc.poll()
        if codigo is not None:
            win.load_html(  # type: ignore[attr-defined]
                _html_error_escritorio(
                    f"El motor interno finalizó inesperadamente (código {codigo}).",
                    log_path,
                )
            )
            return
        try:
            with abridor.open(health_url, timeout=1.5) as resp:
                if resp.status == 200 and proc.poll() is None:
                    win.load_url(url)  # type: ignore[attr-defined]
                    return
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(0.25)

    win.load_html(  # type: ignore[attr-defined]
        _html_error_escritorio(
            "El servidor interno tardó demasiado en responder (tiempo límite excedido).",
            log_path,
        )
    )


def _ruta_icono() -> str | None:
    """Ruta del icono PNG/ICO (fuente o PyInstaller); None si no existe."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    for nombre in ("icono.ico", "icono.png"):
        ruta = base / "assets" / nombre
        if ruta.is_file():
            return str(ruta)
    return None


def _ejecutar_modo_escritorio(puerto_inicial: int) -> int:
    """Abre la ventana nativa de escritorio (Edge WebView2) y gestiona el servidor interno."""
    import webview
    from contabilidad.config import obtener_ruta_db

    data_dir = obtener_ruta_db().parent
    data_dir.mkdir(parents=True, exist_ok=True)
    log_path = data_dir / "app_desktop.log"
    webview_cache_dir = Path(
        tempfile.mkdtemp(prefix=f"contabilidad_pcge_wv2_{os.getpid()}_")
    )

    puerto = _elegir_puerto_disponible(puerto_inicial)
    url = f"http://127.0.0.1:{puerto}"
    health_url = f"{url}/_stcore/health"

    proc, log_file = _iniciar_servidor_interno(puerto, log_path)
    atexit.register(_detener_proceso, proc)

    try:
        webview.settings["ALLOW_DOWNLOADS"] = True
        # Los enlaces externos (target=_blank) se abren en el navegador del sistema,
        # nunca dentro de la ventana de la app.
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True

        window = webview.create_window(
            title="Contabilidad Financiera PCGE",
            html=_HTML_CARGA,
            width=1360,
            height=840,
            min_size=(1024, 680),
            background_color="#f5f7fb",
            text_select=True,
        )
        webview.start(
            func=_esperar_y_cargar,
            args=(window, url, health_url, proc, log_path),
            private_mode=False,
            storage_path=str(webview_cache_dir),
            icon=_ruta_icono(),
        )
        return 0
    except Exception:
        detalle = traceback.format_exc()
        try:
            with open(log_path, "a", encoding="utf-8", errors="replace") as fh:
                fh.write("\n=== ERROR WEBVIEW ESCRITORIO ===\n" + detalle + "\n")
        except OSError:
            pass
        return 1
    finally:
        _detener_proceso(proc)
        try:
            log_file.close()
        except OSError:
            pass
        shutil.rmtree(webview_cache_dir, ignore_errors=True)


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada: ventana de escritorio por defecto, o --check / --port / --_internal-server."""
    raw_argv = list(argv) if argv is not None else sys.argv[1:]
    log_inicial: Path | None = None
    try:
        from contabilidad.config import obtener_ruta_db

        log_inicial = obtener_ruta_db().parent / "app_desktop.log"
    except Exception:
        log_inicial = None
    _asegurar_stdio(log_inicial)

    parser = argparse.ArgumentParser(
        prog="ContabilidadPCGE",
        description="Aplicación de escritorio de Contabilidad Financiera PCGE Perú.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Ejecuta autoverificación de recursos y motor ML sin abrir la aplicación.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=18501,
        help="Puerto HTTP interno local (por defecto: 18501).",
    )
    parser.add_argument(
        "--_internal-server",
        dest="_internal_server",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--reset-password",
        dest="reset_password",
        metavar="USUARIO",
        help="Restablece la contraseña de USUARIO (o crea un administrador si no existe). El .exe abre su propia ventana de consola.",
    )
    args = parser.parse_args(raw_argv)

    if args.reset_password:
        return ejecutar_reset_password(args.reset_password)

    if args.check:
        return ejecutar_autoverificacion()

    if args._internal_server:
        return _ejecutar_servidor_streamlit(args.port, headless=True, host="127.0.0.1")

    return _ejecutar_modo_escritorio(args.port)


if __name__ == "__main__":
    raise SystemExit(main())
