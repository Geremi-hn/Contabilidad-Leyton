"""Excepciones de dominio para el cumplimiento estricto de las reglas contables."""


class ContabilidadError(Exception):
    """Excepción base para errores de negocio o reglas contables."""


class ReglaContableError(ContabilidadError):
    """Se viola una regla contable obligatoria del curso."""


class CuentaInvalidaError(ReglaContableError):
    """La cuenta no existe en el PCGE o no está permitida en el contexto dado."""


class PartidaDobleError(ReglaContableError):
    """El asiento o conjunto de saldos no cumple con la partida doble (Debe = Haber)."""


class OperacionExcluidaError(ReglaContableError):
    """Se intentó registrar o procesar una operación marcada como excluida."""


class ConteoOperacionesError(ReglaContableError):
    """El número de asientos o referencias del caso no coincide con M = N - E."""


class AutenticacionError(ContabilidadError):
    """Credenciales inválidas, política de contraseña incumplida o sesión no válida."""


class PermisoDenegado(ContabilidadError):
    """El usuario no tiene permiso para ejecutar la acción solicitada."""


class CuentaBloqueada(AutenticacionError):
    """La cuenta está bloqueada temporalmente por demasiados intentos fallidos."""
