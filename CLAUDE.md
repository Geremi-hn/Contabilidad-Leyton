# CLAUDE.md

Contabilidad Financiera PCGE: aplicación local en Streamlit (`app.py`, paquete `contabilidad` en `src/`).

## Delegación a subagentes

Delega el trabajo según su complejidad usando los subagentes de `.claude/agents/`:

### `rapido` (haiku) — tareas simples
Usa `rapido` para:
- Búsquedas en el código (dónde se define o usa algo).
- Ediciones menores y puntuales (renombrar, corregir un typo, cambiar un valor).
- Formateo de código.
- Revisar logs o mensajes de error.
- Consultas rápidas o explicaciones breves de un archivo.

### `programador` (sonnet) — tareas medias
Usa `programador` para:
- Implementar funciones estándar.
- Escribir o actualizar pruebas.
- Modificar lógica en 1 o 2 archivos.
- Refactorizaciones moderadas.

### Sin delegar
Resuelve directamente (sin subagente) las tareas complejas: cambios que afectan a muchos archivos, decisiones de arquitectura, diseño de nuevas funcionalidades o depuración difícil.

### Reglas
- Si una tarea es ambigua entre dos niveles, elige el nivel superior.
- Da al subagente un prompt autocontenido: rutas de archivos, objetivo y restricciones.
- Revisa el resultado del subagente antes de darlo por bueno.
