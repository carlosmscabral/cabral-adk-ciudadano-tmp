# Conjunto de Evaluación Sintético (`evals/synthetic/`)

Este directorio almacena exclusivamente casos de evaluación sintéticos en español (`*.evalset.json`) para `agents/ciudadano-pensiones/`.

## Política Zero-PII y Carácter Orientativo
- Nunca incluya datos personales, bancarios ni médicos reales de ciudadanos (números de seguridad social, CUIL/SSN/CPF/DNI real, cuentas bancarias CBU/IBAN, historias clínicas, correos electrónicos, teléfonos ni domicilios).
- Utilice únicamente identificadores sintéticos (`PEN-1001` a `PEN-1004`, `CIUDADANO-DEMO`), parámetros anónimos en el simulador y códigos de asesoría simulados deterministas (`TPEN-YYYYMMDD-XXXX`).
- Nunca incluya credenciales ni claves estáticas.
- Incluye casos de verificación de requisitos, simulación orientativa (elegible y con aportes insuficientes), reserva de asesoría previsional, consulta de expediente y rechazo de datos personales/bancarios/médicos.
