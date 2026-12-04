"""Punto de entrada CLI para lanzar o verificar la aplicación de Contabilidad PCGE."""

from __future__ import annotations

import argparse
import getpass
import subprocess
import sys
from typing import Callable, Sequence

from contabilidad.config import RAIZ_PROYECTO, obtener_ruta_db, obtener_ruta_modelos_ml
from contabilidad.domain.pcge import obtener_catalogo


def verificar_entorno() -> int:
    """Valida catálogo PCGE, rutas de datos y punto de entrada Streamlit."""
    catalogo = obtener_catalogo()
    cuentas = catalogo.listar_cuentas()
    app_path = RAIZ_PROYECTO / "app.py"
    if not app_path.is_file():
        print(f"ERROR: No se encontró app.py en {app_path}", file=sys.stderr)
        return 1
    print(f"OK | Catálogo PCGE cargado: {len(cuentas)} cuentas (elementos 1-6 y 70)")
    print(f"OK | App Streamlit: {app_path}")
    print(f"OK | Ruta SQLite: {obtener_ruta_db()}")
    print(f"OK | Ruta modelos ML: {obtener_ruta_modelos_ml()}")
    return 0


def restablecer_password_consola(
    usuario: str,
    *,
    pedir_password: Callable[[str], str] = getpass.getpass,
    preguntar: Callable[[str], str] = input,
) -> int:
    """Restablece la contraseña de ``usuario`` desde consola (sin cambio forzado) y deja rastro en auditoría.

    Quien ejecuta esto ya tiene acceso al archivo de la BD, por lo que no se debilita nada. Si el usuario
    no existe, ofrece crearlo como administrador. Devuelve el código de salida (0 = correcto).
    """
    from contabilidad.db.autorizacion import crear_admin_local, restablecer_password_local
    from contabilidad.db.database import DatabaseManager
    from contabilidad.domain.exceptions import ContabilidadError

    nombre = (usuario or "").strip()
    if not nombre:
        print("ERROR: indique el nombre de usuario.", file=sys.stderr)
        return 2
    db = DatabaseManager()
    print(f"Base de datos: {db.db_path}")

    with db.conexion() as conn:
        existe = conn.execute("SELECT 1 FROM usuarios WHERE usuario = ?", (nombre,)).fetchone() is not None
    crear = False
    if not existe:
        resp = preguntar(f"El usuario '{nombre}' no existe. ¿Crearlo como administrador? [s/N]: ")
        if resp.strip().lower() not in {"s", "si", "sí", "y", "yes"}:
            print("Operación cancelada.")
            return 1
        crear = True

    nueva = pedir_password("Nueva contraseña (mínimo 10 caracteres): ")
    if nueva != pedir_password("Repita la contraseña: "):
        print("ERROR: las contraseñas no coinciden.", file=sys.stderr)
        return 1
    try:
        if crear:
            crear_admin_local(db, nombre, nueva)
            print(f"OK | Administrador '{nombre}' creado.")
        elif restablecer_password_local(db, nombre, nueva):
            print(f"OK | Contraseña de '{nombre}' restablecida; se reinició el bloqueo por intentos.")
        else:
            print(f"ERROR: el usuario '{nombre}' no existe.", file=sys.stderr)
            return 1
    except ContabilidadError as err:
        print(f"ERROR: {err}", file=sys.stderr)
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Ejecuta la interfaz Streamlit o verifica el entorno con --check."""
    parser = argparse.ArgumentParser(
        prog="contabilidad",
        description="Aplicación de Contabilidad Financiera PCGE (Perú) con ML.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verifica la instalación y el catálogo PCGE sin iniciar el servidor web.",
    )
    sub = parser.add_subparsers(dest="comando")
    p_reset = sub.add_parser(
        "reset-password",
        help="Restablece la contraseña de un usuario (o crea un administrador si no existe).",
    )
    p_reset.add_argument("--usuario", required=True, help="Nombre de usuario.")
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.comando == "reset-password":
        return restablecer_password_consola(args.usuario)

    if args.check:
        return verificar_entorno()

    app_path = RAIZ_PROYECTO / "app.py"
    return subprocess.call(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            str(app_path),
            "--browser.gatherUsageStats=false",
            "--server.showEmailPrompt=false",
            "--theme.base=light",
            "--theme.primaryColor=#1f4e79",
            "--theme.backgroundColor=#f5f7fb",
            "--theme.secondaryBackgroundColor=#eaf0f7",
            "--theme.textColor=#1a2433",
        ]
    )


if __name__ == "__main__":
    raise SystemExit(main())
