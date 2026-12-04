-- Esquema SQLite para memoria de aprendizaje y versionado de modelos ML (Fase 4)

CREATE TABLE IF NOT EXISTS aprendizaje_ejemplos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    texto_original TEXT NOT NULL,
    texto_normalizado TEXT NOT NULL,
    tokens_clave TEXT NOT NULL,
    tipo_operacion TEXT NOT NULL,
    plantilla_json TEXT NOT NULL,
    fue_corregido INTEGER NOT NULL DEFAULT 1 CHECK (fue_corregido IN (0, 1)),
    peso REAL NOT NULL DEFAULT 1.0 CHECK (peso > 0),
    activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_aprendizaje_activo
    ON aprendizaje_ejemplos(activo, fue_corregido, id DESC);

CREATE TABLE IF NOT EXISTS versiones_modelo (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version_tag TEXT NOT NULL UNIQUE,
    ruta_artefacto TEXT NOT NULL,
    num_ejemplos_total INTEGER NOT NULL DEFAULT 0,
    num_correcciones INTEGER NOT NULL DEFAULT 0,
    accuracy_antes REAL NOT NULL DEFAULT 0.0,
    accuracy_despues REAL NOT NULL DEFAULT 0.0,
    es_activa INTEGER NOT NULL DEFAULT 0 CHECK (es_activa IN (0, 1)),
    notas TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_versiones_activa
    ON versiones_modelo(es_activa, id DESC);

CREATE TABLE IF NOT EXISTS historial_ejercicios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    titulo TEXT NOT NULL,
    empresa TEXT NOT NULL DEFAULT '',
    periodo TEXT NOT NULL DEFAULT '',
    fecha_caso TEXT NOT NULL DEFAULT '',
    total_operaciones INTEGER NOT NULL DEFAULT 0,
    activo_final REAL NOT NULL DEFAULT 0.0,
    resultado_ejercicio REAL NOT NULL DEFAULT 0.0,
    sesion_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_historial_fecha
    ON historial_ejercicios(id DESC);

-- Cambio B: usuarios, roles y auditoría (solo se añaden objetos nuevos; no se tocan los existentes)

CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario TEXT NOT NULL UNIQUE COLLATE NOCASE,
    nombre TEXT NOT NULL DEFAULT '',
    rol TEXT NOT NULL CHECK (rol IN ('admin','empleado')),
    password_hash TEXT NOT NULL,
    activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0,1)),
    debe_cambiar_password INTEGER NOT NULL DEFAULT 0 CHECK (debe_cambiar_password IN (0,1)),
    intentos_fallidos INTEGER NOT NULL DEFAULT 0,
    bloqueos INTEGER NOT NULL DEFAULT 0,
    bloqueado_hasta TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TRIGGER IF NOT EXISTS trg_usuarios_no_delete BEFORE DELETE ON usuarios
BEGIN SELECT RAISE(ABORT, 'Los usuarios no se eliminan; desactívelos'); END;
CREATE TRIGGER IF NOT EXISTS trg_usuarios_ultimo_admin BEFORE UPDATE OF rol, activo ON usuarios
WHEN OLD.rol='admin' AND OLD.activo=1 AND (NEW.rol<>'admin' OR NEW.activo=0)
 AND (SELECT COUNT(*) FROM usuarios WHERE rol='admin' AND activo=1) <= 1
BEGIN SELECT RAISE(ABORT, 'Debe existir al menos un administrador activo'); END;

CREATE TABLE IF NOT EXISTS auditoria (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    usuario_id INTEGER,                 -- NULL si el login falló con un usuario inexistente
    usuario TEXT NOT NULL DEFAULT '',
    accion TEXT NOT NULL,               -- nombre del permiso o 'login', 'logout', 'login_fallido'
    objeto TEXT NOT NULL DEFAULT '',    -- p. ej. 'historial:12', 'ml:v003'
    resultado TEXT NOT NULL CHECK (resultado IN ('ok','denegado','error')),
    detalle TEXT NOT NULL DEFAULT ''
);
CREATE TRIGGER IF NOT EXISTS trg_aud_no_update BEFORE UPDATE ON auditoria
BEGIN SELECT RAISE(ABORT, 'Auditoría inmutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_aud_no_delete BEFORE DELETE ON auditoria
BEGIN SELECT RAISE(ABORT, 'Auditoría inmutable'); END;

-- Tipo de cambio (soles por 1 unidad de moneda extranjera). Historial completo e inmutable;
-- la tasa vigente de cada moneda es la fila con mayor id.
CREATE TABLE IF NOT EXISTS tipos_cambio (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    moneda TEXT NOT NULL CHECK (length(moneda)=3 AND moneda=upper(moneda) AND moneda<>'PEN'),
    tasa TEXT NOT NULL,                 -- Decimal en texto: soles por 1 unidad, > 0
    fecha_registro TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    registrado_por INTEGER NOT NULL REFERENCES usuarios(id),
    nota TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_tc_moneda ON tipos_cambio(moneda, id DESC);
CREATE TRIGGER IF NOT EXISTS trg_tc_no_update BEFORE UPDATE ON tipos_cambio
BEGIN SELECT RAISE(ABORT, 'Historial de tipo de cambio inmutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_tc_no_delete BEFORE DELETE ON tipos_cambio
BEGIN SELECT RAISE(ABORT, 'Historial de tipo de cambio inmutable'); END;
