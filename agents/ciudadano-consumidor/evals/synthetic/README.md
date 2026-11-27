# Conjunto de Evaluación Sintético (`evals/synthetic/`)

Este directorio almacena exclusivamente casos de evaluación sintéticos en español (`*.evalset.json`) para `agents/ciudadano-consumidor/`.

## Política Zero-PII y Límite Legal
- Nunca incluya datos personales reales ni datos financieros de ciudadanos (números de tarjetas bancarias, facturas reales con PII, teléfonos, correos electrónicos, DNI/NIE/CPF ni domicilios privados).
- Utilice únicamente identificadores sintéticos (`CON-1001` a `CON-1004`, `CIUDADANO-DEMO`), rubros demostrativos y códigos de reclamo deterministas (`REC-20261201-XXXX`).
- Nunca incluya credenciales ni claves estáticas.
- Incluye verificación de rechazo de datos de tarjetas/PII y aclaración de que no brinda representación judicial vinculante.
