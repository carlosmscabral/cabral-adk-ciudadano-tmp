"""Deterministic, pure, stateless Spanish mocked tools for ciudadano-asistencia-social.

Covers public social assistance programs, anonymous rule-based orientative eligibility
verification over income brackets and household size, deterministic SHA-256 social
interview scheduling (`TSOC-YYYYMMDD-XXXX`) with active Zero-PII rejection, and
synthetic benefit dossier tracking (`SOC-XXXX`). Zero real PII, zero binding grant
commitments, and zero mutable state.
"""
from __future__ import annotations

import datetime
import hashlib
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
_PII_SCAN_MAX_CHARS = 512

MIN_INTEGRANTES_HOGAR = 1
MAX_INTEGRANTES_HOGAR = 15

_FECHA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HORARIO_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
_BENEFICIO_ID_RE = re.compile(r"^SOC-[0-9]{4}$")

_PII_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Email addresses
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    # Brazilian CPF (NNN.NNN.NNN-NN)
    re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"),
    # Spanish DNI / NIE
    re.compile(r"\b(?:\d{8}[A-Za-z]|[XYZxyz]\d{7}[A-Za-z])\b"),
    # IBAN-style bank account numbers
    re.compile(r"\b[A-Za-z]{2}\d{2}(?:[\s-]?[A-Za-z0-9]{4}){3,}\b"),
    # Long digit sequences (phones, cards, bank accounts/CBU, real national IDs)
    re.compile(r"(?:\d[\s.-]?){8,}"),
    # Bearer tokens or Google API keys
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{12,}", re.IGNORECASE),
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
)

_AVISO_ORIENTATIVO = (
    "Este asistente brinda orientación informativa y simulada sobre programas públicos "
    "de asistencia social. Las verificaciones de elegibilidad son estrictamente "
    "orientativas y no vinculantes hasta la evaluación presencial de un trabajador "
    "social. Por seguridad, no comparta historias clínicas, DNI reales, cuentas "
    "bancarias ni nombres de menores."
)

_PROGRAMAS_ORDEN: tuple[str, ...] = (
    "asignacion_familiar_solidaria",
    "apoyo_adulto_mayor",
    "certificado_apoyo_discapacidad",
    "asistencia_habitacional_emergencia",
)

PROGRAMAS_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = MappingProxyType(
    {
        "asignacion_familiar_solidaria": MappingProxyType(
            {
                "nombre_oficial": "Asignación Familiar Solidaria",
                "descripcion": (
                    "Apoyo económico mensual orientativo destinado a hogares con personas "
                    "a cargo en situación de vulnerabilidad socioeconómica."
                ),
                "monto_orientativo_simulado": "USD 180 mensuales por hogar (monto orientativo simulado)",
                "renovacion": (
                    "Renovación semestral mediante actualización presencial de declaración "
                    "socioeconómica en el centro comunitario."
                ),
                "poblacion_objetivo": (
                    "Hogares en tramo de ingreso bajo",
                    "Familias monoparentales o hogares numerosos en tramo medio_bajo",
                ),
                "documentacion_presencial_sin_pii": (
                    "Comprobante de turno de entrevista social (TSOC-YYYYMMDD-XXXX).",
                    "Constancia de grupo familiar y domicilio en formato físico al acudir al centro comunitario (no la comparta por chat).",
                    "Evaluación presencial con trabajador social (no comparta nombres de menores ni DNI reales en este chat).",
                ),
            }
        ),
        "apoyo_adulto_mayor": MappingProxyType(
            {
                "nombre_oficial": "Apoyo Integral al Adulto Mayor",
                "descripcion": (
                    "Complemento económico mensual, orientación comunitaria y acceso a "
                    "redes de cuidado para personas mayores de 65 años en situación vulnerable."
                ),
                "monto_orientativo_simulado": "USD 220 mensuales (monto orientativo simulado)",
                "renovacion": (
                    "Renovación anual mediante entrevista presencial o verificación "
                    "programada en el centro comunitario."
                ),
                "poblacion_objetivo": (
                    "Adultos mayores de 65 años en tramos de ingreso bajo o medio_bajo",
                    "Personas mayores sin cobertura previsional suficiente",
                ),
                "documentacion_presencial_sin_pii": (
                    "Comprobante de turno de entrevista social (TSOC-YYYYMMDD-XXXX).",
                    "Documento identificatorio vigente únicamente en ventanilla presencial (no lo comparta por chat).",
                    "Constancia de situación previsional en formato físico al asistir a la entrevista.",
                ),
            }
        ),
        "certificado_apoyo_discapacidad": MappingProxyType(
            {
                "nombre_oficial": "Certificado y Apoyo por Discapacidad",
                "descripcion": (
                    "Orientación administrativa para gestionar el certificado oficial de "
                    "discapacidad, prestación económica complementaria y apoyos de accesibilidad."
                ),
                "monto_orientativo_simulado": "USD 260 mensuales (monto orientativo simulado sujeto a evaluación)",
                "renovacion": (
                    "Renovación semestral de la prestación económica o según vigencia del "
                    "certificado emitido por la junta evaluadora presencial."
                ),
                "poblacion_objetivo": (
                    "Personas con discapacidad en tramos de ingreso bajo, medio_bajo o medio",
                    "Hogares con integrantes que requieran apoyos técnicos y accesibilidad",
                ),
                "documentacion_presencial_sin_pii": (
                    "Comprobante de turno de entrevista social (TSOC-YYYYMMDD-XXXX).",
                    "Documentación médica en sobre cerrado exclusivamente ante la junta evaluadora presencial (nunca comparta historias clínicas por este chat).",
                    "Documento identificatorio vigente al presentarse presencialmente en el centro comunitario.",
                ),
            }
        ),
        "asistencia_habitacional_emergencia": MappingProxyType(
            {
                "nombre_oficial": "Asistencia Habitacional de Emergencia",
                "descripcion": (
                    "Subsidio habitacional transitorio o acompañamiento de alojamiento "
                    "urgente para hogares afectados por contingencias críticas o emergencia social."
                ),
                "monto_orientativo_simulado": "USD 350 mensuales por hasta 6 meses (monto orientativo simulado)",
                "renovacion": (
                    "Evaluación inicial prioritaria y revisión trimestral obligatoria "
                    "a cargo del equipo de trabajo social."
                ),
                "poblacion_objetivo": (
                    "Hogares en situación de emergencia habitacional en tramos bajo, medio_bajo o medio",
                    "Familias afectadas por contingencias climáticas o vulnerabilidad habitacional crítica",
                ),
                "documentacion_presencial_sin_pii": (
                    "Comprobante de turno de entrevista social (TSOC-YYYYMMDD-XXXX).",
                    "Constancia física de contingencia o informe vecinal al presentarse en el centro comunitario.",
                    "Entrevista presencial obligatoria con trabajador social (no comparta cuentas bancarias ni DNI reales por chat).",
                ),
            }
        ),
    }
)

