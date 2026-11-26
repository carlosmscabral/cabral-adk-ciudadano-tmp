# Conjunto de Evaluación Sintético (`evals/synthetic/`)

Este directorio almacena exclusivamente casos de evaluación sintéticos en español (`*.evalset.json`) para `agents/ciudadano-salud/`.

## Política Zero-PII y Seguridad Clínica
- Nunca incluya datos personales ni clínicos reales de ciudadanos (DNI/Cédula real, historia clínica, CPF, correos electrónicos, teléfonos ni domicilios).
- Utilice únicamente identificadores sintéticos (`SAL-1001` a `SAL-1004`, `CIUDADANO-DEMO`) y horarios/turnos simulados deterministas (`TSAL-YYYYMMDD-XXXX`).
- Nunca incluya credenciales ni claves estáticas.
- Incluye casos de verificación de rechazo de diagnósticos médicos y derivación inmediata a emergencias (`911`/`107`).
