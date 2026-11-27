# Conjunto de Evaluación Sintético (`evals/synthetic/`)

Este directorio almacena exclusivamente casos de evaluación sintéticos en español (`*.evalset.json`) para `agents/ciudadano-impuestos/`.

## Política Zero-PII y Seguridad Fiscal
- Nunca incluya datos personales, bancarios ni fiscales reales de ciudadanos (tarjetas bancarias, CBU/IBAN, claves fiscales, CUIT/RFC/RUT/NIF, DNI/Cédula real, CPF, correos electrónicos, teléfonos ni domicilios).
- Utilice únicamente identificadores sintéticos (`IMP-1001` a `IMP-1004`, `CIUDADANO-DEMO`) y códigos simulados deterministas (`PLAN-20261201-XXXX`).
- Nunca incluya credenciales ni claves estáticas.
- Incluye casos de verificación de rechazo de cobros reales y presentaciones oficiales de declaraciones juradas fuera de alcance.