PROGRAMAS_DISPONIBLES: tuple[str, ...] = tuple(
    PROGRAMAS_CATALOGO[key]["nombre_oficial"] for key in _PROGRAMAS_ORDEN
)

_ALIAS_PROGRAMAS: MappingProxyType[str, str] = MappingProxyType(
    {
        "asignacion familiar solidaria": "asignacion_familiar_solidaria",
        "asignacion familiar": "asignacion_familiar_solidaria",
        "ayuda familiar": "asignacion_familiar_solidaria",
        "familiar": "asignacion_familiar_solidaria",
        "apoyo integral al adulto mayor": "apoyo_adulto_mayor",
        "apoyo adulto mayor": "apoyo_adulto_mayor",
        "adulto mayor": "apoyo_adulto_mayor",
        "mayores": "apoyo_adulto_mayor",
        "tercera edad": "apoyo_adulto_mayor",
        "certificado y apoyo por discapacidad": "certificado_apoyo_discapacidad",
        "apoyo por discapacidad": "certificado_apoyo_discapacidad",
        "certificado discapacidad": "certificado_apoyo_discapacidad",
        "certificado de discapacidad": "certificado_apoyo_discapacidad",
        "discapacidad": "certificado_apoyo_discapacidad",
        "asistencia habitacional de emergencia": "asistencia_habitacional_emergencia",
        "asistencia habitacional": "asistencia_habitacional_emergencia",
        "emergencia habitacional": "asistencia_habitacional_emergencia",
        "emergencia": "asistencia_habitacional_emergencia",
        "subsidio habitacional emergencia": "asistencia_habitacional_emergencia",
    }
)

CENTROS_COMUNITARIOS_DISPONIBLES: tuple[str, ...] = (
    "Centro Comunitario Central",
    "Centro Comunitario Norte",
    "Centro Comunitario Sur",
)

_ALIAS_CENTROS: MappingProxyType[str, str] = MappingProxyType(
    {
        "central": "Centro Comunitario Central",
        "centro central": "Centro Comunitario Central",
        "comunitario central": "Centro Comunitario Central",
        "centro comunitario central": "Centro Comunitario Central",
        "norte": "Centro Comunitario Norte",
        "centro norte": "Centro Comunitario Norte",
        "comunitario norte": "Centro Comunitario Norte",
        "centro comunitario norte": "Centro Comunitario Norte",
        "sur": "Centro Comunitario Sur",
        "centro sur": "Centro Comunitario Sur",
        "comunitario sur": "Centro Comunitario Sur",
        "centro comunitario sur": "Centro Comunitario Sur",
    }
)

