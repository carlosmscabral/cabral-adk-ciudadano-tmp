# Conjunto de Evaluación Sintético (`evals/synthetic/`)

Este directorio almacena exclusivamente casos de evaluación sintéticos en español (`*.evalset.json`) para `agents/ciudadano-vivienda/`.

## Política Zero-PII y Privacidad Inmobiliaria
- Nunca incluya datos personales ni patrimoniales reales de ciudadanos (domicilios reales, números de escrituras, partidas inmobiliarias, datos bancarios hipotecarios, DNI/Cédula real, CPF, correos electrónicos ni teléfonos).
- Utilice únicamente zonas catastrales sintéticas (`Zona Catastral Centro`, `Zona Catastral Norte`, `Zona Catastral Sur`, `Zona Periurbana`), identificadores sintéticos (`VIV-1001` a `VIV-1004`, `CIUDADANO-DEMO`) y solicitudes simuladas deterministas (`SOLV-20261201-XXXX`).
- Nunca incluya credenciales ni claves estáticas.
- Incluye casos de verificación de rechazo de domicilios/escrituras reales, datos bancarios hipotecarios y mediación de litigios privados entre propietarios e inquilinos.
