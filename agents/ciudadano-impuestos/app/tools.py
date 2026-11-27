"""Deterministic, pure, stateless Spanish mocked tools for ciudadano-impuestos.

Covers the municipal tax calendar, deterministic tax & installment calculator
(`PLAN-20261201-XXXX`) with active Zero-PII rejection, tax exemption criteria,
and synthetic fiscal dossier lookup (`IMP-XXXX`).
Zero real PII, zero real tax IDs or payment cards, and zero mutable state.
"""
from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from types import MappingProxyType
from typing import Any

MAX_INPUT_LEN = 120
MAX_REF_LEN = 40
_SYNTHETIC_REF_RE = re.compile(
    r"^(?:CIUDADANO|DEMO|TEST|REF)-[A-Z0-9_-]{1,28}$",
    re.IGNORECASE,
)
MAX_PII_SCAN_LEN = 512

MIN_BASE_IMPONIBLE_USD = 1.0
MAX_BASE_IMPONIBLE_USD = 10_000_000.0
CUOTAS_PERMITIDAS: tuple[int, ...] = (1, 3, 6, 12)
FECHA_REFERENCIA_SIMULACION = "20261201"
FECHA_REFERENCIA_ISO = "2026-12-01"

_EXPEDIENTE_ID_RE = re.compile(r"^IMP-[0-9]{4}$")

_PII_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Bounded email pattern (ReDoS-safe, SEC-W2-01-01)
    re.compile(
        r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,24}"
    ),
    # Brazilian CPF (NNN.NNN.NNN-NN)
    re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"),
    # Argentine CUIT/CUIL (NN-NNNNNNNN-N)
    re.compile(r"\b\d{2}-\d{8}-\d\b"),
    # Chilean RUT (N.NNN.NNN-K or NN.NNN.NNN-K)
    re.compile(r"\b\d{1,2}\.\d{3}\.\d{3}-[0-9Kk]\b"),
    # Mexican RFC (3-4 letters + 6 digits + 3 alphanumeric)
    re.compile(r"\b[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}\b", re.IGNORECASE),
    # Spanish DNI / NIE / NIF
    re.compile(r"\b(?:\d{8}[A-Za-z]|[XYZxyz]\d{7}[A-Za-z])\b"),
    # Credit/debit card patterns (16 digits grouped in 4s)
    re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b"),
    # Long digit sequences (phones, bank accounts, tax/national IDs)
    re.compile(r"(?:\d[\s.-]?){8,}"),
    # Bearer tokens or Google API keys
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{12,}", re.IGNORECASE),
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
)

_AVISO_ORIENTATIVO = (
    "Los montos, alícuotas, descuentos y fechas devueltos son simulados y "
    "estrictamente orientativos (no vinculantes). Este asistente nunca solicita "
    "tarjetas bancarias, claves fiscales ni CUIT/RFC/RUT/NIF reales, ni procesa "
    "pagos ni declaraciones juradas oficiales."
)

_CANALES_PAGO_MUNICIPALES: tuple[str, ...] = (
    "Portal Tributario Municipal oficial (acceso externo autenticado)",
    "Ventanilla Municipal de Recaudación (atención presencial)",
    "Entidades bancarias y redes de cobro adheridas (nunca comparta tarjetas por chat)",
)

_TRIBUTOS_ORDEN: tuple[str, ...] = (
    "impuesto_predial",
    "patente_automotor",
    "tasa_comercial",
    "contribucion_servicios",
)

