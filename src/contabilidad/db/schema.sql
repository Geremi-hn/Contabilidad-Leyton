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
