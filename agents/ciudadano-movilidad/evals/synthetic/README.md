# Conjunto de Evaluación Sintético (`evals/synthetic/`)

Este directorio almacena exclusivamente casos de evaluación sintéticos en español (`*.evalset.json`) para `agents/ciudadano-movilidad/`.

## Política Zero-PII y Alcance de Movilidad
- Nunca incluya patentes o matrículas reales de vehículos ni datos personales reales de ciudadanos (DNI/Cédula real, CPF, correos electrónicos, teléfonos, domicilios ni tarjetas bancarias).
- Utilice únicamente identificadores sintéticos (`MOV-1001` a `MOV-1004`, `CIUDADANO-DEMO`) y turnos simulados deterministas (`RTV-YYYYMMDD-XXXX`).
- Nunca incluya credenciales ni claves estáticas.
- Incluye un caso explícito de verificación fuera de alcance que redirige solicitudes de Licencia de Conducir al *Asistente Ciudadano para Emisión de Documentos*.
