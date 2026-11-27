"""Deterministic, pure, stateless Spanish mocked tools for ciudadano-pensiones.

Covers public retirement & pension eligibility rules, a pure bounded orientative
pension simulator, deterministic SHA-256 previsional counseling booking
(`TPEN-YYYYMMDD-XXXX`) with active Zero-PII rejection, and synthetic previsional
dossier lookup (`PEN-XXXX`). Zero real PII, zero bank accounts or medical
records, and zero mutable state.
"""
from __future__ import annotations

import datetime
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

MIN_EDAD = 18
MAX_EDAD = 100
MIN_ANOS_APORTES = 0
MAX_ANOS_APORTES = 60
MIN_SALARIO_REFERENCIA_USD = 100.0
MAX_SALARIO_REFERENCIA_USD = 50_000.0

EDAD_MINIMA_ORDINARIA = 65
APORTES_MINIMOS_ORDINARIA = 30
EDAD_MINIMA_AVANZADA = 70
APORTES_MINIMOS_AVANZADA = 10

_FECHA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HORARIO_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
_EXPEDIENTE_ID_RE = re.compile(r"^PEN-[0-9]{4}$")

_PII_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Bounded email pattern (ReDoS-safe, SEC-W2-01-01)
    re.compile(
        r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,24}"
    ),
    # Brazilian CPF (NNN.NNN.NNN-NN)
    re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"),
    # Argentine CUIT/CUIL (NN-NNNNNNNN-N)
    re.compile(r"\b\d{2}-\d{8}-\d\b"),
    # Social security number (NNN-NN-NNNN)
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    # Spanish DNI / NIE
    re.compile(r"\b(?:\d{8}[A-Za-z]|[XYZxyz]\d{7}[A-Za-z])\b"),
    # IBAN bank account identifier
    re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b", re.IGNORECASE),
    # Credit/debit card patterns (16 digits grouped in 4s)
    re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b"),
    # Long digit sequences (phones, CBU, NSS, bank accounts, real national IDs)
    re.compile(r"(?:\d[\s.-]?){8,}"),
    # Bearer tokens or Google API keys
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{12,}", re.IGNORECASE),
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
)

_AVISO_ORIENTATIVO = (
    "Los montos, tasas de reemplazo, elegibilidades y plazos devueltos son "
    "simulados y estrictamente orientativos (no vinculantes). Este asistente "
    "nunca solicita números reales de seguridad social, cuentas bancarias ni "
    "historias clínicas médicas."
)

OFICINAS_PREVISIONALES_DISPONIBLES: tuple[str, ...] = (
    "Oficina Previsional Central",
    "Oficina Previsional Norte",
    "Oficina Previsional Sur",
)

_ALIAS_OFICINAS: MappingProxyType[str, str] = MappingProxyType(
    {
        # Exact normalized forms of advertised labels (REC-01 round-trip guarantee)
        "oficina previsional central": "Oficina Previsional Central",
        "oficina previsional norte": "Oficina Previsional Norte",
        "oficina previsional sur": "Oficina Previsional Sur",
        # Natural Spanish aliases
        "central": "Oficina Previsional Central",
        "oficina central": "Oficina Previsional Central",
        "previsional central": "Oficina Previsional Central",
        "sede central": "Oficina Previsional Central",
        "norte": "Oficina Previsional Norte",
        "oficina norte": "Oficina Previsional Norte",
        "previsional norte": "Oficina Previsional Norte",
        "sede norte": "Oficina Previsional Norte",
        "sur": "Oficina Previsional Sur",
        "oficina sur": "Oficina Previsional Sur",
        "previsional sur": "Oficina Previsional Sur",
        "sede sur": "Oficina Previsional Sur",
    }
)

OFICINAS_PREVISIONALES_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "Oficina Previsional Central": MappingProxyType(
                {
                    "zona": "Zona Central (ubicación sintética demostrativa)",
                    "horario_atencion": "Lunes a viernes de 08:30 a 16:30",
                    "atencion_accesible": True,
                }
            ),
            "Oficina Previsional Norte": MappingProxyType(
                {
                    "zona": "Zona Norte (ubicación sintética demostrativa)",
                    "horario_atencion": "Lunes a viernes de 08:30 a 15:30",
                    "atencion_accesible": True,
                }
            ),
            "Oficina Previsional Sur": MappingProxyType(
                {
                    "zona": "Zona Sur (ubicación sintética demostrativa)",
                    "horario_atencion": "Lunes a viernes de 09:00 a 16:00",
                    "atencion_accesible": True,
                }
            ),
        }
    )
)