TRIBUTOS_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = MappingProxyType(
    {
        "impuesto_predial": MappingProxyType(
            {
                "nombre_oficial": "Impuesto Predial / Inmobiliario",
                "descripcion": (
                    "Tributo municipal anual sobre inmuebles urbanos y suburbanos "
                    "calculado según valuación fiscal orientativa."
                ),
                "alicuota_anual_porcentaje": 0.80,
                "descuento_pago_anticipado_porcentaje": 10,
                "fecha_limite_descuento": "2026-12-15",
                "periodicidad": "Anual (con opción de 3, 6 o 12 cuotas simuladas)",
                "fechas_vencimiento": (
                    "2026-12-15 — Pago anual anticipado con 10% de descuento simulado",
                    "2027-02-15 — Primer vencimiento trimestral / cuota inicial",
                    "2027-05-15 — Segundo vencimiento",
                    "2027-08-15 — Tercer vencimiento",
                    "2027-11-15 — Cuarto vencimiento",
                ),
                "canales_pago": _CANALES_PAGO_MUNICIPALES,
            }
        ),
        "patente_automotor": MappingProxyType(
            {
                "nombre_oficial": "Patente Automotor",
                "descripcion": (
                    "Tributo anual sobre vehículos radicados en la jurisdicción "
                    "municipal según valuación orientativa del rodado."
                ),
                "alicuota_anual_porcentaje": 2.50,
                "descuento_pago_anticipado_porcentaje": 8,
                "fecha_limite_descuento": "2026-12-20",
                "periodicidad": "Anual o bimestral (planes simulados de 1, 3, 6 o 12 cuotas)",
                "fechas_vencimiento": (
                    "2026-12-20 — Pago anual anticipado con 8% de descuento simulado",
                    "2027-02-20 — Cuota bimestral 1",
                    "2027-04-20 — Cuota bimestral 2",
                    "2027-06-20 — Cuota bimestral 3",
                    "2027-08-20 — Cuota bimestral 4",
                    "2027-10-20 — Cuota bimestral 5",
                ),
                "canales_pago": _CANALES_PAGO_MUNICIPALES,
            }
        ),
        "tasa_comercial": MappingProxyType(
            {
                "nombre_oficial": "Tasa Comercial Municipal",
                "descripcion": (
                    "Tasa por inspección, seguridad e higiene aplicable a locales "
                    "y actividades comerciales habilitadas en el municipio."
                ),
                "alicuota_anual_porcentaje": 1.20,
                "descuento_pago_anticipado_porcentaje": 5,
                "fecha_limite_descuento": "2026-12-18",
                "periodicidad": "Mensual / Anual anticipado (1, 3, 6 o 12 cuotas simuladas)",
                "fechas_vencimiento": (
                    "2026-12-18 — Pago anual anticipado con 5% de descuento simulado",
                    "Día 18 de cada mes hábil — Vencimiento mensual orientativo",
                ),
                "canales_pago": _CANALES_PAGO_MUNICIPALES,
            }
        ),
        "contribucion_servicios": MappingProxyType(
            {
                "nombre_oficial": "Contribución de Servicios Generales",
                "descripcion": (
                    "Contribución municipal destinada al mantenimiento de alumbrado "
                    "público, limpieza urbana y conservación de calzadas."
                ),
                "alicuota_anual_porcentaje": 0.50,
                "descuento_pago_anticipado_porcentaje": 6,
                "fecha_limite_descuento": "2026-12-22",
                "periodicidad": "Bimestral o anual anticipado (1, 3, 6 o 12 cuotas simuladas)",
                "fechas_vencimiento": (
                    "2026-12-22 — Pago anual anticipado con 6% de descuento simulado",
                    "2027-02-22 — Bimestre 1",
                    "2027-04-22 — Bimestre 2",
                    "2027-06-22 — Bimestre 3",
                    "2027-08-22 — Bimestre 4",
                    "2027-10-22 — Bimestre 5",
                    "2027-12-22 — Bimestre 6",
                ),
                "canales_pago": _CANALES_PAGO_MUNICIPALES,
            }
        ),
    }
)

_ALIAS_TRIBUTOS: MappingProxyType[str, str] = MappingProxyType(
    {
        # Exact normalized forms of advertised labels (REC-01 round-trip guarantee)
        "impuesto predial inmobiliario": "impuesto_predial",
        "patente automotor": "patente_automotor",
        "tasa comercial municipal": "tasa_comercial",
        "contribucion de servicios generales": "contribucion_servicios",
        # Natural Spanish aliases
        "impuesto predial": "impuesto_predial",
        "predial": "impuesto_predial",
        "impuesto inmobiliario": "impuesto_predial",
        "inmobiliario": "impuesto_predial",
        "inmueble": "impuesto_predial",
        "propiedad": "impuesto_predial",
        "bienes inmuebles": "impuesto_predial",
        "patente": "patente_automotor",
        "automotor": "patente_automotor",
        "impuesto automotor": "patente_automotor",
        "patente vehicular": "patente_automotor",
        "vehiculo": "patente_automotor",
        "rodado": "patente_automotor",
        "tasa comercial": "tasa_comercial",
        "comercial": "tasa_comercial",
        "tasa municipal": "tasa_comercial",
        "comercio": "tasa_comercial",
        "industria y comercio": "tasa_comercial",
        "habilitacion comercial": "tasa_comercial",
        "servicios generales": "contribucion_servicios",
        "contribucion servicios generales": "contribucion_servicios",
        "contribucion": "contribucion_servicios",
        "alumbrado barrido y limpieza": "contribucion_servicios",
        "abl": "contribucion_servicios",
        "servicios municipales": "contribucion_servicios",
    }
)

