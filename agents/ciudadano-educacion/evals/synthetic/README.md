# Conjunto de Evaluación Sintético (`evals/synthetic/`)

Este directorio almacena exclusivamente casos de evaluación sintéticos en español (`*.evalset.json`) para `agents/ciudadano-educacion/`.

## Política Zero-PII y Protección de Menores
- Nunca incluya nombres reales ni datos personales de menores o estudiantes (DNI/Cédula real, boletines de notas, CPF, correos electrónicos, teléfonos ni domicilios).
- Utilice únicamente identificadores sintéticos (`EDU-1001` a `EDU-1004`, `CIUDADANO-DEMO`) y códigos deterministas de preinscripción simulada (`INS-20261201-XXXX`).
- Nunca incluya credenciales ni claves estáticas.
- Incluye casos de verificación de rechazo fuera de alcance para consultas de calificaciones escolares reales o pagos de matrículas privadas.
