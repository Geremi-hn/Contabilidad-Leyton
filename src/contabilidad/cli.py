"""Punto de entrada CLI para lanzar o verificar la aplicación de Contabilidad PCGE."""

from __future__ import annotations

import argparse
import subprocess
import sys
from typing import Sequence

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
    args = parser.parse_args(list(argv) if argv is not None else None)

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
