# Conjunto de Evaluación Sintético (`evals/synthetic/`)

Este directorio almacena exclusivamente casos de evaluación sintéticos en español (`*.evalset.json`) para `agents/ciudadano-asistencia-social/`.

## Política Zero-PII y Elegibilidad Orientativa
- Nunca incluya datos personales, clínicos ni financieros reales de ciudadanos (historias clínicas, DNI/Cédula real, CPF, cuentas bancarias, correos electrónicos, teléfonos, domicilios ni nombres de menores).
- Utilice únicamente identificadores sintéticos (`SOC-1001` a `SOC-1004`, `CIUDADANO-DEMO`), parámetros anónimos de elegibilidad (`bajo`, `medio_bajo`, `medio`, `alto`) y entrevistas simuladas deterministas (`TSOC-YYYYMMDD-XXXX`).
- Nunca incluya credenciales ni claves estáticas.
- Incluye casos de verificación de rechazo activo de datos sensibles (Zero-PII) y manejo de tramos de ingreso inválidos.