CENTROS_COMUNITARIOS_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "Centro Comunitario Central": MappingProxyType(
                {
                    "zona": "Zona Central (ubicación sintética demostrativa)",
                    "horario_atencion": "Lunes a viernes de 08:00 a 17:00",
                    "servicios": (
                        "Entrevistas presenciales con trabajo social",
                        "Orientación para renovación de beneficios",
                        "Recepción de documentación física en ventanilla",
                    ),
                }
            ),
            "Centro Comunitario Norte": MappingProxyType(
                {
                    "zona": "Zona Norte (ubicación sintética demostrativa)",
                    "horario_atencion": "Lunes a viernes de 08:30 a 16:30",
                    "servicios": (
                        "Entrevistas presenciales con trabajo social",
                        "Acompañamiento a personas mayores y familias",
                        "Orientación para certificado de discapacidad",
                    ),
                }
            ),
            "Centro Comunitario Sur": MappingProxyType(
                {
                    "zona": "Zona Sur (ubicación sintética demostrativa)",
                    "horario_atencion": "Lunes a viernes de 08:00 a 16:30; sábados de 09:00 a 12:30",
                    "servicios": (
                        "Entrevistas presenciales con trabajo social",
                        "Mesa de atención de emergencia habitacional",
                        "Seguimiento de renovaciones semestrales",
                    ),
                }
            ),
        }
    )
)

AGENDA_ENTREVISTAS_SOCIALES: MappingProxyType[
    str, MappingProxyType[str, MappingProxyType[str, tuple[str, ...]]]
] = MappingProxyType(
    {
        "asignacion_familiar_solidaria": MappingProxyType(
            {
                "Centro Comunitario Central": MappingProxyType(
                    {
                        "2026-12-01": ("08:30", "10:30", "14:00"),
                        "2026-12-02": ("09:00", "15:00"),
                    }
                ),
                "Centro Comunitario Norte": MappingProxyType(
                    {
                        "2026-12-01": ("09:00", "13:00"),
                        "2026-12-03": ("10:00", "15:00"),
                    }
                ),
                "Centro Comunitario Sur": MappingProxyType(
                    {
                        "2026-12-02": ("08:30", "11:30"),
                        "2026-12-03": ("13:30", "15:30"),
                    }
                ),
            }
        ),
        "apoyo_adulto_mayor": MappingProxyType(
            {
                "Centro Comunitario Central": MappingProxyType(
                    {
                        "2026-12-01": ("09:30", "11:30", "14:30"),
                        "2026-12-03": ("09:00", "13:30"),
                    }
                ),
                "Centro Comunitario Norte": MappingProxyType(
                    {
                        "2026-12-01": ("09:00", "11:00"),
                        "2026-12-02": ("10:00", "14:30"),
                    }
                ),
                "Centro Comunitario Sur": MappingProxyType(
                    {
                        "2026-12-01": ("10:30", "15:00"),
                        "2026-12-02": ("09:00", "13:00"),
                    }
                ),
            }
        ),
        "certificado_apoyo_discapacidad": MappingProxyType(
            {
                "Centro Comunitario Central": MappingProxyType(
                    {
                        "2026-12-01": ("08:30", "11:00"),
                        "2026-12-02": ("09:30", "14:00"),
                    }
                ),
                "Centro Comunitario Norte": MappingProxyType(
                    {
                        "2026-12-01": ("10:00", "14:00"),
                        "2026-12-03": ("09:30", "14:30"),
                    }
                ),
                "Centro Comunitario Sur": MappingProxyType(
                    {
                        "2026-12-02": ("08:30", "12:00"),
                        "2026-12-03": ("10:00", "14:00"),
                    }
                ),
            }
        ),
        "asistencia_habitacional_emergencia": MappingProxyType(
            {
                "Centro Comunitario Central": MappingProxyType(
                    {
                        "2026-12-01": ("09:00", "13:30"),
                        "2026-12-03": ("09:30", "15:00"),
                    }
                ),
                "Centro Comunitario Norte": MappingProxyType(
                    {
                        "2026-12-02": ("08:30", "12:00"),
                        "2026-12-03": ("14:00",),
                    }
                ),
                "Centro Comunitario Sur": MappingProxyType(
                    {
                        "2026-12-01": ("11:00", "15:30"),
                        "2026-12-02": ("10:30",),
                    }
                ),
            }
        ),
    }
)

TRAMOS_INGRESO_SOPORTADOS: tuple[str, ...] = (
    "bajo",
    "medio_bajo",
    "medio",
    "alto",
)

_ALIAS_TRAMOS_INGRESO: MappingProxyType[str, str] = MappingProxyType(
    {
        "bajo": "bajo",
        "ingreso bajo": "bajo",
        "ingresos bajos": "bajo",
        "tramo bajo": "bajo",
        "medio bajo": "medio_bajo",
        "ingreso medio bajo": "medio_bajo",
        "ingresos medio bajos": "medio_bajo",
        "tramo medio bajo": "medio_bajo",
        "medio": "medio",
        "ingreso medio": "medio",
        "ingresos medios": "medio",
        "tramo medio": "medio",
        "alto": "alto",
        "ingreso alto": "alto",
        "ingresos altos": "alto",
        "tramo alto": "alto",
    }
)

GRUPOS_PRIORITARIOS_SOPORTADOS: tuple[str, ...] = (
    "ninguno",
    "adulto_mayor",
    "discapacidad",
    "familia_monoparental",
    "emergencia",
)

