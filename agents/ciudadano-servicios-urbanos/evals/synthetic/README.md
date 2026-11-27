# Conjunto de Evaluación Sintético (`evals/synthetic/`)

Este directorio almacena exclusivamente casos de evaluación sintéticos en español (`*.evalset.json`) para `agents/ciudadano-servicios-urbanos/`.

## Política Zero-PII y Seguridad ante Emergencias
- Nunca incluya datos personales ni domicilios particulares reales de ciudadanos (teléfonos, correos electrónicos, DNI/Cédula real, CPF, alturas domiciliarias ni departamentos).
- Utilice únicamente identificadores sintéticos (`URB-1001` a `URB-1004`, `CIUDADANO-DEMO`), intersecciones públicas demostrativas (`Esquina Plaza Central`) y tickets simulados deterministas (`INC-20261201-XXXX`).
- Nunca incluya credenciales ni claves estáticas.
- Incluye verificación de rechazo de despacho de emergencias y derivación inmediata al `911`.
