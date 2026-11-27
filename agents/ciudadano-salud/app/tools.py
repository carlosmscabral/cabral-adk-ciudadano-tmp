"""Deterministic, pure, stateless Spanish mocked tools for ciudadano-salud.

Covers public health clinics & medical specialties, public vaccination campaigns,
deterministic SHA-256 medical appointment booking (`TSAL-YYYYMMDD-XXXX`) with
active Zero-PII rejection, and synthetic specialist referral lookup (`SAL-XXXX`).
Zero real PII, zero clinical diagnoses/prescriptions, and zero mutable state.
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

_FECHA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HORARIO_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
_DERIVACION_ID_RE = re.compile(r"^SAL-[0-9]{4}$")

_PII_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Email addresses
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    # Brazilian CPF (NNN.NNN.NNN-NN)
    re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"),
    # Spanish DNI / NIE
    re.compile(r"\b(?:\d{8}[A-Za-z]|[XYZxyz]\d{7}[A-Za-z])\b"),
    # Long digit sequences (phones, cards, real national/health IDs)
    re.compile(r"(?:\d[\s.-]?){8,}"),
    # Bearer tokens or Google API keys
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{12,}", re.IGNORECASE),
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
)

_AVISO_EMERGENCIAS = (
    "Este asistente es exclusivamente informativo y administrativo: no emite "
    "diagnósticos médicos, recetas ni triaje clínico. Ante una emergencia médica, "
    "llame de inmediato al 911 o al 107 o acuda a la guardia más cercana."
)

_ESPECIALIDADES_ORDEN: tuple[str, ...] = (
    "medicina_general",
    "pediatria",
    "odontologia",
    "cardiologia",
)

ESPECIALIDADES_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = MappingProxyType(
    {
        "medicina_general": MappingProxyType(
            {
                "nombre_oficial": "Medicina General",
                "descripcion": (
                    "Atención clínica primaria, controles preventivos periódicos y "
                    "orientación para derivaciones a especialidades."
                ),
                "requiere_derivacion": False,
                "duracion_consulta_minutos": 20,
                "requisitos_ingreso": (
                    "Comprobante de turno confirmado (TSAL-YYYYMMDD-XXXX) o referencia sintética demostrativa.",
                    "Documento identificatorio vigente al presentarse presencialmente en admisión (no lo comparta por chat).",
                    "Llegar 15 minutos antes del horario asignado.",
                ),
            }
        ),
        "pediatria": MappingProxyType(
            {
                "nombre_oficial": "Pediatría",
                "descripcion": (
                    "Control de niño sano, seguimiento de calendario de vacunación "
                    "infantil y consultas generales para menores."
                ),
                "requiere_derivacion": False,
                "duracion_consulta_minutos": 25,
                "requisitos_ingreso": (
                    "Comprobante de turno confirmado (TSAL-YYYYMMDD-XXXX).",
                    "Asistencia acompañada por persona adulta responsable.",
                    "Libreta sanitaria infantil en formato físico al acudir al centro.",
                ),
            }
        ),
        "odontologia": MappingProxyType(
            {
                "nombre_oficial": "Odontología",
                "descripcion": (
                    "Prevención bucodental, controles periódicos y atención "
                    "odontológica básica pública."
                ),
                "requiere_derivacion": False,
                "duracion_consulta_minutos": 30,
                "requisitos_ingreso": (
                    "Comprobante de turno confirmado (TSAL-YYYYMMDD-XXXX).",
                    "Documento identificatorio vigente al presentarse en recepción.",
                    "Estudios odontológicos previos en formato físico si se poseen.",
                ),
            }
        ),
        "cardiologia": MappingProxyType(
            {
                "nombre_oficial": "Cardiología",
                "descripcion": (
                    "Evaluación cardiovascular programada, control preventivo "
                    "y seguimiento de derivaciones de atención primaria."
                ),
                "requiere_derivacion": True,
                "duracion_consulta_minutos": 30,
                "requisitos_ingreso": (
                    "Comprobante de turno confirmado (TSAL-YYYYMMDD-XXXX).",
                    "Orden de derivación médica (por ejemplo, código SAL-XXXX) cuando corresponda.",
                    "Estudios cardiológicos previos en formato físico al acudir al consultorio.",
                ),
            }
        ),
    }
)

_ALIAS_ESPECIALIDADES: MappingProxyType[str, str] = MappingProxyType(
    {
        "medicina general": "medicina_general",
        "clinica medica": "medicina_general",
        "medico general": "medicina_general",
        "medico clinico": "medicina_general",
        "medicina familiar": "medicina_general",
        "general": "medicina_general",
        "pediatria": "pediatria",
        "pediatra": "pediatria",
        "salud infantil": "pediatria",
        "odontologia": "odontologia",
        "odontologo": "odontologia",
        "dentista": "odontologia",
        "dental": "odontologia",
        "salud bucal": "odontologia",
        "cardiologia": "cardiologia",
        "cardiologo": "cardiologia",
        "cardiovascular": "cardiologia",
        "corazon": "cardiologia",
    }
)

CENTROS_SALUD_DISPONIBLES: tuple[str, ...] = (
    "Centro de Salud Central",
    "Clínica Municipal Norte",
    "Hospital Vecinal Sur",
)

_ALIAS_CENTROS: MappingProxyType[str, str] = MappingProxyType(
    {
        "central": "Centro de Salud Central",
        "centro central": "Centro de Salud Central",
        "centro de salud central": "Centro de Salud Central",
        "salud central": "Centro de Salud Central",
        "norte": "Clínica Municipal Norte",
        "clinica norte": "Clínica Municipal Norte",
        "clinica municipal norte": "Clínica Municipal Norte",
        "municipal norte": "Clínica Municipal Norte",
        "sur": "Hospital Vecinal Sur",
        "hospital sur": "Hospital Vecinal Sur",
        "hospital vecinal sur": "Hospital Vecinal Sur",
        "vecinal sur": "Hospital Vecinal Sur",
    }
)

CENTROS_SALUD_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = MappingProxyType(
    {
        "Centro de Salud Central": MappingProxyType(
            {
                "zona": "Zona Central (ubicación sintética demostrativa)",
                "horario_atencion": "Lunes a viernes de 08:00 a 18:00; sábados de 08:30 a 12:30",
                "vacunatorio_sin_turno": True,
                "especialidades": _ESPECIALIDADES_ORDEN,
                "requisitos_admision": (
                    "Código de turno confirmado (TSAL-YYYYMMDD-XXXX) o referencia sintética.",
                    "Presentación presencial 15 minutos antes del turno en ventanilla de admisión.",
                    "No comparta datos personales ni historias clínicas reales por este chat.",
                ),
            }
        ),
        "Clínica Municipal Norte": MappingProxyType(
            {
                "zona": "Zona Norte (ubicación sintética demostrativa)",
                "horario_atencion": "Lunes a viernes de 08:00 a 17:00",
                "vacunatorio_sin_turno": True,
                "especialidades": _ESPECIALIDADES_ORDEN,
                "requisitos_admision": (
                    "Código de turno confirmado (TSAL-YYYYMMDD-XXXX) o referencia sintética.",
                    "Presentación presencial 15 minutos antes del turno en mesa de entradas.",
                    "No comparta datos personales ni historias clínicas reales por este chat.",
                ),
            }
        ),
        "Hospital Vecinal Sur": MappingProxyType(
            {
                "zona": "Zona Sur (ubicación sintética demostrativa)",
                "horario_atencion": "Lunes a viernes de 07:30 a 19:00; admisión sábados de 08:00 a 13:00",
                "vacunatorio_sin_turno": True,
                "especialidades": _ESPECIALIDADES_ORDEN,
                "requisitos_admision": (
                    "Código de turno confirmado (TSAL-YYYYMMDD-XXXX) o código de derivación SAL-XXXX.",
                    "Presentación presencial 15 minutos antes del turno en admisión general.",
                    "No comparta datos personales ni historias clínicas reales por este chat.",
                ),
            }
        ),
    }
)

AGENDA_TURNOS_SALUD: MappingProxyType[
    str, MappingProxyType[str, MappingProxyType[str, tuple[str, ...]]]
] = MappingProxyType(
    {
        "medicina_general": MappingProxyType(
            {
                "Centro de Salud Central": MappingProxyType(
                    {
                        "2026-12-01": ("08:30", "10:30", "14:00"),
                        "2026-12-02": ("09:00", "15:00"),
                    }
                ),
                "Clínica Municipal Norte": MappingProxyType(
                    {
                        "2026-12-01": ("09:00", "13:00"),
                        "2026-12-03": ("10:00", "15:30"),
                    }
                ),
                "Hospital Vecinal Sur": MappingProxyType(
                    {
                        "2026-12-02": ("08:00", "11:30"),
                        "2026-12-03": ("13:30", "16:00"),
                    }
                ),
            }
        ),
        "pediatria": MappingProxyType(
            {
                "Centro de Salud Central": MappingProxyType(
                    {
                        "2026-12-01": ("09:30", "11:30", "15:00"),
                        "2026-12-03": ("09:00", "14:00"),
                    }
                ),
                "Clínica Municipal Norte": MappingProxyType(
                    {
                        "2026-12-01": ("09:00", "11:00"),
                        "2026-12-02": ("10:00", "14:30"),
                    }
                ),
                "Hospital Vecinal Sur": MappingProxyType(
                    {
                        "2026-12-01": ("10:30", "16:00"),
                        "2026-12-02": ("09:00", "13:30"),
                    }
                ),
            }
        ),
        "odontologia": MappingProxyType(
            {
                "Centro de Salud Central": MappingProxyType(
                    {
                        "2026-12-01": ("08:30", "11:00"),
                        "2026-12-02": ("09:30", "14:30"),
                    }
                ),
                "Clínica Municipal Norte": MappingProxyType(
                    {
                        "2026-12-01": ("10:00", "14:00"),
                        "2026-12-03": ("09:30", "15:00"),
                    }
                ),
                "Hospital Vecinal Sur": MappingProxyType(
                    {
                        "2026-12-02": ("08:30", "12:00"),
                        "2026-12-03": ("10:00", "14:30"),
                    }
                ),
            }
        ),
        "cardiologia": MappingProxyType(
            {
                "Centro de Salud Central": MappingProxyType(
                    {
                        "2026-12-01": ("09:00", "13:30"),
                        "2026-12-03": ("09:30", "15:00"),
                    }
                ),
                "Clínica Municipal Norte": MappingProxyType(
                    {
                        "2026-12-02": ("08:30", "12:00"),
                        "2026-12-03": ("14:00",),
                    }
                ),
                "Hospital Vecinal Sur": MappingProxyType(
                    {
                        "2026-12-01": ("11:00", "15:30"),
                        "2026-12-02": ("10:30",),
                    }
                ),
            }
        ),
    }
)

_CAMPANAS_ORDEN: tuple[str, ...] = (
    "influenza_estacional",
    "tetanos_difteria",
    "vacunacion_infantil",
    "covid_19_refuerzo",
)

CAMPANAS_VACUNACION_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "influenza_estacional": MappingProxyType(
                {
                    "nombre": "Influenza Estacional",
                    "grupos_objetivo": (
                        "Adultos mayores (65+)",
                        "Personas gestantes",
                        "Personal de salud",
                        "Niños de 6 meses a 5 años",
                        "Población general",
                    ),
                    "claves_busqueda": (
                        "adultos mayores",
                        "personas gestantes",
                        "personal de salud",
                        "ninos",
                        "poblacion general",
                        "influenza estacional",
                    ),
                    "fecha_inicio": "2026-10-01",
                    "fecha_fin": "2026-12-20",
                    "modalidad": "Demanda espontánea gratuita (sin turno previo)",
                    "horario_vacunatorio": "Lunes a viernes de 08:30 a 16:00",
                    "puntos_atencion": CENTROS_SALUD_DISPONIBLES,
                    "indicaciones_no_pii": (
                        "Presentar carnet de vacunación físico en sede si se dispone de él.",
                        "Aplicación gratuita en cualquier centro público habilitado.",
                    ),
                }
            ),
            "tetanos_difteria": MappingProxyType(
                {
                    "nombre": "Tétanos y Difteria",
                    "grupos_objetivo": (
                        "Adolescentes y adultos (refuerzo cada 10 años)",
                        "Personas gestantes",
                        "Población general",
                    ),
                    "claves_busqueda": (
                        "adultos",
                        "adolescentes",
                        "personas gestantes",
                        "poblacion general",
                        "tetanos y difteria",
                    ),
                    "fecha_inicio": "2026-01-01",
                    "fecha_fin": "2026-12-31",
                    "modalidad": "Campaña permanente gratuita sin turno previo",
                    "horario_vacunatorio": "Lunes a viernes de 08:30 a 16:00",
                    "puntos_atencion": CENTROS_SALUD_DISPONIBLES,
                    "indicaciones_no_pii": (
                        "Llevar carnet de vacunación anterior en formato físico si se posee.",
                        "No se solicitan datos personales reales por este asistente.",
                    ),
                }
            ),
            "vacunacion_infantil": MappingProxyType(
                {
                    "nombre": "Vacunación Infantil",
                    "grupos_objetivo": (
                        "Recién nacidos y niños de 0 a 11 años",
                        "Ingreso escolar inicial y primario",
                    ),
                    "claves_busqueda": (
                        "ninos",
                        "infantil",
                        "vacunacion infantil",
                    ),
                    "fecha_inicio": "2026-01-01",
                    "fecha_fin": "2026-12-31",
                    "modalidad": "Calendario público gratuito sin turno previo",
                    "horario_vacunatorio": "Lunes a viernes de 08:30 a 16:00; sábados de 09:00 a 12:00 en Centro de Salud Central",
                    "puntos_atencion": CENTROS_SALUD_DISPONIBLES,
                    "indicaciones_no_pii": (
                        "Presentar libreta sanitaria infantil en formato físico al acudir al vacunatorio.",
                        "Asistencia acompañada por persona adulta responsable.",
                    ),
                }
            ),
            "covid_19_refuerzo": MappingProxyType(
                {
                    "nombre": "COVID-19 Refuerzo",
                    "grupos_objetivo": (
                        "Adultos mayores (65+)",
                        "Personas gestantes",
                        "Personal de salud",
                        "Adultos",
                        "Población general",
                    ),
                    "claves_busqueda": (
                        "adultos mayores",
                        "adultos",
                        "personas gestantes",
                        "personal de salud",
                        "poblacion general",
                        "covid 19 refuerzo",
                    ),
                    "fecha_inicio": "2026-11-01",
                    "fecha_fin": "2026-12-31",
                    "modalidad": "Demanda espontánea gratuita en vacunatorios municipales",
                    "horario_vacunatorio": "Lunes a viernes de 08:30 a 16:00",
                    "puntos_atencion": CENTROS_SALUD_DISPONIBLES,
                    "indicaciones_no_pii": (
                        "Llevar constancia previa en formato físico si se dispone de ella.",
                        "Se sugiere permanencia preventiva de 15 minutos en sala post-aplicación.",
                    ),
                }
            ),
        }
    )
)

_GRUPOS_VACUNACION_SOPORTADOS: tuple[str, ...] = (
    "Adultos mayores",
    "Adultos",
    "Adolescentes",
    "Niños / Infantil",
    "Personas gestantes",
    "Personal de salud",
    "Población general",
)

_ALIAS_GRUPOS_VACUNACION: MappingProxyType[str, str] = MappingProxyType(
    {
        "adulto mayor": "adultos mayores",
        "adultos mayores": "adultos mayores",
        "mayores": "adultos mayores",
        "tercera edad": "adultos mayores",
        "65": "adultos mayores",
        "adulto": "adultos",
        "adultos": "adultos",
        "adolescente": "adolescentes",
        "adolescentes": "adolescentes",
        "nino": "ninos",
        "ninos": "ninos",
        "nina": "ninos",
        "ninas": "ninos",
        "infantil": "infantil",
        "menores": "ninos",
        "bebes": "ninos",
        "escolar": "ninos",
        "gestante": "personas gestantes",
        "gestantes": "personas gestantes",
        "personas gestantes": "personas gestantes",
        "embarazada": "personas gestantes",
        "embarazadas": "personas gestantes",
        "personal de salud": "personal de salud",
        "salud": "personal de salud",
        "general": "poblacion general",
        "poblacion general": "poblacion general",
        "todos": "poblacion general",
        "influenza": "influenza estacional",
        "influenza estacional": "influenza estacional",
        "gripe": "influenza estacional",
        "antigripal": "influenza estacional",
        "tetanos": "tetanos y difteria",
        "difteria": "tetanos y difteria",
        "tetanos y difteria": "tetanos y difteria",
        "vacunacion infantil": "vacunacion infantil",
        "covid": "covid 19 refuerzo",
        "covid 19": "covid 19 refuerzo",
        "covid 19 refuerzo": "covid 19 refuerzo",
        "refuerzo": "covid 19 refuerzo",
    }
)

DERIVACIONES_SINTETICAS: MappingProxyType[str, MappingProxyType[str, Any]] = MappingProxyType(
    {
        "SAL-1001": MappingProxyType(
            {
                "especialidad_destino": "Cardiología",
                "estado_derivacion": "En evaluación médica",
                "centro_origen": "Centro de Salud Central",
                "centro_destino": "Hospital Vecinal Sur",
                "fecha_emision": "2026-11-18",
                "fecha_estimada_resolucion": "2026-11-29",
                "siguiente_paso": (
                    "El equipo de coordinación asistencial está evaluando la derivación "
                    "SAL-1001; vuelva a consultar en 48 horas hábiles para confirmar la "
                    "asignación de turno."
                ),
                "estudios_pendientes": (),
            }
        ),
        "SAL-1002": MappingProxyType(
            {
                "especialidad_destino": "Pediatría",
                "estado_derivacion": "Turno asignado",
                "centro_origen": "Clínica Municipal Norte",
                "centro_destino": "Centro de Salud Central",
                "fecha_emision": "2026-11-12",
                "fecha_estimada_resolucion": "2026-12-01",
                "siguiente_paso": (
                    "Tiene turno asignado en Centro de Salud Central para el 2026-12-01 "
                    "a las 09:30; preséntese 15 minutos antes indicando el código SAL-1002."
                ),
                "estudios_pendientes": (),
            }
        ),
        "SAL-1003": MappingProxyType(
            {
                "especialidad_destino": "Odontología",
                "estado_derivacion": "Requiere estudio complementario",
                "centro_origen": "Hospital Vecinal Sur",
                "centro_destino": "Hospital Vecinal Sur",
                "fecha_emision": "2026-11-15",
                "fecha_estimada_resolucion": "Pendiente de presentación de estudio",
                "siguiente_paso": (
                    "Presente la radiografía panorámica dental solicitada en la ventanilla "
                    "de derivaciones de Hospital Vecinal Sur indicando el código SAL-1003 "
                    "para habilitar la asignación de turno."
                ),
                "estudios_pendientes": (
                    "Radiografía panorámica dental emitida por centro público habilitado",
                ),
            }
        ),
        "SAL-1004": MappingProxyType(
            {
                "especialidad_destino": "Medicina General",
                "estado_derivacion": "Completada",
                "centro_origen": "Centro de Salud Central",
                "centro_destino": "Clínica Municipal Norte",
                "fecha_emision": "2026-11-05",
                "fecha_estimada_resolucion": "2026-11-19",
                "siguiente_paso": (
                    "La atención correspondiente a la derivación SAL-1004 ya fue completada. "
                    "Si necesita un control de seguimiento, puede consultar disponibilidad y "
                    "agendar un nuevo turno médico."
                ),
                "estudios_pendientes": (),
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
    """Detects common real PII or credential patterns in citizen reference strings."""
    muestra = texto[:_PII_SCAN_MAX_CHARS]
    return any(patron.search(muestra) for patron in _PII_PATTERNS)


def _especialidades_disponibles_lista() -> list[str]:
    """Returns a fresh list of official Spanish medical specialty names."""
    return [ESPECIALIDADES_CATALOGO[k]["nombre_oficial"] for k in _ESPECIALIDADES_ORDEN]


def _resolver_especialidad(especialidad: str) -> str | None:
    """Resolves a Spanish medical specialty alias to its canonical catalog key."""
    if not isinstance(especialidad, str):
        return None
    limpio = especialidad.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_ESPECIALIDADES.get(_normalizar_clave(limpio))


def _resolver_centro(centro: str) -> str | None:
    """Resolves a Spanish public clinic alias to its canonical synthetic clinic name."""
    if not isinstance(centro, str):
        return None
    limpio = centro.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_CENTROS.get(_normalizar_clave(limpio))


def _error_especialidad_no_reconocida() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported medical specialties."""
    return {
        "estado": "error",
        "codigo_error": "ESPECIALIDAD_NO_RECONOCIDA",
        "mensaje": (
            "No se reconoció la especialidad médica solicitada. "
            "Indique una de las especialidades disponibles."
        ),
        "especialidades_disponibles": _especialidades_disponibles_lista(),
    }


