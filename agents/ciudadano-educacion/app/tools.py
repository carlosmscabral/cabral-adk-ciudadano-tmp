"""Deterministic, pure, stateless Spanish mocked tools for ciudadano-educacion.

Covers public scholarship programs, public school enrollment calendar by level
and synthetic district, deterministic SHA-256 educational pre-enrollment
(`INS-20261201-XXXX`) with active Zero-PII & minor-name rejection, and synthetic
scholarship application tracking (`EDU-XXXX`). Zero real PII, zero student
grades/disciplinary records, and zero mutable state.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from types import MappingProxyType
from typing import Any

MAX_INPUT_LEN = 120
MAX_REF_LEN = 40
_PII_SCAN_MAX_CHARS = 512
_FECHA_REFERENCIA_PREINSCRIPCION = "20261201"
_FECHA_REFERENCIA_ISO = "2026-12-01"

_POSTULACION_ID_RE = re.compile(r"^EDU-[0-9]{4}$")
_SYNTHETIC_REF_RE = re.compile(
    r"^(?:CIUDADANO|ESTUDIANTE|POSTULANTE|FAMILIA|DEMO|TEST|REF)-[A-Z0-9_-]{1,28}$",
    re.IGNORECASE,
)

_PII_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Email addresses (bounded quantifiers for linear-time scan safety)
    re.compile(
        r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,24}"
    ),
    # Brazilian CPF (NNN.NNN.NNN-NN)
    re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"),
    # Spanish DNI / NIE
    re.compile(r"\b(?:\d{8}[A-Za-z]|[XYZxyz]\d{7}[A-Za-z])\b"),
    # Long digit sequences (phones, cards, real national/student IDs)
    re.compile(r"(?:\d[\s.-]?){8,}"),
    # Bearer tokens or Google API keys
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{12,}", re.IGNORECASE),
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    # Multi-word real student/citizen names separated by whitespace
    re.compile(r"\b[A-Za-zÁÉÍÓÚáéíóúÑñÜü]{2,}\s+[A-Za-zÁÉÍÓÚáéíóúÑñÜü]{2,}\b"),
)

_AVISO_PRIVACIDAD = (
    "Este asistente es exclusivamente informativo y administrativo: nunca solicita "
    "nombres reales ni datos personales de menores, ni accede a calificaciones "
    "escolares, registros disciplinarios o pagos de matrículas privadas."
)

_PROGRAMAS_BECAS_ORDEN: tuple[str, ...] = (
    "beca_secundaria",
    "beca_universitaria",
    "beca_formacion_tecnica",
    "beca_conectividad",
)

PROGRAMAS_BECAS_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "beca_secundaria": MappingProxyType(
                {
                    "nombre": "Beca Secundaria",
                    "nivel_educativo": "Secundaria",
                    "estipendio_mensual_simulado_usd": 85,
                    "frecuencia_pago": "Mensual durante el ciclo lectivo (10 cuotas simuladas)",
                    "fecha_inicio_postulacion": "2026-11-15",
                    "fecha_fin_postulacion": "2027-02-28",
                    "requisitos_elegibilidad": (
                        "Inscripción vigente en escuela secundaria de gestión pública.",
                        "Asistencia regular acreditada por la institución educativa.",
                        "Grupo familiar dentro del umbral socioeconómico del programa público.",
                    ),
                    "documentacion_requerida": (
                        "Constancia de alumno regular o preinscripción escolar (sin enviar datos de menores por chat).",
                        "Declaración socioeconómica sintética presentada presencialmente o en ventanilla oficial.",
                        "Código de referencia de postulación (EDU-XXXX) una vez iniciado el trámite.",
                    ),
                }
            ),
            "beca_universitaria": MappingProxyType(
                {
                    "nombre": "Beca Universitaria",
                    "nivel_educativo": "Universitaria",
                    "estipendio_mensual_simulado_usd": 180,
                    "frecuencia_pago": "Mensual durante el año académico (12 cuotas simuladas)",
                    "fecha_inicio_postulacion": "2026-11-15",
                    "fecha_fin_postulacion": "2027-03-15",
                    "requisitos_elegibilidad": (
                        "Cursar carrera de grado en universidad pública habilitada.",
                        "Acreditar al menos 2 materias aprobadas en el ciclo previo (o ingreso regular).",
                        "Cumplir con los criterios socioeconómicos establecidos por la convocatoria.",
                    ),
                    "documentacion_requerida": (
                        "Certificado de alumno regular universitario en ventanilla oficial.",
                        "Plan de estudios o constancia de ingreso a carrera de grado pública.",
                        "Comprobante de evaluación socioeconómica oficial (no compartir datos personales por chat).",
                    ),
                }
            ),
            "beca_formacion_tecnica": MappingProxyType(
                {
                    "nombre": "Beca Formación Técnica",
                    "nivel_educativo": "Formación Técnica",
                    "estipendio_mensual_simulado_usd": 140,
                    "frecuencia_pago": "Mensual durante la tecnicatura (10 cuotas simuladas)",
                    "fecha_inicio_postulacion": "2026-11-20",
                    "fecha_fin_postulacion": "2027-03-10",
                    "requisitos_elegibilidad": (
                        "Estar inscripto en tecnicatura superior o centro público de formación profesional.",
                        "Cumplir con el porcentaje mínimo de asistencia práctica y teórica.",
                        "No percibir simultáneamente otra beca pública de nivel superior incompatible.",
                    ),
                    "documentacion_requerida": (
                        "Constancia de inscripción o alumno regular del instituto técnico público.",
                        "Programa de cursada de la tecnicatura seleccionada.",
                        "Formulario socioeconómico oficial presentado por canales habilitados.",
                    ),
                }
            ),
            "beca_conectividad": MappingProxyType(
                {
                    "nombre": "Beca Conectividad",
                    "nivel_educativo": "Conectividad",
                    "estipendio_mensual_simulado_usd": 45,
                    "frecuencia_pago": "Bono mensual simulado de conectividad educativa (12 meses)",
                    "fecha_inicio_postulacion": "2026-11-01",
                    "fecha_fin_postulacion": "2027-03-31",
                    "requisitos_elegibilidad": (
                        "Ser estudiante regular de nivel Secundaria, Formación Técnica o Universitaria pública.",
                        "Hogar sin cobertura bonificada vigente de conectividad estudiantil.",
                        "Compatible con otras becas públicas de apoyo educativo.",
                    ),
                    "documentacion_requerida": (
                        "Constancia de escolaridad o alumno regular en institución pública.",
                        "Declaración jurada de necesidad de conectividad presentada en sede oficial.",
                    ),
                }
            ),
        }
    )
)

_NIVELES_BECAS_SOPORTADOS: tuple[str, ...] = (
    "Secundaria",
    "Universitaria",
    "Formación Técnica",
    "Conectividad",
)

_PROGRAMAS_BECAS_DISPONIBLES: tuple[str, ...] = (
    "Beca Secundaria",
    "Beca Universitaria",
    "Beca Formación Técnica",
    "Beca Conectividad",
)

_ALIAS_NIVELES_BECAS: MappingProxyType[str, str] = MappingProxyType(
    {
        "secundaria": "beca_secundaria",
        "secundario": "beca_secundaria",
        "escuela secundaria": "beca_secundaria",
        "nivel secundario": "beca_secundaria",
        "beca secundaria": "beca_secundaria",
        "universitaria": "beca_universitaria",
        "universitario": "beca_universitaria",
        "universidad": "beca_universitaria",
        "nivel universitario": "beca_universitaria",
        "grado": "beca_universitaria",
        "educacion superior": "beca_universitaria",
        "beca universitaria": "beca_universitaria",
        "formacion tecnica": "beca_formacion_tecnica",
        "tecnica": "beca_formacion_tecnica",
        "tecnico": "beca_formacion_tecnica",
        "tecnicatura": "beca_formacion_tecnica",
        "terciario": "beca_formacion_tecnica",
        "terciaria": "beca_formacion_tecnica",
        "formacion profesional": "beca_formacion_tecnica",
        "beca formacion tecnica": "beca_formacion_tecnica",
        "conectividad": "beca_conectividad",
        "conectividad educativa": "beca_conectividad",
        "internet": "beca_conectividad",
        "beca conectividad": "beca_conectividad",
    }
)

_NIVELES_ESCOLARES_ORDEN: tuple[str, ...] = (
    "inicial",
    "primaria",
    "secundaria",
    "educacion_adultos",
)

NIVELES_ESCOLARES_DISPONIBLES: tuple[str, ...] = (
    "Inicial",
    "Primaria",
    "Secundaria",
    "Educación de Adultos",
)

_ALIAS_NIVELES_ESCOLARES: MappingProxyType[str, str] = MappingProxyType(
    {
        "inicial": "inicial",
        "nivel inicial": "inicial",
        "jardin": "inicial",
        "jardin de infantes": "inicial",
        "preescolar": "inicial",
        "primaria": "primaria",
        "primario": "primaria",
        "nivel primario": "primaria",
        "escuela primaria": "primaria",
        "secundaria": "secundaria",
        "secundario": "secundaria",
        "nivel secundario": "secundaria",
        "escuela secundaria": "secundaria",
        "media": "secundaria",
        "educacion media": "secundaria",
        "educacion de adultos": "educacion_adultos",
        "educacion adultos": "educacion_adultos",
        "adultos": "educacion_adultos",
        "escuela de adultos": "educacion_adultos",
        "terminalidad educativa": "educacion_adultos",
    }
)

DISTRITOS_DISPONIBLES: tuple[str, ...] = (
    "Distrito Centro",
    "Distrito Norte",
    "Distrito Sur",
)

_ALIAS_DISTRITOS: MappingProxyType[str, str] = MappingProxyType(
    {
        "distrito centro": "Distrito Centro",
        "centro": "Distrito Centro",
        "zona centro": "Distrito Centro",
        "distrito norte": "Distrito Norte",
        "norte": "Distrito Norte",
        "zona norte": "Distrito Norte",
        "distrito sur": "Distrito Sur",
        "sur": "Distrito Sur",
        "zona sur": "Distrito Sur",
    }
)

TURNOS_DISPONIBLES: tuple[str, ...] = (
    "Mañana",
    "Tarde",
    "Vespertino",
)

_ALIAS_TURNOS: MappingProxyType[str, str] = MappingProxyType(
    {
        "manana": "Mañana",
        "turno manana": "Mañana",
        "matutino": "Mañana",
        "tarde": "Tarde",
        "turno tarde": "Tarde",
        "vespertino": "Vespertino",
        "turno vespertino": "Vespertino",
        "nocturno": "Vespertino",
        "noche": "Vespertino",
    }
)

_HORARIOS_POR_TURNO: MappingProxyType[str, str] = MappingProxyType(
    {
        "Mañana": "08:00 a 12:00",
        "Tarde": "13:30 a 17:30",
        "Vespertino": "18:00 a 21:30",
    }
)

NIVELES_ESCOLARES_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "inicial": MappingProxyType(
                {
                    "nombre_oficial": "Inicial",
                    "rango_orientativo": "Salas de 3, 4 y 5 años",
                    "documentacion_inscripcion": (
                        "Comprobante de preinscripción educativa (INS-20261201-XXXX).",
                        "Documentación identificatoria de persona adulta responsable al presentarse en sede (no la comparta por chat).",
                        "Certificado de salud y vacunación en formato físico al confirmar vacante presencialmente.",
                    ),
                }
            ),
            "primaria": MappingProxyType(
                {
                    "nombre_oficial": "Primaria",
                    "rango_orientativo": "1.° a 6.° grado de educación primaria pública",
                    "documentacion_inscripcion": (
                        "Comprobante de preinscripción educativa (INS-20261201-XXXX).",
                        "Constancia de finalización de nivel Inicial o pase escolar en formato físico en la escuela asignada.",
                        "Presentación presencial de persona adulta responsable en ventanilla escolar (sin compartir PII por chat).",
                    ),
                }
            ),
            "secundaria": MappingProxyType(
                {
                    "nombre_oficial": "Secundaria",
                    "rango_orientativo": "Ciclo básico y ciclo orientado público",
                    "documentacion_inscripcion": (
                        "Comprobante de preinscripción educativa (INS-20261201-XXXX).",
                        "Certificado de finalización de nivel Primario o constancia de escolaridad física en sede.",
                        "Validación presencial en la dirección distrital asignada.",
                    ),
                }
            ),
            "educacion_adultos": MappingProxyType(
                {
                    "nombre_oficial": "Educación de Adultos",
                    "rango_orientativo": "Terminalidad primaria y secundaria para jóvenes y adultos",
                    "documentacion_inscripcion": (
                        "Comprobante de preinscripción educativa (INS-20261201-XXXX).",
                        "Constancia de estudios previos en formato físico si se posee al confirmar vacante.",
                        "Presentación presencial en la sede educativa del distrito seleccionado.",
                    ),
                }
            ),
        }
    )
)

CALENDARIO_INSCRIPCION_ESCOLAR: MappingProxyType[
    str, MappingProxyType[str, MappingProxyType[str, Any]]
] = MappingProxyType(
    {
        "inicial": MappingProxyType(
            {
                "Distrito Centro": MappingProxyType(
                    {
                        "fecha_inicio": "2026-12-01",
                        "fecha_fin": "2026-12-18",
                        "publicacion_vacantes": "2027-01-15",
                        "modalidad": "Preinscripción orientativa y confirmación presencial en sede distrital Centro",
                        "sede_referencia": "Consejo Escolar Distrito Centro (sede sintética)",
                        "horario_atencion": "Lunes a viernes de 08:30 a 16:30",
                        "turnos_disponibles": TURNOS_DISPONIBLES,
                    }
                ),
                "Distrito Norte": MappingProxyType(
                    {
                        "fecha_inicio": "2026-12-02",
                        "fecha_fin": "2026-12-19",
                        "publicacion_vacantes": "2027-01-18",
                        "modalidad": "Preinscripción orientativa y confirmación presencial en sede distrital Norte",
                        "sede_referencia": "Consejo Escolar Distrito Norte (sede sintética)",
                        "horario_atencion": "Lunes a viernes de 08:30 a 16:00",
                        "turnos_disponibles": TURNOS_DISPONIBLES,
                    }
                ),
                "Distrito Sur": MappingProxyType(
                    {
                        "fecha_inicio": "2026-12-03",
                        "fecha_fin": "2026-12-21",
                        "publicacion_vacantes": "2027-01-20",
                        "modalidad": "Preinscripción orientativa y confirmación presencial en sede distrital Sur",
                        "sede_referencia": "Consejo Escolar Distrito Sur (sede sintética)",
                        "horario_atencion": "Lunes a viernes de 08:00 a 16:00",
                        "turnos_disponibles": TURNOS_DISPONIBLES,
                    }
                ),
            }
        ),
        "primaria": MappingProxyType(
            {
                "Distrito Centro": MappingProxyType(
                    {
                        "fecha_inicio": "2026-12-01",
                        "fecha_fin": "2026-12-22",
                        "publicacion_vacantes": "2027-01-18",
                        "modalidad": "Preinscripción orientativa y asignación por cercanía en Distrito Centro",
                        "sede_referencia": "Consejo Escolar Distrito Centro (sede sintética)",
                        "horario_atencion": "Lunes a viernes de 08:30 a 16:30",
                        "turnos_disponibles": TURNOS_DISPONIBLES,
                    }
                ),
                "Distrito Norte": MappingProxyType(
                    {
                        "fecha_inicio": "2026-12-01",
                        "fecha_fin": "2026-12-20",
                        "publicacion_vacantes": "2027-01-16",
                        "modalidad": "Preinscripción orientativa y asignación por cercanía en Distrito Norte",
                        "sede_referencia": "Consejo Escolar Distrito Norte (sede sintética)",
                        "horario_atencion": "Lunes a viernes de 08:30 a 16:00",
                        "turnos_disponibles": TURNOS_DISPONIBLES,
                    }
                ),
                "Distrito Sur": MappingProxyType(
                    {
                        "fecha_inicio": "2026-12-02",
                        "fecha_fin": "2026-12-23",
                        "publicacion_vacantes": "2027-01-20",
                        "modalidad": "Preinscripción orientativa y asignación por cercanía en Distrito Sur",
                        "sede_referencia": "Consejo Escolar Distrito Sur (sede sintética)",
                        "horario_atencion": "Lunes a viernes de 08:00 a 16:00",
                        "turnos_disponibles": TURNOS_DISPONIBLES,
                    }
                ),
            }
        ),
        "secundaria": MappingProxyType(
            {
                "Distrito Centro": MappingProxyType(
                    {
                        "fecha_inicio": "2026-12-04",
                        "fecha_fin": "2026-12-28",
                        "publicacion_vacantes": "2027-01-25",
                        "modalidad": "Preinscripción por orientación y turno en Distrito Centro",
                        "sede_referencia": "Consejo Escolar Distrito Centro (sede sintética)",
                        "horario_atencion": "Lunes a viernes de 08:30 a 17:00",
                        "turnos_disponibles": TURNOS_DISPONIBLES,
                    }
                ),
                "Distrito Norte": MappingProxyType(
                    {
                        "fecha_inicio": "2026-12-04",
                        "fecha_fin": "2026-12-26",
                        "publicacion_vacantes": "2027-01-24",
                        "modalidad": "Preinscripción por orientación y turno en Distrito Norte",
                        "sede_referencia": "Consejo Escolar Distrito Norte (sede sintética)",
                        "horario_atencion": "Lunes a viernes de 08:30 a 16:30",
                        "turnos_disponibles": TURNOS_DISPONIBLES,
                    }
                ),
                "Distrito Sur": MappingProxyType(
                    {
                        "fecha_inicio": "2026-12-05",
                        "fecha_fin": "2026-12-29",
                        "publicacion_vacantes": "2027-01-27",
                        "modalidad": "Preinscripción por orientación y turno en Distrito Sur",
                        "sede_referencia": "Consejo Escolar Distrito Sur (sede sintética)",
                        "horario_atencion": "Lunes a viernes de 08:00 a 16:30",
                        "turnos_disponibles": TURNOS_DISPONIBLES,
                    }
                ),
            }
        ),
        "educacion_adultos": MappingProxyType(
            {
                "Distrito Centro": MappingProxyType(
                    {
                        "fecha_inicio": "2026-12-01",
                        "fecha_fin": "2027-02-20",
                        "publicacion_vacantes": "2027-02-26",
                        "modalidad": "Inscripción continua para centros de terminalidad en Distrito Centro",
                        "sede_referencia": "Centro Educativo de Adultos Distrito Centro (sede sintética)",
                        "horario_atencion": "Lunes a viernes de 14:00 a 20:30",
                        "turnos_disponibles": TURNOS_DISPONIBLES,
                    }
                ),
                "Distrito Norte": MappingProxyType(
                    {
                        "fecha_inicio": "2026-12-01",
                        "fecha_fin": "2027-02-20",
                        "publicacion_vacantes": "2027-02-26",
                        "modalidad": "Inscripción continua para centros de terminalidad en Distrito Norte",
                        "sede_referencia": "Centro Educativo de Adultos Distrito Norte (sede sintética)",
                        "horario_atencion": "Lunes a viernes de 14:00 a 20:00",
                        "turnos_disponibles": TURNOS_DISPONIBLES,
                    }
                ),
                "Distrito Sur": MappingProxyType(
                    {
                        "fecha_inicio": "2026-12-01",
                        "fecha_fin": "2027-02-20",
                        "publicacion_vacantes": "2027-02-26",
                        "modalidad": "Inscripción continua para centros de terminalidad en Distrito Sur",
                        "sede_referencia": "Centro Educativo de Adultos Distrito Sur (sede sintética)",
                        "horario_atencion": "Lunes a viernes de 14:00 a 20:00",
                        "turnos_disponibles": TURNOS_DISPONIBLES,
                    }
                ),
            }
        ),
    }
)

POSTULACIONES_BECAS_SINTETICAS: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "EDU-1001": MappingProxyType(
                {
                    "programa_beca": "Beca Secundaria",
                    "nivel_educativo": "Secundaria",
                    "estado_postulacion": "En evaluación socioeconómica",
                    "distrito": "Distrito Centro",
                    "fecha_postulacion": "2026-11-18",
                    "fecha_estimada_resolucion": "2026-12-10",
                    "siguiente_paso": (
                        "El comité de becas está revisando los indicadores "
                        "socioeconómicos de la postulación EDU-1001; vuelva a "
                        "consultar a partir del 2026-12-10."
                    ),
                    "documentos_pendientes": (),
                }
            ),
            "EDU-1002": MappingProxyType(
                {
                    "programa_beca": "Beca Universitaria",
                    "nivel_educativo": "Universitaria",
                    "estado_postulacion": "Beca adjudicada",
                    "distrito": "Distrito Norte",
                    "fecha_postulacion": "2026-11-16",
                    "fecha_estimada_resolucion": "2026-11-28",
                    "siguiente_paso": (
                        "La Beca Universitaria correspondiente a la postulación "
                        "EDU-1002 fue adjudicada. Confirme la aceptación en la "
                        "ventanilla oficial educativa presentando únicamente su "
                        "código de postulación."
                    ),
                    "documentos_pendientes": (),
                }
            ),
            "EDU-1003": MappingProxyType(
                {
                    "programa_beca": "Beca Formación Técnica",
                    "nivel_educativo": "Formación Técnica",
                    "estado_postulacion": "Requiere constancia de alumno regular",
                    "distrito": "Distrito Sur",
                    "fecha_postulacion": "2026-11-21",
                    "fecha_estimada_resolucion": "Pendiente de presentación de constancia",
                    "siguiente_paso": (
                        "Presente la constancia de alumno regular emitida por su "
                        "instituto público en la sede de Distrito Sur indicando "
                        "el código EDU-1003 para completar la evaluación."
                    ),
                    "documentos_pendientes": (
                        "Constancia de alumno regular emitida por institución técnica pública habilitada",
                    ),
                }
            ),
            "EDU-1004": MappingProxyType(
                {
                    "programa_beca": "Beca Conectividad",
                    "nivel_educativo": "Conectividad",
                    "estado_postulacion": "En lista de espera",
                    "distrito": "Distrito Centro",
                    "fecha_postulacion": "2026-11-10",
                    "fecha_estimada_resolucion": "2026-12-20",
                    "siguiente_paso": (
                        "La postulación EDU-1004 se encuentra en lista de espera "
                        "por cupo de convocatoria; se notificará disponibilidad "
                        "en la próxima ronda prevista para el 2026-12-20."
                    ),
                    "documentos_pendientes": (),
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
    """Detects real PII, student names, or credentials with an internal O(1) slice bound."""
    muestra = texto[:_PII_SCAN_MAX_CHARS]
    return any(patron.search(muestra) for patron in _PII_PATTERNS)


def _resolver_nivel_beca(nivel_educativo: str) -> str | None:
    """Resolves a Spanish scholarship level or program alias to its canonical key."""
    if not isinstance(nivel_educativo, str):
        return None
    limpio = nivel_educativo.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_NIVELES_BECAS.get(_normalizar_clave(limpio))


def _resolver_nivel_escolar(nivel: str) -> str | None:
    """Resolves a Spanish school enrollment level alias to its canonical key."""
    if not isinstance(nivel, str):
        return None
    limpio = nivel.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_NIVELES_ESCOLARES.get(_normalizar_clave(limpio))


def _resolver_distrito(distrito: str) -> str | None:
    """Resolves a Spanish synthetic district alias to its canonical district name."""
    if not isinstance(distrito, str):
        return None
    limpio = distrito.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_DISTRITOS.get(_normalizar_clave(limpio))


def _resolver_turno(turno: str) -> str | None:
    """Resolves a Spanish school shift alias to its canonical shift name."""
    if not isinstance(turno, str):
        return None
    limpio = turno.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_TURNOS.get(_normalizar_clave(limpio))


def _error_nivel_beca_no_reconocido() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported scholarship filters."""
    return {
        "estado": "error",
        "codigo_error": "NIVEL_BECA_NO_RECONOCIDO",
        "mensaje": (
            "No se reconoció el nivel educativo o programa de beca solicitado. "
            "Indique uno de los niveles soportados o deje el filtro vacío para listar todos."
        ),
        "niveles_soportados": list(_NIVELES_BECAS_SOPORTADOS),
        "programas_disponibles": list(_PROGRAMAS_BECAS_DISPONIBLES),
    }