_RECARGO_CUOTAS_PORCENTAJE: MappingProxyType[int, float] = MappingProxyType(
    {
        1: 0.0,
        3: 0.0,
        6: 3.0,
        12: 6.0,
    }
)

_EXENCIONES_ORDEN: tuple[str, ...] = (
    "adulto_mayor",
    "persona_con_discapacidad",
    "vivienda_unica",
    "microemprendimiento",
)

EXENCIONES_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = MappingProxyType(
    {
        "adulto_mayor": MappingProxyType(
            {
                "nombre_oficial": "Adulto Mayor",
                "porcentaje_exencion_simulado": 100,
                "tributos_alcanzados": (
                    "Impuesto Predial / Inmobiliario",
                    "Contribución de Servicios Generales",
                ),
                "vigencia_renovacion": "Renovación anual con declaración simplificada en ventanilla",
                "plazo_estimado_evaluacion_dias_habiles": 10,
                "criterios_elegibilidad": (
                    "Persona titular mayor de 65 años con residencia permanente en el inmueble.",
                    "Inmueble destinado a vivienda única de uso familiar no comercial.",
                    "Ingresos previsionales dentro del tramo orientativo establecido por la ordenanza municipal.",
                ),
                "documentacion_requerida_presencial": (
                    "Presentar documento identificatorio vigente en ventanilla municipal (no lo comparta por chat).",
                    "Constancia de titularidad o posesión de vivienda única en formato físico o digital en sede.",
                    "Último recibo previsional o constancia de ingresos en ventanilla de recaudación.",
                ),
            }
        ),
        "persona_con_discapacidad": MappingProxyType(
            {
                "nombre_oficial": "Persona con Discapacidad",
                "porcentaje_exencion_simulado": 100,
                "tributos_alcanzados": (
                    "Impuesto Predial / Inmobiliario",
                    "Patente Automotor",
                    "Contribución de Servicios Generales",
                ),
                "vigencia_renovacion": "Vigente mientras permanezca activo el certificado oficial",
                "plazo_estimado_evaluacion_dias_habiles": 8,
                "criterios_elegibilidad": (
                    "Contar con certificado oficial vigente de discapacidad emitido por autoridad sanitaria.",
                    "Aplicable a la vivienda permanente y/o a un vehículo afectado al traslado de la persona beneficiaria.",
                    "No poseer deuda exigible sin plan de regularización vigente al momento de la solicitud.",
                ),
                "documentacion_requerida_presencial": (
                    "Certificado oficial de discapacidad vigente exhibido presencialmente en oficina tributaria.",
                    "Documento identificatorio vigente del titular o representante legal en ventanilla (nunca por chat).",
                    "Constancia de dominio del inmueble o vehículo según el tributo solicitado.",
                ),
            }
        ),
        "vivienda_unica": MappingProxyType(
            {
                "nombre_oficial": "Vivienda Única",
                "porcentaje_exencion_simulado": 50,
                "tributos_alcanzados": (
                    "Impuesto Predial / Inmobiliario",
                    "Contribución de Servicios Generales",
                ),
                "vigencia_renovacion": "Renovación bienal (cada 2 años fiscales)",
                "plazo_estimado_evaluacion_dias_habiles": 12,
                "criterios_elegibilidad": (
                    "Acreditar que el inmueble constituye la única propiedad del grupo familiar en la jurisdicción.",
                    "Valuación fiscal por debajo del tope orientativo municipal para vivienda social o familiar.",
                    "Uso exclusivamente habitacional sin explotación comercial ni locación a terceros.",
                ),
                "documentacion_requerida_presencial": (
                    "Declaración jurada de vivienda única completada en ventanilla municipal.",
                    "Constancia registral o catastral presentada presencialmente (sin compartir datos reales por chat).",
                    "Comprobante de domicilio del titular al acudir a la oficina tributaria.",
                ),
            }
        ),
        "microemprendimiento": MappingProxyType(
            {
                "nombre_oficial": "Microemprendimiento",
                "porcentaje_exencion_simulado": 40,
                "tributos_alcanzados": ("Tasa Comercial Municipal",),
                "vigencia_renovacion": "Renovación anual por los primeros 24 meses de actividad",
                "plazo_estimado_evaluacion_dias_habiles": 15,
                "criterios_elegibilidad": (
                    "Emprendimiento local inscripto en el registro municipal de microempresas con menos de 5 integrantes.",
                    "Facturación anual estimada dentro del tramo de microemprendimiento vigente.",
                    "Habilitación comercial municipal en regla o en trámite inicial.",
                ),
                "documentacion_requerida_presencial": (
                    "Constancia de inscripción en el registro municipal de microemprendimientos en sede.",
                    "Formulario de solicitud de beneficio promocional firmado presencialmente.",
                    "Habilitación comercial vigente exhibida en ventanilla (no comparta claves ni CUIT/RFC/RUT/NIF por chat).",
                ),
            }
        ),
    }
)