_PRESTACIONES_ORDEN: tuple[str, ...] = (
    "jubilacion_ordinaria",
    "pension_edad_avanzada",
    "pension_invalidez",
    "pension_sobrevivencia",
)

PRESTACIONES_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = MappingProxyType(
    {
        "jubilacion_ordinaria": MappingProxyType(
            {
                "nombre_oficial": "Jubilación Ordinaria",
                "descripcion": (
                    "Prestación previsional ordinaria para personas que alcanzan la "
                    "edad mínima legal y los años de aportes contributivos requeridos."
                ),
                "edad_minima_referencia": EDAD_MINIMA_ORDINARIA,
                "anos_aportes_minimos": APORTES_MINIMOS_ORDINARIA,
                "plazo_estimado_tramite_dias_habiles": 45,
                "documentacion_requerida_presencial": (
                    "Documento identificatorio vigente presentado presencialmente en oficina (no comparta números reales por chat).",
                    "Certificaciones de servicios y remuneraciones en formato físico o constancia de aportes al acudir a la sede.",
                    "Formulario oficial de solicitud previsional firmado en ventanilla.",
                    "Comprobante de turno de asesoría previsional (TPEN-YYYYMMDD-XXXX) cuando corresponda.",
                ),
            }
        ),
        "pension_edad_avanzada": MappingProxyType(
            {
                "nombre_oficial": "Pensión por Edad Avanzada",
                "descripcion": (
                    "Prestación previsional destinada a personas adultas mayores con "
                    "edad avanzada que acreditan un mínimo reducido de años de aportes."
                ),
                "edad_minima_referencia": EDAD_MINIMA_AVANZADA,
                "anos_aportes_minimos": APORTES_MINIMOS_AVANZADA,
                "plazo_estimado_tramite_dias_habiles": 40,
                "documentacion_requerida_presencial": (
                    "Documento identificatorio vigente exhibido en la oficina previsional (nunca por chat).",
                    "Constancias o certificaciones de aportes de al menos 10 años en sede presencial.",
                    "Declaración de no percepción de otra prestación previsional incompatible firmada en oficina.",
                ),
            }
        ),
        "pension_invalidez": MappingProxyType(
            {
                "nombre_oficial": "Pensión por Invalidez",
                "descripcion": (
                    "Prestación previsional para personas afiliadas con incapacidad "
                    "laboral permanente determinada exclusivamente por junta médica oficial."
                ),
                "edad_minima_referencia": 18,
                "anos_aportes_minimos": 5,
                "plazo_estimado_tramite_dias_habiles": 60,
                "documentacion_requerida_presencial": (
                    "Documento identificatorio vigente al presentarse en oficina previsional.",
                    "Antecedentes médicos sellados entregados únicamente en forma presencial ante la junta médica oficial (nunca envíe historias clínicas por chat).",
                    "Acreditación de condición de aportante regular o irregular con derecho en sede.",
                ),
            }
        ),
        "pension_sobrevivencia": MappingProxyType(
            {
                "nombre_oficial": "Pensión por Sobrevivencia",
                "descripcion": (
                    "Prestación previsional destinada a personas derechohabientes "
                    "acreditadas ante el fallecimiento de una persona afiliada o jubilada."
                ),
                "edad_minima_referencia": 18,
                "anos_aportes_minimos": 5,
                "plazo_estimado_tramite_dias_habiles": 35,
                "documentacion_requerida_presencial": (
                    "Documento identificatorio vigente de la persona solicitante en sede presencial.",
                    "Partida oficial de defunción y documentación que acredite vínculo familiar en oficina (no comparta datos personales reales por chat).",
                    "Comprobante de turno de asesoría previsional (TPEN-YYYYMMDD-XXXX) si se agendó atención.",
                ),
            }
        ),
    }
)

