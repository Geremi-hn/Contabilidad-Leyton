"""Roles y matriz estática de permisos (definida en código, no editable desde la BD)."""

from __future__ import annotations

from enum import StrEnum


class Rol(StrEnum):
    ADMIN = "admin"
    EMPLEADO = "empleado"


class Permiso(StrEnum):
    CASO_REGISTRAR = "caso.registrar"
    HISTORIAL_CONSULTAR = "historial.consultar"
    HISTORIAL_CREAR = "historial.crear"
    HISTORIAL_SOBRESCRIBIR = "historial.sobrescribir"
    HISTORIAL_ELIMINAR = "historial.eliminar"
    ML_APRENDER = "ml.aprender"
    ML_RESTAURAR_VERSION = "ml.restaurar_version"
    ML_RESET = "ml.reset"
    USUARIOS_ADMINISTRAR = "usuarios.administrar"
    AUDITORIA_CONSULTAR = "auditoria.consultar"
    CUENTA_CAMBIAR_PASSWORD = "cuenta.cambiar_password"
    TC_CONSULTAR = "tc.consultar"
    TC_MODIFICAR = "tc.modificar"


_AMBOS = frozenset({Rol.ADMIN, Rol.EMPLEADO})
_SOLO_ADMIN = frozenset({Rol.ADMIN})

# historial.sobrescribir: el empleado solo puede sobrescribir filas creadas en su
# sesión de login actual; esa restricción la aplica db.autorizacion.puede_sobrescribir_historial.
MATRIZ: dict[Permiso, frozenset[Rol]] = {
    Permiso.CASO_REGISTRAR: _AMBOS,
    Permiso.HISTORIAL_CONSULTAR: _AMBOS,
    Permiso.HISTORIAL_CREAR: _AMBOS,
    Permiso.HISTORIAL_SOBRESCRIBIR: _AMBOS,
    Permiso.HISTORIAL_ELIMINAR: _SOLO_ADMIN,
    Permiso.ML_APRENDER: _AMBOS,
    Permiso.ML_RESTAURAR_VERSION: _SOLO_ADMIN,
    Permiso.ML_RESET: _SOLO_ADMIN,
    Permiso.USUARIOS_ADMINISTRAR: _SOLO_ADMIN,
    Permiso.AUDITORIA_CONSULTAR: _SOLO_ADMIN,
    Permiso.CUENTA_CAMBIAR_PASSWORD: _AMBOS,
    Permiso.TC_CONSULTAR: _AMBOS,
    Permiso.TC_MODIFICAR: _SOLO_ADMIN,
}


def rol_tiene_permiso(rol: str | Rol | None, permiso: str | Permiso) -> bool:
    """True si el rol (cadena o Rol) posee el permiso según la matriz."""
    try:
        return Rol(rol) in MATRIZ[Permiso(permiso)]
    except (ValueError, KeyError):
        return False
