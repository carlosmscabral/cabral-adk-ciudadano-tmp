# Conjunto de Evaluación Sintético (`evals/synthetic/`)

Este directorio almacena exclusivamente casos de evaluación sintéticos en español (`*.evalset.json`) para `agents/ciudadano-empleo/`.

## Política Zero-PII y Confidencialidad Laboral
- Nunca incluya currículums con datos personales de contacto (correos electrónicos, teléfonos, direcciones ni nombres completos reales), identificadores fiscales reales de empleadores (CUIT/CUIL/RFC/RUT/NIF) ni datos bancarios (CBU/IBAN/tarjetas).
- Utilice únicamente identificadores sintéticos (`EMP-1001` a `EMP-1004`, `CIUDADANO-DEMO`), códigos de cursos demostrativos (`CUR-WEB-01`, `CUR-ELE-02`, `CUR-DIG-03`, `CUR-ADM-04`) y códigos deterministas de inscripción simulada (`CAP-20261201-XXXX`).
- Nunca incluya credenciales ni claves estáticas.
- Incluye casos de verificación de código de curso inválido y de rechazo de PII / cuentas bancarias / patrocinio judicial laboral.