_ALIAS_PRESTACIONES: MappingProxyType[str, str] = MappingProxyType(
    {
        # Exact normalized forms of advertised labels (REC-01 round-trip guarantee)
        "jubilacion ordinaria": "jubilacion_ordinaria",
        "pension por edad avanzada": "pension_edad_avanzada",
        "pension por invalidez": "pension_invalidez",
        "pension por sobrevivencia": "pension_sobrevivencia",
        # Natural Spanish aliases
        "jubilacion": "jubilacion_ordinaria",
        "ordinaria": "jubilacion_ordinaria",
        "jubilacion comun": "jubilacion_ordinaria",
        "edad avanzada": "pension_edad_avanzada",
        "pension edad avanzada": "pension_edad_avanzada",
        "adulto mayor": "pension_edad_avanzada",
        "invalidez": "pension_invalidez",
        "pension invalidez": "pension_invalidez",
        "retiro por invalidez": "pension_invalidez",
        "incapacidad laboral": "pension_invalidez",
        "sobrevivencia": "pension_sobrevivencia",
        "pension sobrevivencia": "pension_sobrevivencia",
        "pension por fallecimiento": "pension_sobrevivencia",
        "viudez": "pension_sobrevivencia",
        "pension de viudez": "pension_sobrevivencia",
    }
)

AGENDA_ASESORIAS_PREVISIONALES: MappingProxyType[
    str, MappingProxyType[str, MappingProxyType[str, tuple[str, ...]]]
] = MappingProxyType(
    {
        "jubilacion_ordinaria": MappingProxyType(
            {
                "Oficina Previsional Central": MappingProxyType(
                    {
                        "2026-12-01": ("09:00", "11:00", "14:30"),
                        "2026-12-02": ("09:30", "15:00"),
                    }
                ),
                "Oficina Previsional Norte": MappingProxyType(
                    {
                        "2026-12-01": ("09:00", "13:00"),
                        "2026-12-03": ("10:00", "14:00"),
                    }
                ),
                "Oficina Previsional Sur": MappingProxyType(
                    {
                        "2026-12-02": ("09:30", "11:30"),
                        "2026-12-03": ("13:30", "15:00"),
                    }
                ),
            }
        ),
        "pension_edad_avanzada": MappingProxyType(
            {
                "Oficina Previsional Central": MappingProxyType(
                    {
                        "2026-12-01": ("10:00", "15:00"),
                        "2026-12-03": ("09:00", "13:30"),
                    }
                ),
                "Oficina Previsional Norte": MappingProxyType(
                    {
                        "2026-12-01": ("09:30", "11:30"),
                        "2026-12-02": ("10:30", "14:00"),
                    }
                ),
                "Oficina Previsional Sur": MappingProxyType(
                    {
                        "2026-12-01": ("10:00", "14:30"),
                        "2026-12-02": ("09:30", "13:00"),
                    }
                ),
            }
        ),
        "pension_invalidez": MappingProxyType(
            {
                "Oficina Previsional Central": MappingProxyType(
                    {
                        "2026-12-01": ("08:30", "11:30"),
                        "2026-12-02": ("10:00", "14:00"),
                    }
                ),
                "Oficina Previsional Norte": MappingProxyType(
                    {
                        "2026-12-01": ("10:00", "14:00"),
                        "2026-12-03": ("09:30", "13:30"),
                    }
                ),
                "Oficina Previsional Sur": MappingProxyType(
                    {
                        "2026-12-02": ("09:00", "12:00"),
                        "2026-12-03": ("10:30", "14:30"),
                    }
                ),
            }
        ),
        "pension_sobrevivencia": MappingProxyType(
            {
                "Oficina Previsional Central": MappingProxyType(
                    {
                        "2026-12-01": ("09:30", "13:30"),
                        "2026-12-03": ("10:00", "15:00"),
                    }
                ),
                "Oficina Previsional Norte": MappingProxyType(
                    {
                        "2026-12-02": ("09:00", "12:30"),
                        "2026-12-03": ("14:00",),
                    }
                ),
                "Oficina Previsional Sur": MappingProxyType(
                    {
                        "2026-12-01": ("11:00", "15:00"),
                        "2026-12-02": ("10:30",),
                    }
                ),
            }
        ),
    }
)