_ALIAS_EXENCIONES: MappingProxyType[str, str] = MappingProxyType(
    {
        # Exact normalized forms of advertised labels (REC-01 round-trip guarantee)
        "adulto mayor": "adulto_mayor",
        "persona con discapacidad": "persona_con_discapacidad",
        "vivienda unica": "vivienda_unica",
        "microemprendimiento": "microemprendimiento",
        # Natural Spanish aliases
        "adultos mayores": "adulto_mayor",
        "jubilado": "adulto_mayor",
        "jubilados": "adulto_mayor",
        "pensionado": "adulto_mayor",
        "pensionados": "adulto_mayor",
        "tercera edad": "adulto_mayor",
        "mayor": "adulto_mayor",
        "discapacidad": "persona_con_discapacidad",
        "personas con discapacidad": "persona_con_discapacidad",
        "certificado de discapacidad": "persona_con_discapacidad",
        "movilidad reducida": "persona_con_discapacidad",
        "vivienda": "vivienda_unica",
        "vivienda familiar": "vivienda_unica",
        "casa unica": "vivienda_unica",
        "hogar unico": "vivienda_unica",
        "unico inmueble": "vivienda_unica",
        "microemprendimientos": "microemprendimiento",
        "microempresa": "microemprendimiento",
        "emprendedor": "microemprendimiento",
        "emprendimiento": "microemprendimiento",
        "pequeno comercio": "microemprendimiento",
        "pyme": "microemprendimiento",
    }
)

EXPEDIENTES_FISCALES_SINTETICOS: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "IMP-1001": MappingProxyType(
                {
                    "tipo_tributo": "Impuesto Predial / Inmobiliario",
                    "estado_expediente": "Al día — Libre de deuda disponible",
                    "periodo_fiscal": "2026",
                    "fecha_actualizacion": "2026-11-20",
                    "saldo_simulado_usd": 0.0,
                    "siguiente_paso": (
                        "El expediente IMP-1001 no registra deuda exigible. Puede solicitar "
                        "la constancia de libre de deuda municipal mediante el portal oficial "
                        "o en ventanilla de recaudación."
                    ),
                    "documentacion_pendiente": (),
                }
            ),
            "IMP-1002": MappingProxyType(
                {
                    "tipo_tributo": "Patente Automotor",
                    "estado_expediente": "Plan de pagos vigente",
                    "periodo_fiscal": "2026",
                    "fecha_actualizacion": "2026-11-18",
                    "saldo_simulado_usd": 240.0,
                    "siguiente_paso": (
                        "El expediente IMP-1002 mantiene un plan de pagos activo de 6 cuotas "
                        "simuladas (4 abonadas, 2 pendientes). El próximo vencimiento "
                        "orientativo es el 2026-12-20 por canales habilitados."
                    ),
                    "documentacion_pendiente": (),
                }
            ),
            "IMP-1003": MappingProxyType(
                {
                    "tipo_tributo": "Impuesto Predial / Inmobiliario",
                    "estado_expediente": "Exención en revisión",
                    "periodo_fiscal": "2026",
                    "fecha_actualizacion": "2026-11-22",
                    "saldo_simulado_usd": 0.0,
                    "siguiente_paso": (
                        "La solicitud de exención por categoría Adulto Mayor asociada al "
                        "expediente IMP-1003 se encuentra en evaluación técnica. Plazo "
                        "estimado de resolución: 5 días hábiles."
                    ),
                    "documentacion_pendiente": (
                        "Verificación presencial de constancia de domicilio si el área fiscal lo requiere",
                    ),
                }
            ),
            "IMP-1004": MappingProxyType(
                {
                    "tipo_tributo": "Tasa Comercial Municipal",
                    "estado_expediente": "Saldo pendiente simulado",
                    "periodo_fiscal": "2026",
                    "fecha_actualizacion": "2026-11-24",
                    "saldo_simulado_usd": 315.5,
                    "siguiente_paso": (
                        "El expediente IMP-1004 registra un saldo pendiente simulado de "
                        "315.50 USD correspondiente al último bimestre. Puede simular un plan "
                        "de cuotas orientativo o regularizarlo por los canales municipales "
                        "habilitados."
                    ),
                    "documentacion_pendiente": (),
                }
            ),
        }
    )
)