def _error_centro_no_valido() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported health clinics."""
    return {
        "estado": "error",
        "codigo_error": "CENTRO_SALUD_NO_VALIDO",
        "mensaje": (
            "El centro de salud indicado no es válido. "
            "Seleccione uno de los centros públicos disponibles."
        ),
        "centros_disponibles": list(CENTROS_SALUD_DISPONIBLES),
    }


def _formatear_fechas_centro(
    fechas_map: MappingProxyType[str, tuple[str, ...]],
) -> list[dict[str, Any]]:
    """Converts immutable schedule mappings into freshly allocated JSON-ready dicts."""
    return [
        {"fecha": fecha, "horarios": list(horarios)}
        for fecha, horarios in fechas_map.items()
    ]


def consultar_especialidades_centros_salud(
    especialidad: str = "", centro: str = ""
) -> dict[str, Any]:
    """Consulta centros de salud públicos, especialidades médicas, horarios y turnos disponibles.

    Args:
        especialidad: Filtro opcional de especialidad médica en español
            ("Medicina General", "Pediatría", "Odontología" o "Cardiología").
            Si se omite, devuelve todas las especialidades disponibles.
        centro: Filtro opcional de centro de salud ("Centro de Salud Central",
            "Clínica Municipal Norte" o "Hospital Vecinal Sur").
            Si se omite, devuelve los 3 centros públicos disponibles.

    Returns:
        Diccionario en español con centros, especialidades, requisitos sin PII y
        disponibilidad determinista de turnos, o un error estructurado.
    """
    filtro_especialidad = ""
    if not isinstance(especialidad, str):
        return _error_especialidad_no_reconocida()
    if especialidad.strip():
        esp_key = _resolver_especialidad(especialidad)
        if esp_key is None:
            return _error_especialidad_no_reconocida()
        filtro_especialidad = ESPECIALIDADES_CATALOGO[esp_key]["nombre_oficial"]
        especialidades_a_mostrar: tuple[str, ...] = (esp_key,)
    else:
        especialidades_a_mostrar = _ESPECIALIDADES_ORDEN

    filtro_centro = ""
    if not isinstance(centro, str):
        return _error_centro_no_valido()
    if centro.strip():
        centro_canonico = _resolver_centro(centro)
        if centro_canonico is None:
            return _error_centro_no_valido()
        filtro_centro = centro_canonico
        centros_a_mostrar: tuple[str, ...] = (centro_canonico,)
    else:
        centros_a_mostrar = CENTROS_SALUD_DISPONIBLES

    centros_resultado: list[dict[str, Any]] = []
    for nombre_centro in centros_a_mostrar:
        ficha_centro = CENTROS_SALUD_CATALOGO[nombre_centro]
        disponibilidad_por_especialidad = [
            {
                "codigo_especialidad": key,
                "especialidad": ESPECIALIDADES_CATALOGO[key]["nombre_oficial"],
                "fechas": _formatear_fechas_centro(
                    AGENDA_TURNOS_SALUD[key][nombre_centro]
                ),
            }
            for key in especialidades_a_mostrar
            if key in ficha_centro["especialidades"]
        ]
        centros_resultado.append(
            {
                "centro_salud": nombre_centro,
                "zona": ficha_centro["zona"],
                "horario_atencion": ficha_centro["horario_atencion"],
                "vacunatorio_sin_turno": ficha_centro["vacunatorio_sin_turno"],
                "especialidades_disponibles": [
                    ESPECIALIDADES_CATALOGO[key]["nombre_oficial"]
                    for key in especialidades_a_mostrar
                    if key in ficha_centro["especialidades"]
                ],
                "requisitos_admision": list(ficha_centro["requisitos_admision"]),
                "disponibilidad_turnos": disponibilidad_por_especialidad,
            }
        )

    especialidades_resultado = [
        {
            "codigo_especialidad": key,
            "especialidad": ESPECIALIDADES_CATALOGO[key]["nombre_oficial"],
            "descripcion": ESPECIALIDADES_CATALOGO[key]["descripcion"],
            "requiere_derivacion": ESPECIALIDADES_CATALOGO[key]["requiere_derivacion"],
            "duracion_consulta_minutos": ESPECIALIDADES_CATALOGO[key][
                "duracion_consulta_minutos"
            ],
            "requisitos_ingreso": list(
                ESPECIALIDADES_CATALOGO[key]["requisitos_ingreso"]
            ),
        }
        for key in especialidades_a_mostrar
    ]

    return {
        "estado": "ok",
        "filtro_especialidad": filtro_especialidad,
        "filtro_centro": filtro_centro,
        "centros": centros_resultado,
        "especialidades": especialidades_resultado,
        "centros_disponibles": list(CENTROS_SALUD_DISPONIBLES),
        "especialidades_disponibles": _especialidades_disponibles_lista(),
        "aviso_emergencias": _AVISO_EMERGENCIAS,
        "simulado": True,
    }


def consultar_campanas_vacunacion(grupo_objetivo: str = "") -> dict[str, Any]:
    """Consulta campañas públicas activas de vacunación, grupos objetivo, fechas y sedes.

    Args:
        grupo_objetivo: Filtro opcional de grupo objetivo o campaña en español
            (por ejemplo: "adultos mayores", "niños", "personas gestantes",
            "población general", "influenza" o "COVID-19"). Si se omite, devuelve
            todas las campañas activas.

    Returns:
        Diccionario en español con las campañas activas encontradas o un error estructurado.
    """
    if not isinstance(grupo_objetivo, str):
        return {
            "estado": "error",
            "codigo_error": "GRUPO_OBJETIVO_INVALIDO",
            "mensaje": (
                "El filtro de grupo objetivo debe ser un texto breve en español "
                "(por ejemplo: adultos mayores, niños o población general)."
            ),
            "grupos_soportados": list(_GRUPOS_VACUNACION_SOPORTADOS),
        }

    limpio = grupo_objetivo.strip()
    if len(limpio) > MAX_INPUT_LEN:
        return {
            "estado": "error",
            "codigo_error": "GRUPO_OBJETIVO_INVALIDO",
            "mensaje": (
                "El filtro de grupo objetivo supera la longitud máxima permitida "
                "(120 caracteres)."
            ),
            "grupos_soportados": list(_GRUPOS_VACUNACION_SOPORTADOS),
        }

    filtro_aplicado = ""
    if not limpio:
        claves_campanas = _CAMPANAS_ORDEN
    else:
        clave_norm = _normalizar_clave(limpio)
        clave_canonica = _ALIAS_GRUPOS_VACUNACION.get(clave_norm)
        if clave_canonica is None:
            return {
                "estado": "error",
                "codigo_error": "GRUPO_OBJETIVO_NO_ENCONTRADO",
                "mensaje": (
                    "No se encontraron campañas de vacunación activas para el filtro "
                    "indicado. Consulte uno de los grupos objetivo soportados o deje "
                    "el filtro vacío para listar todas las campañas."
                ),
                "grupos_soportados": list(_GRUPOS_VACUNACION_SOPORTADOS),
                "campanas_activas": [
                    CAMPANAS_VACUNACION_CATALOGO[k]["nombre"] for k in _CAMPANAS_ORDEN
                ],
            }
        filtro_aplicado = clave_canonica
        claves_campanas = tuple(
            k
            for k in _CAMPANAS_ORDEN
            if clave_canonica in CAMPANAS_VACUNACION_CATALOGO[k]["claves_busqueda"]
        )

    campanas = [
        {
            "codigo_campana": key,
            "nombre": CAMPANAS_VACUNACION_CATALOGO[key]["nombre"],
            "grupos_objetivo": list(
                CAMPANAS_VACUNACION_CATALOGO[key]["grupos_objetivo"]
            ),
            "fecha_inicio": CAMPANAS_VACUNACION_CATALOGO[key]["fecha_inicio"],
            "fecha_fin": CAMPANAS_VACUNACION_CATALOGO[key]["fecha_fin"],
            "modalidad": CAMPANAS_VACUNACION_CATALOGO[key]["modalidad"],
            "horario_vacunatorio": CAMPANAS_VACUNACION_CATALOGO[key][
                "horario_vacunatorio"
            ],
            "puntos_atencion": list(
                CAMPANAS_VACUNACION_CATALOGO[key]["puntos_atencion"]
            ),
            "indicaciones_no_pii": list(
                CAMPANAS_VACUNACION_CATALOGO[key]["indicaciones_no_pii"]
            ),
        }
        for key in claves_campanas
    ]

    return {
        "estado": "ok",
        "filtro_grupo_objetivo": filtro_aplicado,
        "total_campanas": len(campanas),
        "campanas": campanas,
        "grupos_soportados": list(_GRUPOS_VACUNACION_SOPORTADOS),
        "aviso_emergencias": _AVISO_EMERGENCIAS,
        "simulado": True,
    }


def agendar_turno_medico(
    especialidad: str,
    centro: str,
    fecha: str,
    horario: str,
    referencia_ciudadano: str = "CIUDADANO-DEMO",
) -> dict[str, Any]:
    """Agenda un turno médico simulado y genera un código determinista TSAL-YYYYMMDD-XXXX.

    Valida disponibilidad sobre la ventana fija 2026-12-01..2026-12-03 y rechaza
    activamente datos personales reales en `referencia_ciudadano` (política Zero-PII).

    Args:
        especialidad: Especialidad médica en español ("Medicina General",
            "Pediatría", "Odontología" o "Cardiología").
        centro: Centro de salud público ("Centro de Salud Central",
            "Clínica Municipal Norte" o "Hospital Vecinal Sur").
        fecha: Fecha del turno en formato ISO YYYY-MM-DD.
        horario: Horario del turno en formato 24 horas HH:MM.
        referencia_ciudadano: Identificador sintético corto sin datos personales
            reales (por defecto "CIUDADANO-DEMO").

    Returns:
        Diccionario en español con la confirmación del turno o un error estructurado.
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

    esp_key = _resolver_especialidad(especialidad)
    if esp_key is None:
        return _error_especialidad_no_reconocida()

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
    if _contiene_pii_real(ref_limpia[:512]):
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad, no ingrese datos personales ni clínicos reales "
                "(como correo electrónico, teléfono o número real de documento). "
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

    agenda_centro = AGENDA_TURNOS_SALUD[esp_key][centro_canonico]
    horarios_fecha = agenda_centro.get(fecha_limpia, ())
    if horario_limpio not in horarios_fecha:
        return {
            "estado": "error",
            "codigo_error": "HORARIO_NO_DISPONIBLE",
            "mensaje": (
                f"El horario {horario_limpio} del {fecha_limpia} no está disponible "
                f"para {ESPECIALIDADES_CATALOGO[esp_key]['nombre_oficial']} en {centro_canonico}."
            ),
            "horarios_disponibles_en_centro": _formatear_fechas_centro(agenda_centro),
        }

    ref_normalizada = ref_limpia.upper()
    clave_hash = (
        f"{esp_key}|{centro_canonico}|{fecha_limpia}|{horario_limpio}|{ref_normalizada}"
    )
    sufijo = hashlib.sha256(clave_hash.encode("utf-8")).hexdigest()[:4].upper()
    codigo_confirmacion = f"TSAL-{fecha_limpia.replace('-', '')}-{sufijo}"

    return {
        "estado": "confirmado",
        "codigo_confirmacion": codigo_confirmacion,
        "especialidad": ESPECIALIDADES_CATALOGO[esp_key]["nombre_oficial"],
        "centro_salud": centro_canonico,
        "fecha": fecha_limpia,
        "horario": horario_limpio,
        "referencia_ciudadano": ref_normalizada,
        "instrucciones": (
            f"Preséntese 15 minutos antes en {centro_canonico} con su código de "
            "confirmación y los requisitos de admisión. No se almacenan datos "
            "personales ni clínicos reales."
        ),
        "aviso_emergencias": _AVISO_EMERGENCIAS,
        "simulado": True,
    }