def _error_nivel_escolar_no_reconocido() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported school levels."""
    return {
        "estado": "error",
        "codigo_error": "NIVEL_ESCOLAR_NO_RECONOCIDO",
        "mensaje": (
            "No se reconoció el nivel escolar solicitado. "
            "Indique uno de los niveles disponibles."
        ),
        "niveles_disponibles": list(NIVELES_ESCOLARES_DISPONIBLES),
    }


def _error_distrito_no_valido() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported school districts."""
    return {
        "estado": "error",
        "codigo_error": "DISTRITO_NO_VALIDO",
        "mensaje": (
            "El distrito escolar indicado no es válido. "
            "Seleccione uno de los distritos públicos disponibles."
        ),
        "distritos_disponibles": list(DISTRITOS_DISPONIBLES),
    }


def _error_turno_no_valido() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported school shifts."""
    return {
        "estado": "error",
        "codigo_error": "TURNO_NO_VALIDO",
        "mensaje": (
            "El turno escolar indicado no es válido. "
            "Seleccione Mañana, Tarde o Vespertino."
        ),
        "turnos_disponibles": list(TURNOS_DISPONIBLES),
    }


def consultar_programas_becas(nivel_educativo: str = "") -> dict[str, Any]:
    """Consulta programas públicos de becas, requisitos, estipendios simulados y ventanas.

    Args:
        nivel_educativo: Filtro opcional por nivel educativo usando únicamente
            el nombre canónico corto (sin anteponer la palabra Beca):
            "Secundaria", "Universitaria", "Formación Técnica", "Conectividad",
            o "" para listar los 4 programas vigentes.

    Returns:
        Diccionario en español con los programas de becas encontrados o un error estructurado.
    """
    if not isinstance(nivel_educativo, str):
        return _error_nivel_beca_no_reconocido()

    limpio = nivel_educativo.strip()
    if len(limpio) > MAX_INPUT_LEN:
        return {
            "estado": "error",
            "codigo_error": "NIVEL_BECA_INVALIDO",
            "mensaje": (
                "El filtro de nivel educativo supera la longitud máxima permitida "
                "(120 caracteres)."
            ),
            "niveles_soportados": list(_NIVELES_BECAS_SOPORTADOS),
            "programas_disponibles": list(_PROGRAMAS_BECAS_DISPONIBLES),
        }

    filtro_aplicado = ""
    if not limpio:
        claves_programas = _PROGRAMAS_BECAS_ORDEN
    else:
        clave = _resolver_nivel_beca(limpio)
        if clave is None:
            return _error_nivel_beca_no_reconocido()
        filtro_aplicado = PROGRAMAS_BECAS_CATALOGO[clave]["nivel_educativo"]
        claves_programas = (clave,)

    programas = [
        {
            "codigo_programa": key,
            "nombre": PROGRAMAS_BECAS_CATALOGO[key]["nombre"],
            "nivel_educativo": PROGRAMAS_BECAS_CATALOGO[key]["nivel_educativo"],
            "estipendio_mensual_simulado_usd": PROGRAMAS_BECAS_CATALOGO[key][
                "estipendio_mensual_simulado_usd"
            ],
            "frecuencia_pago": PROGRAMAS_BECAS_CATALOGO[key]["frecuencia_pago"],
            "fecha_inicio_postulacion": PROGRAMAS_BECAS_CATALOGO[key][
                "fecha_inicio_postulacion"
            ],
            "fecha_fin_postulacion": PROGRAMAS_BECAS_CATALOGO[key][
                "fecha_fin_postulacion"
            ],
            "requisitos_elegibilidad": list(
                PROGRAMAS_BECAS_CATALOGO[key]["requisitos_elegibilidad"]
            ),
            "documentacion_requerida": list(
                PROGRAMAS_BECAS_CATALOGO[key]["documentacion_requerida"]
            ),
        }
        for key in claves_programas
    ]

    return {
        "estado": "ok",
        "filtro_nivel_educativo": filtro_aplicado,
        "total_programas": len(programas),
        "programas": programas,
        "niveles_soportados": list(_NIVELES_BECAS_SOPORTADOS),
        "programas_disponibles": list(_PROGRAMAS_BECAS_DISPONIBLES),
        "aviso_privacidad": _AVISO_PRIVACIDAD,
        "simulado": True,
    }


def consultar_calendario_inscripcion_escolar(
    nivel: str, distrito: str = ""
) -> dict[str, Any]:
    """Consulta fechas de inscripción escolar pública por nivel educativo y distrito.

    Args:
        nivel: Nivel escolar obligatorio en español ("Inicial", "Primaria",
            "Secundaria" o "Educación de Adultos").
        distrito: Filtro opcional de distrito sintético ("Distrito Centro",
            "Distrito Norte" o "Distrito Sur"). Si se omite, devuelve los 3 distritos.

    Returns:
        Diccionario en español con el calendario por distrito, turnos y requisitos
        sin PII, o un error estructurado.
    """
    nivel_key = _resolver_nivel_escolar(nivel)
    if nivel_key is None:
        return _error_nivel_escolar_no_reconocido()

    if not isinstance(distrito, str):
        return _error_distrito_no_valido()

    filtro_distrito = ""
    if distrito.strip():
        distrito_canonico = _resolver_distrito(distrito)
        if distrito_canonico is None:
            return _error_distrito_no_valido()
        filtro_distrito = distrito_canonico
        distritos_a_mostrar: tuple[str, ...] = (distrito_canonico,)
    else:
        distritos_a_mostrar = DISTRITOS_DISPONIBLES

    ficha_nivel = NIVELES_ESCOLARES_CATALOGO[nivel_key]
    calendario_nivel = CALENDARIO_INSCRIPCION_ESCOLAR[nivel_key]

    calendarios = [
        {
            "distrito": nombre_distrito,
            "fecha_inicio": calendario_nivel[nombre_distrito]["fecha_inicio"],
            "fecha_fin": calendario_nivel[nombre_distrito]["fecha_fin"],
            "publicacion_vacantes": calendario_nivel[nombre_distrito][
                "publicacion_vacantes"
            ],
            "modalidad": calendario_nivel[nombre_distrito]["modalidad"],
            "sede_referencia": calendario_nivel[nombre_distrito]["sede_referencia"],
            "horario_atencion": calendario_nivel[nombre_distrito]["horario_atencion"],
            "turnos_disponibles": list(
                calendario_nivel[nombre_distrito]["turnos_disponibles"]
            ),
        }
        for nombre_distrito in distritos_a_mostrar
    ]

    return {
        "estado": "ok",
        "codigo_nivel": nivel_key,
        "nivel": ficha_nivel["nombre_oficial"],
        "rango_orientativo": ficha_nivel["rango_orientativo"],
        "filtro_distrito": filtro_distrito,
        "calendarios": calendarios,
        "documentacion_inscripcion": list(ficha_nivel["documentacion_inscripcion"]),
        "niveles_disponibles": list(NIVELES_ESCOLARES_DISPONIBLES),
        "distritos_disponibles": list(DISTRITOS_DISPONIBLES),
        "turnos_disponibles": list(TURNOS_DISPONIBLES),
        "aviso_privacidad": _AVISO_PRIVACIDAD,
        "simulado": True,
    }


def registrar_preinscripcion_educativa(
    nivel: str,
    distrito: str,
    turno: str,
    referencia_ciudadano: str = "CIUDADANO-DEMO",
) -> dict[str, Any]:
    """Registra una preinscripción educativa simulada y emite un código INS-20261201-XXXX.

    Valida nivel escolar, distrito y turno (`Mañana`, `Tarde`, `Vespertino`) y
    rechaza activamente nombres reales de estudiantes y datos personales de
    menores en `referencia_ciudadano` (política Zero-PII).

    Args:
        nivel: Nivel escolar ("Inicial", "Primaria", "Secundaria" o "Educación de Adultos").
        distrito: Distrito escolar ("Distrito Centro", "Distrito Norte" o "Distrito Sur").
        turno: Turno solicitado ("Mañana", "Tarde" o "Vespertino").
        referencia_ciudadano: Identificador sintético corto con prefijo demostrativo
            y sin datos personales de menores (por defecto "CIUDADANO-DEMO").

    Returns:
        Diccionario en español con la confirmación determinista o un error estructurado.
    """
    if isinstance(referencia_ciudadano, str) and _contiene_pii_real(referencia_ciudadano):
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad y protección de menores, no ingrese nombres reales de "
                "estudiantes ni datos personales (correo electrónico, teléfono o "
                "número real de documento). Utilice una referencia sintética como "
                "CIUDADANO-DEMO."
            ),
        }

    nivel_key = _resolver_nivel_escolar(nivel)
    if nivel_key is None:
        return _error_nivel_escolar_no_reconocido()

    distrito_canonico = _resolver_distrito(distrito)
    if distrito_canonico is None:
        return _error_distrito_no_valido()

    turno_canonico = _resolver_turno(turno)
    if turno_canonico is None:
        return _error_turno_no_valido()

    if not isinstance(referencia_ciudadano, str) or not referencia_ciudadano.strip():
        return {
            "estado": "error",
            "codigo_error": "REFERENCIA_INVALIDA",
            "mensaje": (
                "La referencia ciudadana debe ser un identificador sintético corto "
                "sin datos personales (por ejemplo, CIUDADANO-DEMO o CIUDADANO-01)."
            ),
        }

    ref_limpia = " ".join(referencia_ciudadano.strip().split())
    if _contiene_pii_real(ref_limpia):
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad y protección de menores, no ingrese nombres reales de "
                "estudiantes ni datos personales (correo electrónico, teléfono o "
                "número real de documento). Utilice una referencia sintética como "
                "CIUDADANO-DEMO."
            ),
        }

    if len(ref_limpia) > MAX_REF_LEN or not _SYNTHETIC_REF_RE.match(ref_limpia):
        return {
            "estado": "error",
            "codigo_error": "REFERENCIA_INVALIDA",
            "mensaje": (
                "La referencia ciudadana debe ser un identificador sintético breve "
                "(máximo 40 caracteres) con prefijo demostrativo, por ejemplo "
                "CIUDADANO-DEMO o CIUDADANO-01, sin nombres personales."
            ),
        }

    ref_normalizada = ref_limpia.upper()
    clave_hash = f"{nivel_key}|{distrito_canonico}|{turno_canonico}|{ref_normalizada}"
    sufijo = hashlib.sha256(clave_hash.encode("utf-8")).hexdigest()[:4].upper()
    codigo_preinscripcion = f"INS-{_FECHA_REFERENCIA_PREINSCRIPCION}-{sufijo}"

    ficha_nivel = NIVELES_ESCOLARES_CATALOGO[nivel_key]
    ventana_distrito = CALENDARIO_INSCRIPCION_ESCOLAR[nivel_key][distrito_canonico]

    return {
        "estado": "confirmado",
        "codigo_preinscripcion": codigo_preinscripcion,
        "nivel": ficha_nivel["nombre_oficial"],
        "distrito": distrito_canonico,
        "turno": turno_canonico,
        "horario_turno": _HORARIOS_POR_TURNO[turno_canonico],
        "fecha_referencia": _FECHA_REFERENCIA_ISO,
        "ventana_inscripcion": (
            f"{ventana_distrito['fecha_inicio']} al {ventana_distrito['fecha_fin']}"
        ),
        "sede_referencia": ventana_distrito["sede_referencia"],
        "referencia_ciudadano": ref_normalizada,
        "instrucciones": (
            f"Conserve el código {codigo_preinscripcion} para validar la vacante en "
            f"{ventana_distrito['sede_referencia']} dentro del calendario vigente. "
            "No se almacenan nombres reales ni datos personales de menores."
        ),
        "aviso_privacidad": _AVISO_PRIVACIDAD,
        "simulado": True,
    }


def consultar_estado_beca(id_postulacion: str) -> dict[str, Any]:
    """Consulta el estado de una postulación de beca sintética mediante su código EDU-XXXX.

    Args:
        id_postulacion: Código identificador de la postulación en formato EDU-XXXX
            (por ejemplo, "EDU-1001" o "EDU-1002").

    Returns:
        Diccionario en español con el estado y siguiente paso de la postulación o
        un error estructurado.
    """
    if not isinstance(id_postulacion, str):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_POSTULACION_INVALIDO",
            "mensaje": (
                "El formato del identificador de postulación no es válido. "
                "Utilice el formato EDU-XXXX (por ejemplo, EDU-1001)."
            ),
        }

    if _contiene_pii_real(id_postulacion):
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad, no ingrese datos personales reales (como correo electrónico, "
                "teléfono o número real de documento). Utilice únicamente un identificador "
                "sintético válido como CIUDADANO-DEMO."
            ),
        }
    limpio = id_postulacion.strip().upper()
    if len(limpio) > MAX_INPUT_LEN or not _POSTULACION_ID_RE.match(limpio):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_POSTULACION_INVALIDO",
            "mensaje": (
                "El formato del identificador de postulación no es válido. "
                "Utilice el formato EDU-XXXX (por ejemplo, EDU-1001)."
            ),
        }

    registro = POSTULACIONES_BECAS_SINTETICAS.get(limpio)
    if registro is None:
        return {
            "estado": "error",
            "codigo_error": "POSTULACION_NO_ENCONTRADA",
            "mensaje": (
                f"No se encontró una postulación de beca registrada con el código {limpio}. "
                "Verifique el identificador e inténtelo nuevamente."
            ),
        }

    return {
        "estado": "ok",
        "id_postulacion": limpio,
        "programa_beca": registro["programa_beca"],
        "nivel_educativo": registro["nivel_educativo"],
        "estado_postulacion": registro["estado_postulacion"],
        "distrito": registro["distrito"],
        "fecha_postulacion": registro["fecha_postulacion"],
        "fecha_estimada_resolucion": registro["fecha_estimada_resolucion"],
        "siguiente_paso": registro["siguiente_paso"],
        "documentos_pendientes": list(registro["documentos_pendientes"]),
        "aviso_privacidad": _AVISO_PRIVACIDAD,
        "simulado": True,
    }