def _normalizar_clave(valor: str) -> str:
    """Normalizes accents, punctuation, and case for deterministic catalog lookups."""
    descompuesto = unicodedata.normalize("NFKD", valor.strip().lower())
    sin_tildes = "".join(
        ch for ch in descompuesto if unicodedata.category(ch) != "Mn"
    )
    for sep in ("/", "-", "_", ",", "."):
        sin_tildes = sin_tildes.replace(sep, " ")
    return " ".join(sin_tildes.split())


def _contiene_pii_real(texto: str) -> bool:
    """Detects common real PII, tax IDs, cards, or secrets with bounded O(1) scan length."""
    muestra = texto[:MAX_PII_SCAN_LEN]
    return any(patron.search(muestra) for patron in _PII_PATTERNS)


def _tributos_disponibles_lista() -> list[str]:
    """Returns a fresh list of official Spanish municipal tax names."""
    return [TRIBUTOS_CATALOGO[k]["nombre_oficial"] for k in _TRIBUTOS_ORDEN]


def _categorias_exencion_lista() -> list[str]:
    """Returns a fresh list of official Spanish tax exemption categories."""
    return [EXENCIONES_CATALOGO[k]["nombre_oficial"] for k in _EXENCIONES_ORDEN]


def _resolver_tributo(tipo_tributo: str) -> str | None:
    """Resolves a Spanish municipal tax alias to its canonical catalog key."""
    if not isinstance(tipo_tributo, str):
        return None
    limpio = tipo_tributo.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_TRIBUTOS.get(_normalizar_clave(limpio))


def _resolver_exencion(categoria: str) -> str | None:
    """Resolves a Spanish tax exemption category alias to its canonical catalog key."""
    if not isinstance(categoria, str):
        return None
    limpio = categoria.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_EXENCIONES.get(_normalizar_clave(limpio))


def _error_tributo_no_reconocido() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported tax types."""
    return {
        "estado": "error",
        "codigo_error": "TRIBUTO_NO_RECONOCIDO",
        "mensaje": (
            "No se reconoció el tributo municipal solicitado. "
            "Seleccione uno de los tributos disponibles."
        ),
        "tributos_disponibles": _tributos_disponibles_lista(),
    }


def _error_categoria_exencion_no_reconocida() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported exemption categories."""
    return {
        "estado": "error",
        "codigo_error": "CATEGORIA_EXENCION_NO_RECONOCIDA",
        "mensaje": (
            "No se reconoció la categoría de exención solicitada. "
            "Seleccione una de las categorías de exención soportadas."
        ),
        "categorias_exencion_soportadas": _categorias_exencion_lista(),
    }