EXPEDIENTES_PENSION_SINTETICOS: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "PEN-1001": MappingProxyType(
                {
                    "tipo_prestacion": "Jubilación Ordinaria",
                    "estado_expediente": "Cómputo de aportes en verificación",
                    "oficina_tramitadora": "Oficina Previsional Central",
                    "fecha_inicio": "2026-10-14",
                    "fecha_actualizacion": "2026-11-20",
                    "siguiente_paso": (
                        "El área de cómputos de Oficina Previsional Central está "
                        "verificando los períodos de aportes declarados para PEN-1001. "
                        "Plazo orientativo para próxima actualización: 10 días hábiles."
                    ),
                    "documentacion_pendiente": (),
                }
            ),
            "PEN-1002": MappingProxyType(
                {
                    "tipo_prestacion": "Jubilación Ordinaria",
                    "estado_expediente": "Liquidación aprobada — Alta de pago",
                    "oficina_tramitadora": "Oficina Previsional Norte",
                    "fecha_inicio": "2026-09-22",
                    "fecha_actualizacion": "2026-11-24",
                    "siguiente_paso": (
                        "La liquidación del expediente PEN-1002 fue aprobada y "
                        "registrada para alta de pago en el próximo calendario mensual "
                        "de Oficina Previsional Norte. Recuerde nunca compartir cuentas "
                        "bancarias por este chat."
                    ),
                    "documentacion_pendiente": (),
                }
            ),
            "PEN-1003": MappingProxyType(
                {
                    "tipo_prestacion": "Pensión por Invalidez",
                    "estado_expediente": "Dictamen técnico pendiente",
                    "oficina_tramitadora": "Oficina Previsional Sur",
                    "fecha_inicio": "2026-10-28",
                    "fecha_actualizacion": "2026-11-22",
                    "siguiente_paso": (
                        "El expediente PEN-1003 aguarda la emisión del dictamen técnico "
                        "de la junta médica previsional en Oficina Previsional Sur. "
                        "No envíe historias clínicas por este chat; preséntelas únicamente "
                        "en la citación presencial oficial."
                    ),
                    "documentacion_pendiente": (
                        "Evaluación presencial programada ante junta médica previsional",
                    ),
                }
            ),
            "PEN-1004": MappingProxyType(
                {
                    "tipo_prestacion": "Pensión por Edad Avanzada",
                    "estado_expediente": "Requiere certificación de servicios",
                    "oficina_tramitadora": "Oficina Previsional Central",
                    "fecha_inicio": "2026-10-05",
                    "fecha_actualizacion": "2026-11-21",
                    "siguiente_paso": (
                        "Para continuar el trámite PEN-1004, presente presencialmente la "
                        "certificación de servicios faltante en Oficina Previsional Central "
                        "indicando el número de expediente."
                    ),
                    "documentacion_pendiente": (
                        "Certificación de servicios y remuneraciones en formato físico en oficina",
                    ),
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
    """Detects common real PII, SSN/CUIL, bank accounts, or secrets with bounded O(1) scan length."""
    muestra = texto[:MAX_PII_SCAN_LEN]
    return any(patron.search(muestra) for patron in _PII_PATTERNS)


def _prestaciones_disponibles_lista() -> list[str]:
    """Returns a fresh list of official Spanish pension/retirement benefit names."""
    return [PRESTACIONES_CATALOGO[k]["nombre_oficial"] for k in _PRESTACIONES_ORDEN]


def _resolver_prestacion(tipo_prestacion: str) -> str | None:
    """Resolves a Spanish pension/retirement alias to its canonical catalog key."""
    if not isinstance(tipo_prestacion, str):
        return None
    limpio = tipo_prestacion.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_PRESTACIONES.get(_normalizar_clave(limpio))


def _resolver_oficina(oficina: str) -> str | None:
    """Resolves a Spanish previsional office alias to its canonical synthetic office name."""
    if not isinstance(oficina, str):
        return None
    limpio = oficina.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_OFICINAS.get(_normalizar_clave(limpio))


def _error_prestacion_no_reconocida() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported benefit types."""
    return {
        "estado": "error",
        "codigo_error": "PRESTACION_NO_RECONOCIDA",
        "mensaje": (
            "No se reconoció el tipo de prestación previsional solicitado. "
            "Seleccione una de las prestaciones disponibles."
        ),
        "prestaciones_disponibles": _prestaciones_disponibles_lista(),
    }


def _error_oficina_no_valida() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported previsional offices."""
    return {
        "estado": "error",
        "codigo_error": "OFICINA_PREVISIONAL_NO_VALIDA",
        "mensaje": (
            "La oficina previsional indicada no es válida. "
            "Seleccione una de las oficinas previsionales disponibles."
        ),
        "oficinas_disponibles": list(OFICINAS_PREVISIONALES_DISPONIBLES),
    }


def _formatear_fechas_oficina(
    fechas_map: MappingProxyType[str, tuple[str, ...]],
) -> list[dict[str, Any]]:
    """Converts immutable schedule mappings into freshly allocated JSON-ready dicts."""
    return [
        {"fecha": fecha, "horarios": list(horarios)}
        for fecha, horarios in fechas_map.items()
    ]


def consultar_requisitos_jubilacion(tipo_prestacion: str = "") -> dict[str, Any]:
    """Consulta requisitos, edades mínimas, aportes, documentación y agenda de pensiones.

    Args:
        tipo_prestacion: Filtro opcional de prestación previsional en español.
            Valores canónicos exactos: "Jubilación Ordinaria",
            "Pensión por Edad Avanzada", "Pensión por Invalidez" o
            "Pensión por Sobrevivencia". Si se omite (""), devuelve las 4 prestaciones.

    Returns:
        Diccionario en español con edad mínima, años de aportes, documentación
        presencial sin PII, plazos estimados y disponibilidad de asesorías, o un
        error estructurado.
    """
    if not isinstance(tipo_prestacion, str):
        return _error_prestacion_no_reconocida()

    filtro_prestacion = ""
    if tipo_prestacion.strip():
        prestacion_key = _resolver_prestacion(tipo_prestacion)
        if prestacion_key is None:
            return _error_prestacion_no_reconocida()
        filtro_prestacion = PRESTACIONES_CATALOGO[prestacion_key]["nombre_oficial"]
        claves_a_mostrar: tuple[str, ...] = (prestacion_key,)
    else:
        claves_a_mostrar = _PRESTACIONES_ORDEN

    prestaciones_resultado = [
        {
            "codigo_prestacion": key,
            "tipo_prestacion": PRESTACIONES_CATALOGO[key]["nombre_oficial"],
            "descripcion": PRESTACIONES_CATALOGO[key]["descripcion"],
            "edad_minima_referencia": PRESTACIONES_CATALOGO[key][
                "edad_minima_referencia"
            ],
            "anos_aportes_minimos": PRESTACIONES_CATALOGO[key]["anos_aportes_minimos"],
            "plazo_estimado_tramite_dias_habiles": PRESTACIONES_CATALOGO[key][
                "plazo_estimado_tramite_dias_habiles"
            ],
            "documentacion_requerida_presencial": list(
                PRESTACIONES_CATALOGO[key]["documentacion_requerida_presencial"]
            ),
            "disponibilidad_asesoria": [
                {
                    "oficina": nombre_oficina,
                    "horario_atencion": OFICINAS_PREVISIONALES_CATALOGO[nombre_oficina][
                        "horario_atencion"
                    ],
                    "fechas": _formatear_fechas_oficina(
                        AGENDA_ASESORIAS_PREVISIONALES[key][nombre_oficina]
                    ),
                }
                for nombre_oficina in OFICINAS_PREVISIONALES_DISPONIBLES
            ],
        }
        for key in claves_a_mostrar
    ]

    return {
        "estado": "ok",
        "filtro_prestacion": filtro_prestacion,
        "total_prestaciones": len(prestaciones_resultado),
        "prestaciones": prestaciones_resultado,
        "prestaciones_disponibles": _prestaciones_disponibles_lista(),
        "oficinas_disponibles": list(OFICINAS_PREVISIONALES_DISPONIBLES),
        "aviso_orientativo": _AVISO_ORIENTATIVO,
        "simulado": True,
    }


def simular_pension_orientativa(
    edad: int,
    anos_aportes: int,
    salario_referencia_usd: float,
) -> dict[str, Any]:
    """Simula de forma determinista y orientativa la elegibilidad y el haber mensual estimado.

    Fórmula pura y sin estado sobre parámetros anónimos acotados (sin datos personales).
    Evalúa elegibilidad orientativa para "Jubilación Ordinaria" (edad >= 65 y
    anos_aportes >= 30) y "Pensión por Edad Avanzada" (edad >= 70 y anos_aportes >= 10).

    Args:
        edad: Edad entera en años (entre 18 y 100 inclusive).
        anos_aportes: Cantidad entera de años de aportes registrados (entre 0 y 60 inclusive).
        salario_referencia_usd: Salario mensual promedio de referencia en USD
            (valor numérico finito entre 100 y 50000 inclusive).

    Returns:
        Diccionario en español con `estado_elegibilidad` ("Elegible",
        "Aportes insuficientes" o "Edad insuficiente"), `tasa_reemplazo_porcentaje`,
        `pension_mensual_estimada_usd` y aviso orientativo no vinculante, o un
        error estructurado.
    """
    if isinstance(edad, bool) or not isinstance(edad, int) or not (MIN_EDAD <= edad <= MAX_EDAD):
        return {
            "estado": "error",
            "codigo_error": "EDAD_INVALIDA",
            "mensaje": (
                f"La edad debe ser un número entero entre {MIN_EDAD} y {MAX_EDAD} años "
                "para realizar la simulación orientativa."
            ),
        }

    if (
        isinstance(anos_aportes, bool)
        or not isinstance(anos_aportes, int)
        or not (MIN_ANOS_APORTES <= anos_aportes <= MAX_ANOS_APORTES)
    ):
        return {
            "estado": "error",
            "codigo_error": "ANOS_APORTES_INVALIDOS",
            "mensaje": (
                f"Los años de aportes deben ser un número entero entre {MIN_ANOS_APORTES} "
                f"y {MAX_ANOS_APORTES} para realizar la simulación orientativa."
            ),
        }

    if (
        isinstance(salario_referencia_usd, bool)
        or not isinstance(salario_referencia_usd, (int, float))
        or not math.isfinite(salario_referencia_usd)
    ):
        return {
            "estado": "error",
            "codigo_error": "SALARIO_REFERENCIA_INVALIDO",
            "mensaje": (
                "El salario de referencia en USD debe ser un valor numérico finito "
                "entre 100 y 50,000."
            ),
        }

    salario_val = float(salario_referencia_usd)
    if salario_val < MIN_SALARIO_REFERENCIA_USD or salario_val > MAX_SALARIO_REFERENCIA_USD:
        return {
            "estado": "error",
            "codigo_error": "SALARIO_REFERENCIA_INVALIDO",
            "mensaje": (
                "El salario de referencia en USD debe ubicarse entre 100 y 50,000 "
                "para ejecutar la simulación orientativa."
            ),
        }

    salario_redondeado = round(salario_val, 2)

    if edad >= EDAD_MINIMA_ORDINARIA and anos_aportes >= APORTES_MINIMOS_ORDINARIA:
        estado_elegibilidad = "Elegible"
        prestacion_aplicable = "Jubilación Ordinaria"
        tasa_reemplazo = min(
            85.0,
            round(60.0 + (anos_aportes - APORTES_MINIMOS_ORDINARIA) * 1.5, 2),
        )
        pension_estimada = round(salario_redondeado * (tasa_reemplazo / 100.0), 2)
        anos_faltantes_edad = 0
        anos_faltantes_aportes = 0
        detalle_elegibilidad = (
            "Cumple de manera orientativa los requisitos de edad mínima (65 años) y "
            "años de aportes (30 años o más) para Jubilación Ordinaria."
        )
    elif edad >= EDAD_MINIMA_AVANZADA and anos_aportes >= APORTES_MINIMOS_AVANZADA:
        estado_elegibilidad = "Elegible"
        prestacion_aplicable = "Pensión por Edad Avanzada"
        tasa_reemplazo = min(
            60.0,
            round(45.0 + (anos_aportes - APORTES_MINIMOS_AVANZADA) * 1.0, 2),
        )
        pension_estimada = round(salario_redondeado * (tasa_reemplazo / 100.0), 2)
        anos_faltantes_edad = 0
        anos_faltantes_aportes = 0
        detalle_elegibilidad = (
            "Cumple de manera orientativa los requisitos de Pensión por Edad Avanzada "
            "(70 años o más y al menos 10 años de aportes)."
        )
    elif edad < EDAD_MINIMA_ORDINARIA:
        estado_elegibilidad = "Edad insuficiente"
        prestacion_aplicable = "Jubilación Ordinaria"
        tasa_reemplazo = 0.0
        pension_estimada = 0.0
        anos_faltantes_edad = EDAD_MINIMA_ORDINARIA - edad
        anos_faltantes_aportes = max(0, APORTES_MINIMOS_ORDINARIA - anos_aportes)
        detalle_elegibilidad = (
            f"Aún no alcanza la edad mínima orientativa de {EDAD_MINIMA_ORDINARIA} años "
            f"para Jubilación Ordinaria (faltan {anos_faltantes_edad} año(s) de edad"
            + (
                f" y {anos_faltantes_aportes} año(s) de aportes)."
                if anos_faltantes_aportes > 0
                else ")."
            )
        )
    else:
        estado_elegibilidad = "Aportes insuficientes"
        if edad >= EDAD_MINIMA_AVANZADA:
            prestacion_aplicable = "Pensión por Edad Avanzada"
            anos_faltantes_aportes = APORTES_MINIMOS_AVANZADA - anos_aportes
            detalle_elegibilidad = (
                f"Alcanza la edad mínima de {EDAD_MINIMA_AVANZADA} años, pero registra "
                f"aportes insuficientes para Pensión por Edad Avanzada (faltan "
                f"{anos_faltantes_aportes} año(s) para alcanzar el mínimo de "
                f"{APORTES_MINIMOS_AVANZADA} años)."
            )
        else:
            prestacion_aplicable = "Jubilación Ordinaria"
            anos_faltantes_aportes = APORTES_MINIMOS_ORDINARIA - anos_aportes
            detalle_elegibilidad = (
                f"Alcanza la edad mínima de {EDAD_MINIMA_ORDINARIA} años, pero registra "
                f"aportes insuficientes para Jubilación Ordinaria (faltan "
                f"{anos_faltantes_aportes} año(s) para alcanzar el mínimo de "
                f"{APORTES_MINIMOS_ORDINARIA} años)."
            )
        tasa_reemplazo = 0.0
        pension_estimada = 0.0
        anos_faltantes_edad = 0

    return {
        "estado": "ok",
        "estado_elegibilidad": estado_elegibilidad,
        "prestacion_aplicable": prestacion_aplicable,
        "edad": edad,
        "anos_aportes": anos_aportes,
        "salario_referencia_usd": salario_redondeado,
        "tasa_reemplazo_porcentaje": tasa_reemplazo,
        "pension_mensual_estimada_usd": pension_estimada,
        "anos_faltantes_edad": anos_faltantes_edad,
        "anos_faltantes_aportes": anos_faltantes_aportes,
        "detalle_elegibilidad": detalle_elegibilidad,
        "aviso_orientativo": _AVISO_ORIENTATIVO,
        "simulado": True,
    }


def agendar_asesoria_previsional(
    tipo_prestacion: str,
    oficina: str,
    fecha: str,
    horario: str,
    referencia_ciudadano: str = "CIUDADANO-DEMO",
) -> dict[str, Any]:
    """Agenda una asesoría previsional simulada y devuelve un código TPEN-YYYYMMDD-XXXX.

    Rechaza activamente números reales de seguridad social, cuentas bancarias, correos
    electrónicos u otros datos personales sensibles en `referencia_ciudadano`.

    Args:
        tipo_prestacion: Prestación previsional en español. Valores canónicos exactos:
            "Jubilación Ordinaria", "Pensión por Edad Avanzada",
            "Pensión por Invalidez" o "Pensión por Sobrevivencia".
        oficina: Oficina previsional en español. Valores canónicos exactos:
            "Oficina Previsional Central", "Oficina Previsional Norte" o
            "Oficina Previsional Sur".
        fecha: Fecha de la asesoría en formato ISO YYYY-MM-DD (ventana disponible:
            "2026-12-01" a "2026-12-03").
        horario: Horario disponible en formato 24 horas HH:MM (por ejemplo, "09:00").
        referencia_ciudadano: Identificador sintético corto sin datos personales reales
            (por defecto "CIUDADANO-DEMO").

    Returns:
        Diccionario en español con la confirmación determinista `TPEN-YYYYMMDD-XXXX`
        o un error estructurado.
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

    prestacion_key = _resolver_prestacion(tipo_prestacion)
    if prestacion_key is None:
        return _error_prestacion_no_reconocida()

    oficina_canonica = _resolver_oficina(oficina)
    if oficina_canonica is None:
        return _error_oficina_no_valida()

    if not isinstance(fecha, str) or len(fecha.strip()) > MAX_INPUT_LEN:
        return {
            "estado": "error",
            "codigo_error": "FORMATO_FECHA_INVALIDO",
            "mensaje": (
                "El formato de la fecha no es válido. "
                "Utilice el formato YYYY-MM-DD (por ejemplo, 2026-12-01)."
            ),
        }
    fecha_limpia = fecha.strip()
    if not _FECHA_RE.match(fecha_limpia):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_FECHA_INVALIDO",
            "mensaje": (
                "El formato de la fecha no es válido. "
                "Utilice el formato YYYY-MM-DD (por ejemplo, 2026-12-01)."
            ),
        }
    try:
        datetime.date.fromisoformat(fecha_limpia)
    except ValueError:
        return {
            "estado": "error",
            "codigo_error": "FORMATO_FECHA_INVALIDO",
            "mensaje": (
                "La fecha indicada no existe en el calendario. "
                "Utilice una fecha válida en formato YYYY-MM-DD."
            ),
        }

    if not isinstance(horario, str) or len(horario.strip()) > MAX_INPUT_LEN:
        return {
            "estado": "error",
            "codigo_error": "FORMATO_HORARIO_INVALIDO",
            "mensaje": (
                "El formato del horario no es válido. "
                "Utilice el formato de 24 horas HH:MM (por ejemplo, 09:00)."
            ),
        }
    horario_limpio = horario.strip()
    if not _HORARIO_RE.match(horario_limpio):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_HORARIO_INVALIDO",
            "mensaje": (
                "El formato del horario no es válido. "
                "Utilice el formato de 24 horas HH:MM (por ejemplo, 09:00)."
            ),
        }

    agenda_oficina = AGENDA_ASESORIAS_PREVISIONALES[prestacion_key][oficina_canonica]
    horarios_fecha = agenda_oficina.get(fecha_limpia, ())
    if horario_limpio not in horarios_fecha:
        return {
            "estado": "error",
            "codigo_error": "HORARIO_NO_DISPONIBLE",
            "mensaje": (
                f"El horario {horario_limpio} del {fecha_limpia} no se encuentra "
                f"disponible para {PRESTACIONES_CATALOGO[prestacion_key]['nombre_oficial']} "
                f"en {oficina_canonica}. Seleccione uno de los turnos disponibles."
            ),
            "horarios_disponibles_en_oficina": _formatear_fechas_oficina(agenda_oficina),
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
                "Por seguridad, no ingrese datos personales, números de seguridad "
                "social, cuentas bancarias, correos electrónicos ni teléfonos reales. "
                "Utilice una referencia sintética como CIUDADANO-DEMO."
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

    ref_normalizada = ref_limpia.upper()
    clave_hash = (
        f"{prestacion_key}|{oficina_canonica}|{fecha_limpia}|{horario_limpio}|{ref_normalizada}"
    )
    sufijo = hashlib.sha256(clave_hash.encode("utf-8")).hexdigest()[:4].upper()
    codigo_confirmacion = f"TPEN-{fecha_limpia.replace('-', '')}-{sufijo}"

    return {
        "estado": "confirmado",
        "codigo_confirmacion": codigo_confirmacion,
        "codigo_prestacion": prestacion_key,
        "tipo_prestacion": PRESTACIONES_CATALOGO[prestacion_key]["nombre_oficial"],
        "oficina": oficina_canonica,
        "fecha": fecha_limpia,
        "horario": horario_limpio,
        "referencia_ciudadano": ref_normalizada,
        "indicaciones_presenciales": (
            f"Preséntese 15 minutos antes en {oficina_canonica} con su código de "
            f"confirmación {codigo_confirmacion} y la documentación requerida en sede. "
            "No envíe números de seguridad social, cuentas bancarias ni historias clínicas por chat."
        ),
        "aviso_orientativo": _AVISO_ORIENTATIVO,
        "simulado": True,
    }


def consultar_estado_expediente_pension(id_expediente: str) -> dict[str, Any]:
    """Consulta el estado de un expediente previsional sintético mediante su código PEN-XXXX.

    Args:
        id_expediente: Código identificador del expediente previsional en formato
            PEN-XXXX (por ejemplo, "PEN-1001", "PEN-1002", "PEN-1003" o "PEN-1004").

    Returns:
        Diccionario en español con el estado, oficina tramitadora y siguiente paso
        del expediente previsional, o un error estructurado.
    """
    if not isinstance(id_expediente, str):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_EXPEDIENTE_INVALIDO",
            "mensaje": (
                "El formato del identificador de expediente previsional no es válido. "
                "Utilice el formato PEN-XXXX (por ejemplo, PEN-1001)."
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
                "El formato del identificador de expediente previsional no es válido. "
                "Utilice el formato PEN-XXXX (por ejemplo, PEN-1001)."
            ),
        }

    registro = EXPEDIENTES_PENSION_SINTETICOS.get(limpio)
    if registro is None:
        return {
            "estado": "error",
            "codigo_error": "EXPEDIENTE_NO_ENCONTRADO",
            "mensaje": (
                f"No se encontró un expediente previsional registrado con el código {limpio}. "
                "Verifique el identificador e inténtelo nuevamente."
            ),
        }

    return {
        "estado": "ok",
        "id_expediente": limpio,
        "tipo_prestacion": registro["tipo_prestacion"],
        "estado_expediente": registro["estado_expediente"],
        "oficina_tramitadora": registro["oficina_tramitadora"],
        "fecha_inicio": registro["fecha_inicio"],
        "fecha_actualizacion": registro["fecha_actualizacion"],
        "siguiente_paso": registro["siguiente_paso"],
        "documentacion_pendiente": list(registro["documentacion_pendiente"]),
        "aviso_orientativo": _AVISO_ORIENTATIVO,
        "simulado": True,
    }