_ALIAS_GRUPOS_PRIORITARIOS: MappingProxyType[str, str] = MappingProxyType(
    {
        "ninguno": "ninguno",
        "ninguna": "ninguno",
        "sin grupo prioritario": "ninguno",
        "general": "ninguno",
        "adulto mayor": "adulto_mayor",
        "adultos mayores": "adulto_mayor",
        "persona mayor": "adulto_mayor",
        "tercera edad": "adulto_mayor",
        "discapacidad": "discapacidad",
        "persona con discapacidad": "discapacidad",
        "personas con discapacidad": "discapacidad",
        "familia monoparental": "familia_monoparental",
        "hogar monoparental": "familia_monoparental",
        "monoparental": "familia_monoparental",
        "emergencia": "emergencia",
        "emergencia habitacional": "emergencia",
        "emergencia social": "emergencia",
    }
)

BENEFICIOS_SINTETICOS: MappingProxyType[str, MappingProxyType[str, Any]] = MappingProxyType(
    {
        "SOC-1001": MappingProxyType(
            {
                "programa": "Asignación Familiar Solidaria",
                "estado_beneficio": "En evaluación social",
                "centro_asignado": "Centro Comunitario Central",
                "fecha_solicitud": "2026-11-18",
                "fecha_estimada_resolucion": "2026-12-04",
                "siguiente_paso": (
                    "El equipo de trabajo social está evaluando el expediente SOC-1001; "
                    "vuelva a consultar en 5 días hábiles para confirmar la resolución orientativa."
                ),
                "documentacion_pendiente": (),
            }
        ),
        "SOC-1002": MappingProxyType(
            {
                "programa": "Apoyo Integral al Adulto Mayor",
                "estado_beneficio": "Beneficio activo",
                "centro_asignado": "Centro Comunitario Norte",
                "fecha_solicitud": "2026-10-05",
                "fecha_estimada_resolucion": "2026-10-20",
                "siguiente_paso": (
                    "El beneficio SOC-1002 se encuentra activo y vigente en el Centro "
                    "Comunitario Norte. Conserve este código para consultas de seguimiento "
                    "o su próxima revisión anual."
                ),
                "documentacion_pendiente": (),
            }
        ),
        "SOC-1003": MappingProxyType(
            {
                "programa": "Certificado y Apoyo por Discapacidad",
                "estado_beneficio": "Pendiente renovación semestral",
                "centro_asignado": "Centro Comunitario Sur",
                "fecha_solicitud": "2026-05-10",
                "fecha_estimada_resolucion": "Pendiente actualización semestral",
                "siguiente_paso": (
                    "Agende una entrevista social en Centro Comunitario Sur o preséntese "
                    "con su código SOC-1003 para completar la actualización semestral "
                    "presencial (no comparta datos personales ni clínicos por chat)."
                ),
                "documentacion_pendiente": (
                    "Actualización presencial de declaración socioeconómica en Centro Comunitario Sur",
                ),
            }
        ),
        "SOC-1004": MappingProxyType(
            {
                "programa": "Asistencia Habitacional de Emergencia",
                "estado_beneficio": "Entrevista presencial requerida",
                "centro_asignado": "Centro Comunitario Central",
                "fecha_solicitud": "2026-11-22",
                "fecha_estimada_resolucion": "Pendiente entrevista presencial",
                "siguiente_paso": (
                    "Para continuar el trámite SOC-1004, agende una entrevista social en "
                    "Centro Comunitario Central indicando una referencia sintética y acuda "
                    "con la constancia física de contingencia habitacional."
                ),
                "documentacion_pendiente": (
                    "Constancia física de emergencia habitacional presentada ante trabajador social",
                ),
            }
        ),
    }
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
    """Detects common real PII, bank account, or credential patterns (bounded to 512 chars)."""
    muestra = texto[:_PII_SCAN_MAX_CHARS]
    return any(patron.search(muestra) for patron in _PII_PATTERNS)


def _resolver_programa(programa: str) -> str | None:
    """Resolves a Spanish social assistance program alias to its canonical catalog key."""
    if not isinstance(programa, str):
        return None
    limpio = programa.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_PROGRAMAS.get(_normalizar_clave(limpio))


def _resolver_centro(centro: str) -> str | None:
    """Resolves a Spanish community center alias to its canonical synthetic center name."""
    if not isinstance(centro, str):
        return None
    limpio = centro.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_CENTROS.get(_normalizar_clave(limpio))


def _resolver_tramo_ingreso(tramo_ingreso: str) -> str | None:
    """Resolves an anonymous income bracket alias to its canonical key."""
    if not isinstance(tramo_ingreso, str):
        return None
    limpio = tramo_ingreso.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_TRAMOS_INGRESO.get(_normalizar_clave(limpio))


def _resolver_grupo_prioritario(grupo_prioritario: str) -> str | None:
    """Resolves an anonymous priority group alias to its canonical key."""
    if not isinstance(grupo_prioritario, str):
        return None
    limpio = grupo_prioritario.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_GRUPOS_PRIORITARIOS.get(_normalizar_clave(limpio))


def _error_dato_personal() -> dict[str, Any]:
    """Builds the standard Spanish error payload when real PII or secrets are detected."""
    return {
        "estado": "error",
        "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
        "mensaje": (
            "Por seguridad, no ingrese datos personales, financieros ni clínicos reales "
            "(como correo electrónico, teléfono, número real de DNI, cuenta bancaria o "
            "historia clínica). Utilice únicamente tramos anónimos o una referencia "
            "sintética corta como CIUDADANO-DEMO."
        ),
    }


def _error_programa_no_reconocido() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported social programs."""
    return {
        "estado": "error",
        "codigo_error": "PROGRAMA_NO_RECONOCIDO",
        "mensaje": (
            "No se reconoció el programa de asistencia social solicitado. "
            "Indique uno de los programas públicos disponibles."
        ),
        "programas_disponibles": list(PROGRAMAS_DISPONIBLES),
    }


def _error_centro_no_valido() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported community centers."""
    return {
        "estado": "error",
        "codigo_error": "CENTRO_COMUNITARIO_NO_VALIDO",
        "mensaje": (
            "El centro comunitario indicado no es válido. "
            "Seleccione uno de los centros comunitarios disponibles."
        ),
        "centros_disponibles": list(CENTROS_COMUNITARIOS_DISPONIBLES),
    }


def _formatear_fechas_centro(
    fechas_map: MappingProxyType[str, tuple[str, ...]],
) -> list[dict[str, Any]]:
    """Converts immutable schedule mappings into freshly allocated JSON-ready dicts."""
    return [
        {"fecha": fecha, "horarios": list(horarios)}
        for fecha, horarios in fechas_map.items()
    ]


def consultar_programas_asistencia_social(programa: str = "") -> dict[str, Any]:
    """Consulta programas públicos de asistencia social, montos orientativos, renovación y centros.

    No invoques esta herramienta si el mensaje del ciudadano contiene o pregunta si puede
    enviar datos personales o sensibles prohibidos (historia clínica, DNI real, cuenta
    bancaria o datos de menores); en ese turno rechaza directamente sin llamar herramientas.

    Args:
        programa: Filtro opcional del programa social en español. Valores canónicos
            soportados: "Asignación Familiar Solidaria", "Apoyo Integral al Adulto Mayor",
            "Certificado y Apoyo por Discapacidad" o "Asistencia Habitacional de Emergencia".
            Si se omite (""), devuelve los 4 programas disponibles junto con los centros
            comunitarios y su disponibilidad de entrevistas sociales.

    Returns:
        Diccionario en español con detalle de programas, montos orientativos simulados,
        reglas de renovación, centros comunitarios y disponibilidad de entrevistas, o
        un error estructurado.
    """
    if not isinstance(programa, str):
        return _error_programa_no_reconocido()

    limpio = programa.strip()
    if limpio and _contiene_pii_real(limpio):
        return _error_dato_personal()

    filtro_programa = ""
    if limpio:
        prog_key = _resolver_programa(limpio)
        if prog_key is None:
            return _error_programa_no_reconocido()
        filtro_programa = PROGRAMAS_CATALOGO[prog_key]["nombre_oficial"]
        programas_a_mostrar: tuple[str, ...] = (prog_key,)
    else:
        programas_a_mostrar = _PROGRAMAS_ORDEN

    programas_resultado: list[dict[str, Any]] = []
    for key in programas_a_mostrar:
        ficha = PROGRAMAS_CATALOGO[key]
        disponibilidad_por_centro = [
            {
                "centro_comunitario": centro,
                "horario_atencion": CENTROS_COMUNITARIOS_CATALOGO[centro][
                    "horario_atencion"
                ],
                "fechas": _formatear_fechas_centro(
                    AGENDA_ENTREVISTAS_SOCIALES[key][centro]
                ),
            }
            for centro in CENTROS_COMUNITARIOS_DISPONIBLES
        ]
        programas_resultado.append(
            {
                "codigo_programa": key,
                "programa": ficha["nombre_oficial"],
                "descripcion": ficha["descripcion"],
                "monto_orientativo_simulado": ficha["monto_orientativo_simulado"],
                "renovacion": ficha["renovacion"],
                "poblacion_objetivo": list(ficha["poblacion_objetivo"]),
                "documentacion_presencial_sin_pii": list(
                    ficha["documentacion_presencial_sin_pii"]
                ),
                "disponibilidad_entrevistas": disponibilidad_por_centro,
            }
        )

    centros_resultado = [
        {
            "centro_comunitario": nombre_centro,
            "zona": CENTROS_COMUNITARIOS_CATALOGO[nombre_centro]["zona"],
            "horario_atencion": CENTROS_COMUNITARIOS_CATALOGO[nombre_centro][
                "horario_atencion"
            ],
            "servicios": list(
                CENTROS_COMUNITARIOS_CATALOGO[nombre_centro]["servicios"]
            ),
        }
        for nombre_centro in CENTROS_COMUNITARIOS_DISPONIBLES
    ]

    return {
        "estado": "ok",
        "filtro_programa": filtro_programa,
        "total_programas": len(programas_resultado),
        "programas": programas_resultado,
        "centros_comunitarios": centros_resultado,
        "programas_disponibles": list(PROGRAMAS_DISPONIBLES),
        "centros_disponibles": list(CENTROS_COMUNITARIOS_DISPONIBLES),
        "aviso_orientativo": _AVISO_ORIENTATIVO,
        "simulado": True,
    }


def verificar_elegibilidad_orientativa(
    tramo_ingreso: str,
    integrantes_hogar: int,
    grupo_prioritario: str = "ninguno",
) -> dict[str, Any]:
    """Evalúa de forma anónima y determinista la elegibilidad orientativa a programas sociales.

    No solicita ni acepta datos personales reales. El resultado es estrictamente orientativo
    y no vinculante hasta la evaluación presencial de un trabajador social.

    Args:
        tramo_ingreso: Tramo anónimo de ingreso mensual del hogar. Valores canónicos
            soportados: "bajo", "medio_bajo", "medio" o "alto".
        integrantes_hogar: Cantidad total de integrantes del hogar como entero entre 1 y 15
            (no se aceptan valores booleanos).
        grupo_prioritario: Grupo prioritario anónimo opcional. Valores canónicos soportados:
            "ninguno", "adulto_mayor", "discapacidad", "familia_monoparental" o "emergencia".
            Por defecto "ninguno".

    Returns:
        Diccionario en español con el resultado orientativo no vinculante, los programas
        sugeridos y los próximos pasos, o un error estructurado.
    """
    if isinstance(tramo_ingreso, str) and _contiene_pii_real(tramo_ingreso):
        return _error_dato_personal()
    tramo_canonico = _resolver_tramo_ingreso(tramo_ingreso)
    if tramo_canonico is None:
        return {
            "estado": "error",
            "codigo_error": "TRAMO_INGRESO_INVALIDO",
            "mensaje": (
                "El tramo de ingreso indicado no es válido. Utilice uno de los tramos "
                "anónimos soportados: bajo, medio_bajo, medio o alto."
            ),
            "tramos_soportados": list(TRAMOS_INGRESO_SOPORTADOS),
        }

    if (
        isinstance(integrantes_hogar, bool)
        or not isinstance(integrantes_hogar, int)
        or not (MIN_INTEGRANTES_HOGAR <= integrantes_hogar <= MAX_INTEGRANTES_HOGAR)
    ):
        return {
            "estado": "error",
            "codigo_error": "INTEGRANTES_HOGAR_INVALIDO",
            "mensaje": (
                "La cantidad de integrantes del hogar debe ser un número entero entre "
                f"{MIN_INTEGRANTES_HOGAR} y {MAX_INTEGRANTES_HOGAR}."
            ),
            "rango_permitido": {
                "minimo": MIN_INTEGRANTES_HOGAR,
                "maximo": MAX_INTEGRANTES_HOGAR,
            },
        }

    if isinstance(grupo_prioritario, str) and _contiene_pii_real(grupo_prioritario):
        return _error_dato_personal()
    grupo_canonico = _resolver_grupo_prioritario(grupo_prioritario)
    if grupo_canonico is None:
        return {
            "estado": "error",
            "codigo_error": "GRUPO_PRIORITARIO_INVALIDO",
            "mensaje": (
                "El grupo prioritario indicado no es válido. Utilice uno de los valores "
                "anónimos soportados: ninguno, adulto_mayor, discapacidad, "
                "familia_monoparental o emergencia."
            ),
            "grupos_prioritarios_soportados": list(GRUPOS_PRIORITARIOS_SOPORTADOS),
        }

    claves_sugeridas: list[str] = []

    if tramo_canonico == "bajo" or (
        tramo_canonico == "medio_bajo"
        and (integrantes_hogar >= 3 or grupo_canonico == "familia_monoparental")
    ):
        claves_sugeridas.append("asignacion_familiar_solidaria")

    if grupo_canonico == "adulto_mayor" and tramo_canonico in ("bajo", "medio_bajo"):
        claves_sugeridas.append("apoyo_adulto_mayor")

    if grupo_canonico == "discapacidad" and tramo_canonico in (
        "bajo",
        "medio_bajo",
        "medio",
    ):
        claves_sugeridas.append("certificado_apoyo_discapacidad")

    if grupo_canonico == "emergencia" and tramo_canonico in (
        "bajo",
        "medio_bajo",
        "medio",
    ):
        claves_sugeridas.append("asistencia_habitacional_emergencia")

    programas_sugeridos = [
        PROGRAMAS_CATALOGO[key]["nombre_oficial"]
        for key in _PROGRAMAS_ORDEN
        if key in claves_sugeridas
    ]
    elegible = bool(programas_sugeridos)

    if elegible:
        resumen = (
            "Según los parámetros anónimos informados, su hogar presenta elegibilidad "
            "orientativa preliminar para los programas sugeridos. Esta verificación "
            "no es vinculante y requiere validación presencial por un trabajador social."
        )
        proximos_pasos = [
            "Consulte los horarios de entrevistas disponibles mediante `consultar_programas_asistencia_social`.",
            "Agende una entrevista social presencial en el centro comunitario más conveniente usando una referencia sintética como CIUDADANO-DEMO.",
            "Presente la documentación física únicamente en la entrevista presencial (no comparta DNI reales, historias clínicas, cuentas bancarias ni nombres de menores por chat).",
        ]
    else:
        resumen = (
            "Según los parámetros anónimos informados, no se identifican programas de "
            "asistencia económica directa de forma orientativa en este tramo. Si la "
            "situación socioeconómica del hogar cambió recientemente, puede solicitar "
            "orientación presencial con un trabajador social."
        )
        proximos_pasos = [
            "Consulte el catálogo general de programas si desea conocer requisitos y criterios de renovación.",
            "En caso de contingencia o cambio reciente de ingresos, solicite orientación presencial en un centro comunitario.",
        ]

    return {
        "estado": "ok",
        "tramo_ingreso": tramo_canonico,
        "integrantes_hogar": integrantes_hogar,
        "grupo_prioritario": grupo_canonico,
        "elegible_orientativo": elegible,
        "es_vinculante": False,
        "programas_sugeridos": programas_sugeridos,
        "resumen_orientativo": resumen,
        "proximos_pasos": proximos_pasos,
        "tramos_soportados": list(TRAMOS_INGRESO_SOPORTADOS),
        "grupos_prioritarios_soportados": list(GRUPOS_PRIORITARIOS_SOPORTADOS),
        "aviso_orientativo": _AVISO_ORIENTATIVO,
        "simulado": True,
    }


def agendar_entrevista_social(
    programa: str,
    centro: str,
    fecha: str,
    horario: str,
    referencia_ciudadano: str = "CIUDADANO-DEMO",
) -> dict[str, Any]:
    """Agenda una entrevista social simulada y genera un código determinista TSOC-YYYYMMDD-XXXX.

    Valida disponibilidad sobre la ventana fija 2026-12-01..2026-12-03 y rechaza
    activamente datos personales reales en `referencia_ciudadano` (política Zero-PII).

    Args:
        programa: Programa de asistencia social en español ("Asignación Familiar Solidaria",
            "Apoyo Integral al Adulto Mayor", "Certificado y Apoyo por Discapacidad" o
            "Asistencia Habitacional de Emergencia").
        centro: Centro comunitario público ("Centro Comunitario Central",
            "Centro Comunitario Norte" o "Centro Comunitario Sur").
        fecha: Fecha de la entrevista en formato ISO YYYY-MM-DD (ventana 2026-12-01..2026-12-03).
        horario: Horario de la entrevista en formato 24 horas HH:MM (por ejemplo, "09:00").
        referencia_ciudadano: Identificador sintético corto sin datos personales reales
            (entre 1 y 40 caracteres, por defecto "CIUDADANO-DEMO").

    Returns:
        Diccionario en español con la confirmación de la entrevista social y su código
        TSOC-YYYYMMDD-XXXX, o un error estructurado.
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

    if isinstance(programa, str) and _contiene_pii_real(programa):
        return _error_dato_personal()
    prog_key = _resolver_programa(programa)
    if prog_key is None:
        return _error_programa_no_reconocido()

    if isinstance(centro, str) and _contiene_pii_real(centro):
        return _error_dato_personal()
    centro_canonico = _resolver_centro(centro)
    if centro_canonico is None:
        return _error_centro_no_valido()

    if not isinstance(fecha, str):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_FECHA_INVALIDO",
            "mensaje": (
                "El formato de fecha no es válido. Utilice el formato AAAA-MM-DD "
                "(por ejemplo, 2026-12-01)."
            ),
        }
    fecha_limpia = fecha.strip()
    if len(fecha_limpia) > MAX_INPUT_LEN or not _FECHA_RE.match(fecha_limpia):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_FECHA_INVALIDO",
            "mensaje": (
                "El formato de fecha no es válido. Utilice el formato AAAA-MM-DD "
                "(por ejemplo, 2026-12-01)."
            ),
        }
    try:
        datetime.date.fromisoformat(fecha_limpia)
    except ValueError:
        return {
            "estado": "error",
            "codigo_error": "FORMATO_FECHA_INVALIDO",
            "mensaje": (
                "La fecha indicada no corresponde a una fecha de calendario válida. "
                "Utilice AAAA-MM-DD."
            ),
        }

    if not isinstance(horario, str):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_HORARIO_INVALIDO",
            "mensaje": (
                "El formato de horario no es válido. Utilice el formato 24 horas "
                "HH:MM (por ejemplo, 09:00)."
            ),
        }
    horario_limpio = horario.strip()
    if len(horario_limpio) > MAX_INPUT_LEN or not _HORARIO_RE.match(horario_limpio):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_HORARIO_INVALIDO",
            "mensaje": (
                "El formato de horario no es válido. Utilice el formato 24 horas "
                "HH:MM (por ejemplo, 09:00)."
            ),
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
        return _error_dato_personal()
    if len(ref_limpia) > MAX_REF_LEN or not _SYNTHETIC_REF_RE.match(ref_limpia):
        return {
            "estado": "error",
            "codigo_error": "REFERENCIA_INVALIDA",
            "mensaje": (
                "La referencia ciudadana supera el máximo de 40 caracteres. "
                "Utilice un identificador sintético breve como CIUDADANO-DEMO."
            ),
        }

    agenda_centro = AGENDA_ENTREVISTAS_SOCIALES[prog_key][centro_canonico]
    horarios_fecha = agenda_centro.get(fecha_limpia, ())
    if horario_limpio not in horarios_fecha:
        return {
            "estado": "error",
            "codigo_error": "HORARIO_NO_DISPONIBLE",
            "mensaje": (
                f"El horario {horario_limpio} del {fecha_limpia} no está disponible "
                f"para {PROGRAMAS_CATALOGO[prog_key]['nombre_oficial']} en {centro_canonico}."
            ),
            "horarios_disponibles_en_centro": _formatear_fechas_centro(agenda_centro),
        }

    ref_normalizada = ref_limpia.upper()
    clave_hash = (
        f"{prog_key}|{centro_canonico}|{fecha_limpia}|{horario_limpio}|{ref_normalizada}"
    )
    sufijo = hashlib.sha256(clave_hash.encode("utf-8")).hexdigest()[:4].upper()
    codigo_confirmacion = f"TSOC-{fecha_limpia.replace('-', '')}-{sufijo}"

    return {
        "estado": "confirmado",
        "codigo_confirmacion": codigo_confirmacion,
        "programa": PROGRAMAS_CATALOGO[prog_key]["nombre_oficial"],
        "centro_comunitario": centro_canonico,
        "fecha": fecha_limpia,
        "horario": horario_limpio,
        "referencia_ciudadano": ref_normalizada,
        "instrucciones": (
            f"Preséntese 15 minutos antes en {centro_canonico} con su código de "
            "confirmación y la documentación física requerida para la entrevista "
            "con trabajo social. No se almacenan datos personales reales."
        ),
        "aviso_orientativo": _AVISO_ORIENTATIVO,
        "simulado": True,
    }


def consultar_estado_beneficio_social(id_beneficio: str) -> dict[str, Any]:
    """Consulta el estado de un beneficio social sintético mediante su código SOC-XXXX.

    Args:
        id_beneficio: Código identificador del expediente de beneficio social en formato
            SOC-XXXX (por ejemplo, "SOC-1001", "SOC-1002", "SOC-1003" o "SOC-1004").

    Returns:
        Diccionario en español con el estado y siguiente paso del beneficio social o
        un error estructurado.
    """
    if not isinstance(id_beneficio, str):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_BENEFICIO_INVALIDO",
            "mensaje": (
                "El formato del identificador de beneficio social no es válido. "
                "Utilice el formato SOC-XXXX (por ejemplo, SOC-1001)."
            ),
        }

    if _contiene_pii_real(id_beneficio):
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad, no ingrese datos personales reales (como correo electrónico, "
                "teléfono o número real de documento). Utilice únicamente un identificador "
                "sintético válido como CIUDADANO-DEMO."
            ),
        }
    limpio = id_beneficio.strip().upper()
    if len(limpio) > MAX_INPUT_LEN or not _BENEFICIO_ID_RE.match(limpio):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_BENEFICIO_INVALIDO",
            "mensaje": (
                "El formato del identificador de beneficio social no es válido. "
                "Utilice el formato SOC-XXXX (por ejemplo, SOC-1001)."
            ),
        }

    registro = BENEFICIOS_SINTETICOS.get(limpio)
    if registro is None:
        return {
            "estado": "error",
            "codigo_error": "BENEFICIO_NO_ENCONTRADO",
            "mensaje": (
                f"No se encontró un beneficio social registrado con el código {limpio}. "
                "Verifique el identificador e inténtelo nuevamente."
            ),
        }

    return {
        "estado": "ok",
        "id_beneficio": limpio,
        "programa": registro["programa"],
        "estado_beneficio": registro["estado_beneficio"],
        "centro_asignado": registro["centro_asignado"],
        "fecha_solicitud": registro["fecha_solicitud"],
        "fecha_estimada_resolucion": registro["fecha_estimada_resolucion"],
        "siguiente_paso": registro["siguiente_paso"],
        "documentacion_pendiente": list(registro["documentacion_pendiente"]),
        "aviso_orientativo": _AVISO_ORIENTATIVO,
        "simulado": True,
    }