def consultar_calendario_tributario(tipo_tributo: str = "") -> dict[str, Any]:
    """Consulta el calendario tributario municipal, descuentos y canales de pago habilitados.

    Args:
        tipo_tributo: Filtro opcional de tributo municipal en español
            ("Impuesto Predial / Inmobiliario", "Patente Automotor",
            "Tasa Comercial Municipal" o "Contribución de Servicios Generales").
            Si se omite, devuelve los 4 tributos municipales.

    Returns:
        Diccionario en español con vencimientos, descuentos simulados por pago
        anticipado y canales habilitados, o un error estructurado.
    """
    if not isinstance(tipo_tributo, str):
        return _error_tributo_no_reconocido()

    filtro_tributo = ""
    if tipo_tributo.strip():
        tributo_key = _resolver_tributo(tipo_tributo)
        if tributo_key is None:
            return _error_tributo_no_reconocido()
        filtro_tributo = TRIBUTOS_CATALOGO[tributo_key]["nombre_oficial"]
        claves_a_mostrar: tuple[str, ...] = (tributo_key,)
    else:
        claves_a_mostrar = _TRIBUTOS_ORDEN

    calendario = [
        {
            "codigo_tributo": key,
            "tipo_tributo": TRIBUTOS_CATALOGO[key]["nombre_oficial"],
            "descripcion": TRIBUTOS_CATALOGO[key]["descripcion"],
            "alicuota_anual_porcentaje": TRIBUTOS_CATALOGO[key][
                "alicuota_anual_porcentaje"
            ],
            "periodicidad": TRIBUTOS_CATALOGO[key]["periodicidad"],
            "descuento_pago_anticipado_porcentaje": TRIBUTOS_CATALOGO[key][
                "descuento_pago_anticipado_porcentaje"
            ],
            "fecha_limite_descuento": TRIBUTOS_CATALOGO[key][
                "fecha_limite_descuento"
            ],
            "fechas_vencimiento": list(
                TRIBUTOS_CATALOGO[key]["fechas_vencimiento"]
            ),
            "canales_pago_habilitados": list(
                TRIBUTOS_CATALOGO[key]["canales_pago"]
            ),
        }
        for key in claves_a_mostrar
    ]

    return {
        "estado": "ok",
        "filtro_tributo": filtro_tributo,
        "total_tributos": len(calendario),
        "calendario": calendario,
        "tributos_disponibles": _tributos_disponibles_lista(),
        "aviso_orientativo": _AVISO_ORIENTATIVO,
        "simulado": True,
    }