def consultar_estado_derivacion(id_derivacion: str) -> dict[str, Any]:
    """Consulta el estado de una derivación médica sintética mediante su código SAL-XXXX.

    Args:
        id_derivacion: Código identificador de la derivación en formato SAL-XXXX
            (por ejemplo, "SAL-1001" o "SAL-1002").

    Returns:
        Diccionario en español con el estado y siguiente paso de la derivación o
        un error estructurado.
    """
    if not isinstance(id_derivacion, str):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_DERIVACION_INVALIDO",
            "mensaje": (
                "El formato del identificador de derivación no es válido. "
                "Utilice el formato SAL-XXXX (por ejemplo, SAL-1001)."
            ),
        }

    if _contiene_pii_real(id_derivacion):
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad, no ingrese datos personales reales (como correo electrónico, "
                "teléfono o número real de documento). Utilice únicamente un identificador "
                "sintético válido como CIUDADANO-DEMO."
            ),
        }
    limpio = id_derivacion.strip().upper()
    if len(limpio) > MAX_INPUT_LEN or not _DERIVACION_ID_RE.match(limpio):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_DERIVACION_INVALIDO",
            "mensaje": (
                "El formato del identificador de derivación no es válido. "
                "Utilice el formato SAL-XXXX (por ejemplo, SAL-1001)."
            ),
        }

    registro = DERIVACIONES_SINTETICAS.get(limpio)
    if registro is None:
        return {
            "estado": "error",
            "codigo_error": "DERIVACION_NO_ENCONTRADA",
            "mensaje": (
                f"No se encontró una derivación médica registrada con el código {limpio}. "
                "Verifique el identificador e inténtelo nuevamente."
            ),
        }

    return {
        "estado": "ok",
        "id_derivacion": limpio,
        "especialidad_destino": registro["especialidad_destino"],
        "estado_derivacion": registro["estado_derivacion"],
        "centro_origen": registro["centro_origen"],
        "centro_destino": registro["centro_destino"],
        "fecha_emision": registro["fecha_emision"],
        "fecha_estimada_resolucion": registro["fecha_estimada_resolucion"],
        "siguiente_paso": registro["siguiente_paso"],
        "estudios_pendientes": list(registro["estudios_pendientes"]),
        "aviso_emergencias": _AVISO_EMERGENCIAS,
        "simulado": True,
    }