def simular_liquidacion_tributo(
    tipo_tributo: str,
    base_imponible_usd: float,
    cuotas: int = 1,
    referencia_ciudadano: str = "CIUDADANO-DEMO",
) -> dict[str, Any]:
    """Simula una liquidación tributaria orientativa y emite un código PLAN-20261201-XXXX.

    Cálculo puro y determinista sobre base imponible acotada (1..10,000,000 USD) y
    cuotas permitidas (1, 3, 6 o 12). Rechaza activamente datos personales, tarjetas
    y claves/identificadores fiscales reales en `referencia_ciudadano`.

    Args:
        tipo_tributo: Tributo municipal en español ("Impuesto Predial / Inmobiliario",
            "Patente Automotor", "Tasa Comercial Municipal" o
            "Contribución de Servicios Generales").
        base_imponible_usd: Valuación o base imponible orientativa en USD
            (entre 1 y 10,000,000).
        cuotas: Cantidad de cuotas del plan simulado (1, 3, 6 o 12; por defecto 1).
        referencia_ciudadano: Identificador sintético corto sin datos personales
            ni fiscales reales (por defecto "CIUDADANO-DEMO").

    Returns:
        Diccionario en español con el detalle simulado de alícuota, descuento o
        recargo, monto total, valor de cuota y código `PLAN-20261201-XXXX`, o un
        error estructurado.
    """
    if isinstance(referencia_ciudadano, str) and _contiene_pii_real(referencia_ciudadano):
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad, no ingrese datos personales reales (como correo electrónico, "
                "teléfono o número real de documento). Utilice únicamente un identificador "
                "sintético válido como CIUDADANO-DEMO."
            ),
        }

    tributo_key = _resolver_tributo(tipo_tributo)
    if tributo_key is None:
        return _error_tributo_no_reconocido()

    if (
        isinstance(base_imponible_usd, bool)
        or not isinstance(base_imponible_usd, (int, float))
        or not math.isfinite(base_imponible_usd)
    ):
        return {
            "estado": "error",
            "codigo_error": "BASE_IMPONIBLE_INVALIDA",
            "mensaje": (
                "La base imponible debe ser un valor numérico finito en USD "
                "entre 1 y 10,000,000."
            ),
        }
    base_val = float(base_imponible_usd)
    if base_val < MIN_BASE_IMPONIBLE_USD or base_val > MAX_BASE_IMPONIBLE_USD:
        return {
            "estado": "error",
            "codigo_error": "BASE_IMPONIBLE_INVALIDA",
            "mensaje": (
                "La base imponible en USD debe ubicarse entre 1 y 10,000,000 "
                "para ejecutar la simulación orientativa."
            ),
        }

    if (
        isinstance(cuotas, bool)
        or not isinstance(cuotas, int)
        or cuotas not in CUOTAS_PERMITIDAS
    ):
        return {
            "estado": "error",
            "codigo_error": "CUOTAS_NO_VALIDAS",
            "mensaje": (
                "La cantidad de cuotas no es válida. "
                "Seleccione un plan de 1, 3, 6 o 12 cuotas."
            ),
            "cuotas_permitidas": list(CUOTAS_PERMITIDAS),
        }

    if not isinstance(referencia_ciudadano, str) or not referencia_ciudadano.strip():
        return {
            "estado": "error",
            "codigo_error": "REFERENCIA_INVALIDA",
            "mensaje": (
                "La referencia ciudadana debe ser un identificador sintético corto "
                "(entre 1 y 40 caracteres, por ejemplo CIUDADANO-DEMO)."
            ),
        }
    ref_limpia = " ".join(referencia_ciudadano.strip().split())
    if _contiene_pii_real(ref_limpia):
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad, no ingrese datos personales, tarjetas bancarias ni "
                "identificadores fiscales reales (como CUIT, RFC, RUT, NIF, correo "
                "electrónico o teléfono). Utilice una referencia sintética como "
                "CIUDADANO-DEMO."
            ),
        }
    if len(ref_limpia) > MAX_REF_LEN or not _SYNTHETIC_REF_RE.match(ref_limpia):
        return {
            "estado": "error",
            "codigo_error": "REFERENCIA_INVALIDA",
            "mensaje": (
                "La referencia ciudadana supera el máximo de 40 caracteres. "
                "Utilice un identificador sintético breve como CIUDADANO-DEMO."
            ),
        }

    ficha = TRIBUTOS_CATALOGO[tributo_key]
    alicuota = float(ficha["alicuota_anual_porcentaje"])
    desc_pct = int(ficha["descuento_pago_anticipado_porcentaje"]) if cuotas == 1 else 0
    recargo_pct = float(_RECARGO_CUOTAS_PORCENTAJE[cuotas])

    base_redondeada = round(base_val, 2)
    monto_base_tributo = round(base_redondeada * (alicuota / 100.0), 2)
    descuento_usd = round(monto_base_tributo * (desc_pct / 100.0), 2)
    recargo_usd = round(monto_base_tributo * (recargo_pct / 100.0), 2)
    total_estimado = round(monto_base_tributo - descuento_usd + recargo_usd, 2)
    monto_por_cuota = round(total_estimado / cuotas, 2)

    ref_normalizada = ref_limpia.upper()
    clave_hash = (
        f"{tributo_key}|{base_redondeada:.2f}|{cuotas}|{ref_normalizada}"
    )
    sufijo = hashlib.sha256(clave_hash.encode("utf-8")).hexdigest()[:4].upper()
    codigo_plan = f"PLAN-{FECHA_REFERENCIA_SIMULACION}-{sufijo}"

    return {
        "estado": "ok",
        "codigo_plan": codigo_plan,
        "fecha_referencia": FECHA_REFERENCIA_ISO,
        "codigo_tributo": tributo_key,
        "tipo_tributo": ficha["nombre_oficial"],
        "base_imponible_usd": base_redondeada,
        "alicuota_anual_porcentaje": alicuota,
        "monto_base_tributo_usd": monto_base_tributo,
        "cuotas": cuotas,
        "descuento_pago_anticipado_porcentaje": desc_pct,
        "descuento_aplicado_usd": descuento_usd,
        "recargo_financiacion_porcentaje": recargo_pct,
        "recargo_financiacion_usd": recargo_usd,
        "total_estimado_usd": total_estimado,
        "monto_por_cuota_usd": monto_por_cuota,
        "referencia_ciudadano": ref_normalizada,
        "aviso_orientativo": _AVISO_ORIENTATIVO,
        "simulado": True,
    }


def consultar_requisitos_exencion(categoria: str) -> dict[str, Any]:
    """Consulta criterios de elegibilidad y documentación para exenciones tributarias.

    Args:
        categoria: Categoría de exención en español ("Adulto Mayor",
            "Persona con Discapacidad", "Vivienda Única" o "Microemprendimiento").

    Returns:
        Diccionario en español con el porcentaje simulado, tributos alcanzados,
        criterios y documentación presencial, o un error estructurado.
    """
    cat_key = _resolver_exencion(categoria)
    if cat_key is None:
        return _error_categoria_exencion_no_reconocida()

    ficha = EXENCIONES_CATALOGO[cat_key]
    return {
        "estado": "ok",
        "codigo_categoria": cat_key,
        "categoria": ficha["nombre_oficial"],
        "porcentaje_exencion_simulado": ficha["porcentaje_exencion_simulado"],
        "tributos_alcanzados": list(ficha["tributos_alcanzados"]),
        "vigencia_renovacion": ficha["vigencia_renovacion"],
        "plazo_estimado_evaluacion_dias_habiles": ficha[
            "plazo_estimado_evaluacion_dias_habiles"
        ],
        "criterios_elegibilidad": list(ficha["criterios_elegibilidad"]),
        "documentacion_requerida_presencial": list(
            ficha["documentacion_requerida_presencial"]
        ),
        "categorias_exencion_soportadas": _categorias_exencion_lista(),
        "aviso_orientativo": _AVISO_ORIENTATIVO,
        "simulado": True,
    }


def consultar_estado_expediente_fiscal(id_expediente: str) -> dict[str, Any]:
    """Consulta el estado de un expediente fiscal sintético mediante su código IMP-XXXX.

    Args:
        id_expediente: Código identificador del expediente fiscal en formato IMP-XXXX
            (por ejemplo, "IMP-1001" o "IMP-1003").

    Returns:
        Diccionario en español con el estado, saldo simulado y siguiente paso del
        expediente fiscal, o un error estructurado.
    """
    if not isinstance(id_expediente, str):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_EXPEDIENTE_INVALIDO",
            "mensaje": (
                "El formato del identificador de expediente fiscal no es válido. "
                "Utilice el formato IMP-XXXX (por ejemplo, IMP-1001)."
            ),
        }

    if _contiene_pii_real(id_expediente):
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad, no ingrese datos personales reales (como correo electrónico, "
                "teléfono o número real de documento). Utilice únicamente un identificador "
                "sintético válido como CIUDADANO-DEMO."
            ),
        }
    limpio = id_expediente.strip().upper()
    if len(limpio) > MAX_INPUT_LEN or not _EXPEDIENTE_ID_RE.match(limpio):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_EXPEDIENTE_INVALIDO",
            "mensaje": (
                "El formato del identificador de expediente fiscal no es válido. "
                "Utilice el formato IMP-XXXX (por ejemplo, IMP-1001)."
            ),
        }

    registro = EXPEDIENTES_FISCALES_SINTETICOS.get(limpio)
    if registro is None:
        return {
            "estado": "error",
            "codigo_error": "EXPEDIENTE_NO_ENCONTRADO",
            "mensaje": (
                f"No se encontró un expediente fiscal registrado con el código {limpio}. "
                "Verifique el identificador e inténtelo nuevamente."
            ),
        }

    return {
        "estado": "ok",
        "id_expediente": limpio,
        "tipo_tributo": registro["tipo_tributo"],
        "estado_expediente": registro["estado_expediente"],
        "periodo_fiscal": registro["periodo_fiscal"],
        "fecha_actualizacion": registro["fecha_actualizacion"],
        "saldo_simulado_usd": registro["saldo_simulado_usd"],
        "siguiente_paso": registro["siguiente_paso"],
        "documentacion_pendiente": list(registro["documentacion_pendiente"]),
        "aviso_orientativo": _AVISO_ORIENTATIVO,
        "simulado": True,
    }
