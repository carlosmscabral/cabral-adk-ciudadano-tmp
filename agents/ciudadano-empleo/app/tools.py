"""Deterministic, pure, stateless Spanish mocked tools for ciudadano-empleo.

Covers free public vocational training courses (`CUR-WEB-01`, `CUR-ELE-02`,
`CUR-DIG-03`, `CUR-ADM-04`), unemployment insurance eligibility guidance
(`Relación de Dependencia`, `Trabajador Temporario`, `Construcción`),
deterministic SHA-256 course enrollment (`CAP-20261201-XXXX`) with active
Zero-PII rejection (CV contact info, employer tax IDs, CBU/IBAN), and
synthetic labor dossier tracking (`EMP-XXXX`). Zero real PII, zero legal
litigation advice, and zero mutable state.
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
_FECHA_REFERENCIA_INSCRIPCION = "20261201"
_FECHA_REFERENCIA_ISO = "2026-12-01"

_EXPEDIENTE_ID_RE = re.compile(r"^EMP-[0-9]{4}$")
_SYNTHETIC_REF_RE = re.compile(
    r"^(?:CIUDADANO|POSTULANTE|ALUMNO|TRABAJADOR|DEMO|TEST|REF)-[A-Z0-9_-]{1,28}$",
    re.IGNORECASE,
)

_PII_PATTERNS_TECNICOS: tuple[re.Pattern[str], ...] = (
    # Email addresses (bounded quantifiers for linear-time scan safety)
    re.compile(
        r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,24}"
    ),
    # Brazilian CPF (NNN.NNN.NNN-NN)
    re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"),
    # Employer or personal tax ID (CUIT/CUIL NN-NNNNNNNN-N)
    re.compile(r"\b\d{2}-\d{7,8}-\d\b"),
    # Bank IBAN (2 letters + 2 digits + 11..30 alphanumerics)
    re.compile(r"\b[A-Za-z]{2}\d{2}[A-Za-z0-9]{11,30}\b"),
    # Spanish DNI / NIE
    re.compile(r"\b(?:\d{8}[A-Za-z]|[XYZxyz]\d{7}[A-Za-z])\b"),
    # Long digit sequences (22-digit CBU, phones, cards, employer/national IDs)
    re.compile(r"(?:\d[\s.-]?){8,}"),
    # Bearer tokens or Google API keys
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{12,}", re.IGNORECASE),
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
)

_PII_PATTERNS: tuple[re.Pattern[str], ...] = _PII_PATTERNS_TECNICOS + (
    # Multi-word real personal names separated by whitespace
    re.compile(r"\b[A-Za-zÁÉÍÓÚáéíóúÑñÜü]{2,}\s+[A-Za-zÁÉÍÓÚáéíóúÑñÜü]{2,}\b"),
)

_AVISO_PRIVACIDAD = (
    "Este asistente es exclusivamente informativo y administrativo: nunca solicita "
    "currículums con datos personales de contacto, cuentas bancarias (CBU/IBAN) ni "
    "identificadores fiscales reales de empleadores, y no brinda asesoramiento ni "
    "patrocinio judicial en litigios laborales."
)

CODIGOS_CURSO_DISPONIBLES: tuple[str, ...] = (
    "CUR-WEB-01",
    "CUR-ELE-02",
    "CUR-DIG-03",
    "CUR-ADM-04",
)

AREAS_SOPORTADAS: tuple[str, ...] = (
    "Tecnología",
    "Oficios Técnicos",
    "Servicios Digitales",
    "Administración",
)

MODALIDADES_DISPONIBLES: tuple[str, ...] = (
    "Presencial",
    "Virtual",
    "Híbrida",
)

MODALIDADES_LABORALES_SOPORTADAS: tuple[str, ...] = (
    "Relación de Dependencia",
    "Trabajador Temporario",
    "Construcción",
)

CURSOS_CAPACITACION_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "CUR-WEB-01": MappingProxyType(
                {
                    "codigo_curso": "CUR-WEB-01",
                    "nombre": "Desarrollo Web Inicial",
                    "area": "Tecnología",
                    "modalidades_disponibles": ("Virtual", "Híbrida"),
                    "sede_referencia": "Centro Municipal de Formación Digital Norte",
                    "carga_horaria_horas": 120,
                    "duracion_semanas": 12,
                    "horario_orientativo": "Martes y jueves de 18:30 a 21:00",
                    "fecha_inicio_proxima_cohorte": "2027-01-12",
                    "cupos_disponibles_simulados": 24,
                    "arancel": "Gratuito (100 % subsidiado)",
                    "requisitos_ingreso": (
                        "Ser mayor de 18 años o contar con autorización en sede pública.",
                        "Conocimientos básicos de navegación web y ofimática.",
                        "Confirmar vacante con código de inscripción simulada CAP-20261201-XXXX sin enviar CV por chat.",
                    ),
                }
            ),
            "CUR-ELE-02": MappingProxyType(
                {
                    "codigo_curso": "CUR-ELE-02",
                    "nombre": "Instalaciones Eléctricas Domiciliarias",
                    "area": "Oficios Técnicos",
                    "modalidades_disponibles": ("Presencial", "Híbrida"),
                    "sede_referencia": "Escuela Pública de Oficios Sur",
                    "carga_horaria_horas": 160,
                    "duracion_semanas": 16,
                    "horario_orientativo": "Lunes, miércoles y viernes de 14:00 a 17:30",
                    "fecha_inicio_proxima_cohorte": "2027-01-18",
                    "cupos_disponibles_simulados": 18,
                    "arancel": "Gratuito (100 % subsidiado con prácticas de taller)",
                    "requisitos_ingreso": (
                        "Educación primaria completa.",
                        "Asistencia obligatoria a las prácticas de seguridad eléctrica en taller.",
                        "Presentar código CAP-20261201-XXXX al acreditar vacante en sede.",
                    ),
                }
            ),
            "CUR-DIG-03": MappingProxyType(
                {
                    "codigo_curso": "CUR-DIG-03",
                    "nombre": "Atención al Cliente Digital",
                    "area": "Servicios Digitales",
                    "modalidades_disponibles": ("Virtual", "Híbrida"),
                    "sede_referencia": "Polo Ciudadano de Empleo Centro",
                    "carga_horaria_horas": 80,
                    "duracion_semanas": 8,
                    "horario_orientativo": "Lunes y miércoles de 18:00 a 20:30",
                    "fecha_inicio_proxima_cohorte": "2027-01-11",
                    "cupos_disponibles_simulados": 30,
                    "arancel": "Gratuito (100 % subsidiado)",
                    "requisitos_ingreso": (
                        "Acceso básico a computadora o dispositivo móvil para clases sincrónicas.",
                        "Manejo inicial de correo y herramientas de mensajería.",
                        "Registro mediante referencia sintética sin compartir datos personales por chat.",
                    ),
                }
            ),
            "CUR-ADM-04": MappingProxyType(
                {
                    "codigo_curso": "CUR-ADM-04",
                    "nombre": "Administración Contable Básica",
                    "area": "Administración",
                    "modalidades_disponibles": ("Presencial", "Virtual", "Híbrida"),
                    "sede_referencia": "Centro Público de Capacitación Laboral Centro",
                    "carga_horaria_horas": 100,
                    "duracion_semanas": 10,
                    "horario_orientativo": "Martes y jueves de 09:00 a 12:00",
                    "fecha_inicio_proxima_cohorte": "2027-01-19",
                    "cupos_disponibles_simulados": 22,
                    "arancel": "Gratuito (100 % subsidiado)",
                    "requisitos_ingreso": (
                        "Conocimientos básicos de planillas de cálculo.",
                        "Disponibilidad horaria para evaluación práctica final.",
                        "Presentación del comprobante CAP-20261201-XXXX en la apertura del curso.",
                    ),
                }
            ),
        }
    )
)

_ALIAS_AREAS: MappingProxyType[str, str] = MappingProxyType(
    {
        "tecnologia": "Tecnología",
        "tecnologias": "Tecnología",
        "programacion": "Tecnología",
        "desarrollo web": "Tecnología",
        "desarrollo web inicial": "Tecnología",
        "informatica": "Tecnología",
        "web": "Tecnología",
        "oficios tecnicos": "Oficios Técnicos",
        "oficios": "Oficios Técnicos",
        "electricidad": "Oficios Técnicos",
        "instalaciones electricas": "Oficios Técnicos",
        "instalaciones electricas domiciliarias": "Oficios Técnicos",
        "servicios digitales": "Servicios Digitales",
        "atencion al cliente": "Servicios Digitales",
        "atencion al cliente digital": "Servicios Digitales",
        "soporte digital": "Servicios Digitales",
        "administracion": "Administración",
        "contabilidad": "Administración",
        "administracion contable": "Administración",
        "administracion contable basica": "Administración",
        "gestion administrativa": "Administración",
    }
)

_ALIAS_MODALIDADES: MappingProxyType[str, str] = MappingProxyType(
    {
        "presencial": "Presencial",
        "en sede": "Presencial",
        "virtual": "Virtual",
        "en linea": "Virtual",
        "online": "Virtual",
        "remota": "Virtual",
        "remoto": "Virtual",
        "a distancia": "Virtual",
        "hibrida": "Híbrida",
        "hibrido": "Híbrida",
        "semipresencial": "Híbrida",
        "mixta": "Híbrida",
    }
)

_ALIAS_SEDES_A_MODALIDAD: MappingProxyType[str, str] = MappingProxyType(
    {
        "centro municipal de formacion digital norte": "Híbrida",
        "escuela publica de oficios sur": "Presencial",
        "polo ciudadano de empleo centro": "Híbrida",
        "centro publico de capacitacion laboral centro": "Presencial",
    }
)

_SEDES_POR_CURSO: MappingProxyType[str, str] = MappingProxyType(
    {
        "centro municipal de formacion digital norte": "CUR-WEB-01",
        "escuela publica de oficios sur": "CUR-ELE-02",
        "polo ciudadano de empleo centro": "CUR-DIG-03",
        "centro publico de capacitacion laboral centro": "CUR-ADM-04",
    }
)

_MODALIDADES_LABORALES_ORDEN: tuple[str, ...] = (
    "relacion_dependencia",
    "trabajador_temporario",
    "construccion",
)

SEGURO_DESEMPLEO_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "relacion_dependencia": MappingProxyType(
                {
                    "modalidad_laboral": "Relación de Dependencia",
                    "aportes_minimos_meses": 6,
                    "periodo_computo": "Últimos 3 años anteriores al cese laboral",
                    "duracion_prestacion": "Entre 2 y 12 cuotas mensuales según meses con aportes",
                    "rango_mensual_simulado_usd": "Entre 220 USD y 440 USD (monto orientativo simulado)",
                    "plazo_solicitud_dias_habiles": 90,
                    "requisitos_elegibilidad": (
                        "Encontrarse en situación legal de desempleo (despido sin justa causa, fuerza mayor o cierre del establecimiento).",
                        "Contar con al menos 6 meses de aportes en los últimos 3 años.",
                        "No percibir simultáneamente otra prestación incompatible ni empleo formal activo.",
                    ),
                    "documentacion_requerida": (
                        "Telegrama o notificación fehaciente de cese laboral en formato físico en ventanilla oficial.",
                        "Certificación de servicios y remuneraciones (no comparta identificadores fiscales reales de empleadores por chat).",
                        "Acreditación presencial de canal de cobro en la oficina de empleo (nunca envíe CBU ni IBAN por chat).",
                    ),
                }
            ),
            "trabajador_temporario": MappingProxyType(
                {
                    "modalidad_laboral": "Trabajador Temporario",
                    "aportes_minimos_meses": 3,
                    "periodo_computo": "90 días trabajados con aportes en los últimos 12 meses (o menos de 12 meses en los últimos 3 años)",
                    "duracion_prestacion": "1 cuota por cada mes trabajado con aportes (entre 2 y 6 cuotas mensuales)",
                    "rango_mensual_simulado_usd": "Entre 190 USD y 360 USD (monto orientativo simulado)",
                    "plazo_solicitud_dias_habiles": 90,
                    "requisitos_elegibilidad": (
                        "Acreditar contratación eventual, temporaria o por temporada finalizada sin continuidad inmediata.",
                        "Registrar un mínimo de 3 meses (90 días) de aportes dentro de los últimos 12 meses.",
                        "Estar disponible para acciones de orientación laboral y capacitación pública gratuita.",
                    ),
                    "documentacion_requerida": (
                        "Contratos eventuales o constancias de finalización de temporada presentados en oficina oficial.",
                        "Historial de aportes emitido por organismo previsional presencialmente.",
                        "Validación de identidad y medio de cobro únicamente en ventanilla oficial (sin compartir CBU/IBAN ni PII por chat).",
                    ),
                }
            ),
            "construccion": MappingProxyType(
                {
                    "modalidad_laboral": "Construcción",
                    "aportes_minimos_meses": 8,
                    "periodo_computo": "Últimos 2 años anteriores a la finalización de obra bajo régimen de construcción",
                    "duracion_prestacion": "Entre 3 y 8 cuotas mensuales según antigüedad de aportes en el sector",
                    "rango_mensual_simulado_usd": "Entre 210 USD y 410 USD (monto orientativo simulado)",
                    "plazo_solicitud_dias_habiles": 90,
                    "requisitos_elegibilidad": (
                        "Acreditar cese laboral por finalización de obra o despido bajo régimen especial de la construcción.",
                        "Contar con un mínimo de 8 meses de aportes registrados en los últimos 2 años.",
                        "Presentar la solicitud dentro de los 90 días hábiles posteriores al cese.",
                    ),
                    "documentacion_requerida": (
                        "Libreta o constancia del fondo de cese laboral en formato físico en ventanilla oficial.",
                        "Certificación de servicios del sector construcción (sin enviar identificadores fiscales reales por chat).",
                        "Acreditación presencial de medio de cobro en oficina pública (nunca envíe CBU ni IBAN por chat).",
                    ),
                }
            ),
        }
    )
)

_ALIAS_MODALIDADES_LABORALES: MappingProxyType[str, str] = MappingProxyType(
    {
        "relacion de dependencia": "relacion_dependencia",
        "dependencia": "relacion_dependencia",
        "empleado": "relacion_dependencia",
        "asalariado": "relacion_dependencia",
        "permanente": "relacion_dependencia",
        "trabajador permanente": "relacion_dependencia",
        "trabajador temporario": "trabajador_temporario",
        "temporario": "trabajador_temporario",
        "temporal": "trabajador_temporario",
        "eventual": "trabajador_temporario",
        "trabajador eventual": "trabajador_temporario",
        "temporada": "trabajador_temporario",
        "construccion": "construccion",
        "regimen de construccion": "construccion",
        "industria de la construccion": "construccion",
        "obrero": "construccion",
        "obra": "construccion",
    }
)

EXPEDIENTES_LABORALES_SINTETICOS: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "EMP-1001": MappingProxyType(
                {
                    "tipo_tramite": "Capacitación Laboral — CUR-WEB-01 (Desarrollo Web Inicial)",
                    "estado_expediente": "Inscripción confirmada en capacitación",
                    "modalidad": "Virtual",
                    "sede_referencia": "Centro Municipal de Formación Digital Norte",
                    "fecha_registro": "2026-11-18",
                    "fecha_estimada_actualizacion": "2027-01-12",
                    "siguiente_paso": (
                        "Su vacante en CUR-WEB-01 (Desarrollo Web Inicial, modalidad Virtual) "
                        "está confirmada bajo el expediente EMP-1001. Recibirá el enlace de "
                        "aula pública en el portal oficial al inicio de la cohorte el 2027-01-12."
                    ),
                    "documentos_pendientes": (),
                }
            ),
            "EMP-1002": MappingProxyType(
                {
                    "tipo_tramite": "Seguro por Desempleo — Relación de Dependencia",
                    "estado_expediente": "Seguro por desempleo aprobado",
                    "modalidad": "Relación de Dependencia",
                    "sede_referencia": "Oficina Pública de Empleo Central",
                    "fecha_registro": "2026-11-10",
                    "fecha_estimada_actualizacion": "2026-12-05",
                    "siguiente_paso": (
                        "El seguro por desempleo del expediente EMP-1002 fue aprobado por 6 cuotas "
                        "mensuales orientativas. Consulte el cronograma oficial de acreditación "
                        "únicamente en ventanilla oficial presentando su código EMP-1002."
                    ),
                    "documentos_pendientes": (),
                }
            ),
            "EMP-1003": MappingProxyType(
                {
                    "tipo_tramite": "Programa de Intermediación y Orientación Laboral",
                    "estado_expediente": "Entrevista de orientación laboral pendiente",
                    "modalidad": "Presencial",
                    "sede_referencia": "Polo Ciudadano de Empleo Centro",
                    "fecha_registro": "2026-11-20",
                    "fecha_estimada_actualizacion": "2026-12-08",
                    "siguiente_paso": (
                        "Tiene una entrevista grupal de orientación laboral pendiente en Polo "
                        "Ciudadano de Empleo Centro para el 2026-12-08 a las 10:00. Preséntese "
                        "con el código EMP-1003 (no envíe currículums con PII por este chat)."
                    ),
                    "documentos_pendientes": (),
                }
            ),
            "EMP-1004": MappingProxyType(
                {
                    "tipo_tramite": "Seguro por Desempleo — Construcción",
                    "estado_expediente": "Documentación laboral incompleta",
                    "modalidad": "Construcción",
                    "sede_referencia": "Oficina Pública de Empleo Sur",
                    "fecha_registro": "2026-11-22",
                    "fecha_estimada_actualizacion": "Pendiente de presentación en ventanilla",
                    "siguiente_paso": (
                        "Presente la documentación faltante en formato físico en Oficina Pública "
                        "de Empleo Sur indicando el código EMP-1004 para reanudar la evaluación "
                        "sin enviar datos personales ni fiscales por chat."
                    ),
                    "documentos_pendientes": (
                        "Certificación de servicios y constancia de fondo de cese laboral en formato físico",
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
    """Detects real PII, CVs, employer tax IDs, CBU/IBAN, or credentials with internal slice bound."""
    muestra = texto[:_PII_SCAN_MAX_CHARS]
    return any(patron.search(muestra) for patron in _PII_PATTERNS)


def _contiene_pii_tecnico(texto: str) -> bool:
    """Detects emails, tax IDs, bank accounts (CBU/IBAN), phones, and tokens with internal slice bound."""
    muestra = texto[:_PII_SCAN_MAX_CHARS]
    return any(patron.search(muestra) for patron in _PII_PATTERNS_TECNICOS)


def _resolver_area(area: str) -> str | None:
    """Resolves a Spanish training area alias to its canonical area label."""
    if not isinstance(area, str):
        return None
    limpio = area.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_AREAS.get(_normalizar_clave(limpio))


def _resolver_modalidad(modalidad: str) -> str | None:
    """Resolves a Spanish course modality alias to Presencial, Virtual, or Híbrida."""
    if not isinstance(modalidad, str):
        return None
    limpio = modalidad.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_MODALIDADES.get(_normalizar_clave(limpio))


def _resolver_modalidad_laboral(modalidad_laboral: str) -> str | None:
    """Resolves a Spanish labor regime alias to its canonical key."""
    if not isinstance(modalidad_laboral, str):
        return None
    limpio = modalidad_laboral.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_MODALIDADES_LABORALES.get(_normalizar_clave(limpio))


def _error_area_no_reconocida() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported training areas."""
    return {
        "estado": "error",
        "codigo_error": "AREA_NO_RECONOCIDA",
        "mensaje": (
            "No se reconoció el área de capacitación solicitada. "
            "Indique una de las áreas soportadas o deje el filtro vacío para listar todos los cursos."
        ),
        "areas_soportadas": list(AREAS_SOPORTADAS),
        "modalidades_disponibles": list(MODALIDADES_DISPONIBLES),
    }


def _error_modalidad_no_valida() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported course modalities."""
    return {
        "estado": "error",
        "codigo_error": "MODALIDAD_NO_VALIDA",
        "mensaje": (
            "La modalidad indicada no es válida. "
            "Seleccione Presencial, Virtual o Híbrida."
        ),
        "modalidades_disponibles": list(MODALIDADES_DISPONIBLES),
    }


def _error_modalidad_laboral_no_reconocida() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported labor regimes."""
    return {
        "estado": "error",
        "codigo_error": "MODALIDAD_LABORAL_NO_RECONOCIDA",
        "mensaje": (
            "No se reconoció la modalidad laboral solicitada para el seguro de desempleo. "
            "Indique una de las modalidades laborales soportadas o deje el filtro vacío."
        ),
        "modalidades_laborales_soportadas": list(MODALIDADES_LABORALES_SOPORTADAS),
    }


def _error_curso_no_valido() -> dict[str, Any]:
    """Builds the standard Spanish error payload for invalid course codes."""
    cursos_etiquetados = [
        f"{codigo} ({CURSOS_CAPACITACION_CATALOGO[codigo]['nombre']})"
        for codigo in CODIGOS_CURSO_DISPONIBLES
    ]
    resumen_cursos = (
        ", ".join(cursos_etiquetados[:-1]) + f" y {cursos_etiquetados[-1]}"
    )
    return {
        "estado": "error",
        "codigo_error": "CURSO_NO_VALIDO",
        "mensaje": (
            "El código de curso indicado no existe en el catálogo vigente. "
            f"Seleccione uno de los códigos disponibles: {resumen_cursos}."
        ),
        "codigos_curso_disponibles": list(CODIGOS_CURSO_DISPONIBLES),
    }


def _error_pii_no_permitido() -> dict[str, Any]:
    """Builds the standard Spanish Zero-PII rejection payload."""
    return {
        "estado": "error",
        "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
        "mensaje": (
            "Por política de privacidad Zero-PII, no ingrese datos personales reales, "
            "currículums con contacto, identificadores fiscales de empleadores ni "
            "números de cuenta bancaria (CBU/IBAN). Utilice únicamente una referencia "
            "sintética corta como CIUDADANO-DEMO."
        ),
    }


def _serializar_curso(codigo: str) -> dict[str, Any]:
    """Returns a fresh mutable copy of an immutable course catalog entry."""
    curso = CURSOS_CAPACITACION_CATALOGO[codigo]
    return {
        "codigo_curso": curso["codigo_curso"],
        "nombre": curso["nombre"],
        "area": curso["area"],
        "modalidades_disponibles": list(curso["modalidades_disponibles"]),
        "sede_referencia": curso["sede_referencia"],
        "carga_horaria_horas": curso["carga_horaria_horas"],
        "duracion_semanas": curso["duracion_semanas"],
        "horario_orientativo": curso["horario_orientativo"],
        "fecha_inicio_proxima_cohorte": curso["fecha_inicio_proxima_cohorte"],
        "cupos_disponibles_simulados": curso["cupos_disponibles_simulados"],
        "arancel": curso["arancel"],
        "requisitos_ingreso": list(curso["requisitos_ingreso"]),
    }


def consultar_cursos_capacitacion(
    area: str = "", modalidad: str = ""
) -> dict[str, Any]:
    """Consulta el catálogo de cursos públicos gratuitos de capacitación laboral.

    Args:
        area: Filtro opcional de área usando el valor canónico exacto:
            "Tecnología", "Oficios Técnicos", "Servicios Digitales",
            "Administración", o "" para listar todas las áreas.
        modalidad: Filtro opcional de modalidad usando el valor canónico exacto:
            "Presencial", "Virtual", "Híbrida", o "" para listar todas las modalidades.

    Returns:
        Diccionario en español con los cursos gratuitos disponibles, horarios,
        modalidades y cupos simulados, o un error estructurado.
    """
    if not isinstance(area, str):
        return _error_area_no_reconocida()
    if not isinstance(modalidad, str):
        return _error_modalidad_no_valida()

    area_limpia = area.strip()
    if len(area_limpia) > MAX_INPUT_LEN:
        return {
            "estado": "error",
            "codigo_error": "AREA_INVALIDA",
            "mensaje": "El filtro de área supera la longitud máxima permitida (120 caracteres).",
            "areas_soportadas": list(AREAS_SOPORTADAS),
        }

    modalidad_limpia = modalidad.strip()
    if len(modalidad_limpia) > MAX_INPUT_LEN:
        return {
            "estado": "error",
            "codigo_error": "MODALIDAD_INVALIDA",
            "mensaje": "El filtro de modalidad supera la longitud máxima permitida (120 caracteres).",
            "modalidades_disponibles": list(MODALIDADES_DISPONIBLES),
        }

    filtro_area = ""
    if area_limpia:
        area_canonica = _resolver_area(area_limpia)
        if area_canonica is None:
            return _error_area_no_reconocida()
        filtro_area = area_canonica

    filtro_modalidad = ""
    if modalidad_limpia:
        modalidad_canonica = _resolver_modalidad(modalidad_limpia)
        if modalidad_canonica is None:
            return _error_modalidad_no_valida()
        filtro_modalidad = modalidad_canonica

    cursos: list[dict[str, Any]] = []
    for codigo in CODIGOS_CURSO_DISPONIBLES:
        ficha = CURSOS_CAPACITACION_CATALOGO[codigo]
        if filtro_area and ficha["area"] != filtro_area:
            continue
        if filtro_modalidad and filtro_modalidad not in ficha["modalidades_disponibles"]:
            continue
        cursos.append(_serializar_curso(codigo))

    respuesta: dict[str, Any] = {
        "estado": "ok",
        "filtro_area": filtro_area,
        "filtro_modalidad": filtro_modalidad,
        "total_cursos": len(cursos),
        "cursos": cursos,
        "codigos_curso_disponibles": list(CODIGOS_CURSO_DISPONIBLES),
        "areas_soportadas": list(AREAS_SOPORTADAS),
        "modalidades_disponibles": list(MODALIDADES_DISPONIBLES),
        "aviso_privacidad": _AVISO_PRIVACIDAD,
        "simulado": True,
    }
    if not cursos:
        respuesta["mensaje"] = (
            "No hay cursos gratuitos que combinen exactamente el área y la modalidad "
            "indicadas; consulte todas las modalidades habilitadas para esa área."
        )
    return respuesta


def consultar_requisitos_seguro_desempleo(
    modalidad_laboral: str = "",
) -> dict[str, Any]:
    """Consulta requisitos, aportes mínimos, montos orientativos y duración del seguro de desempleo.

    Args:
        modalidad_laboral: Filtro opcional usando el valor canónico exacto:
            "Relación de Dependencia", "Trabajador Temporario", "Construcción",
            o "" para listar las 3 modalidades laborales.

    Returns:
        Diccionario en español con criterios de elegibilidad y documentación sin PII
        para cada régimen laboral o un error estructurado.
    """
    if not isinstance(modalidad_laboral, str):
        return _error_modalidad_laboral_no_reconocida()

    limpio = modalidad_laboral.strip()
    if len(limpio) > MAX_INPUT_LEN:
        return {
            "estado": "error",
            "codigo_error": "MODALIDAD_LABORAL_INVALIDA",
            "mensaje": (
                "El filtro de modalidad laboral supera la longitud máxima permitida "
                "(120 caracteres)."
            ),
            "modalidades_laborales_soportadas": list(MODALIDADES_LABORALES_SOPORTADAS),
        }

    filtro_aplicado = ""
    if not limpio:
        claves = _MODALIDADES_LABORALES_ORDEN
    else:
        clave = _resolver_modalidad_laboral(limpio)
        if clave is None:
            return _error_modalidad_laboral_no_reconocida()
        filtro_aplicado = SEGURO_DESEMPLEO_CATALOGO[clave]["modalidad_laboral"]
        claves = (clave,)

    regimenes = [
        {
            "codigo_modalidad": key,
            "modalidad_laboral": SEGURO_DESEMPLEO_CATALOGO[key]["modalidad_laboral"],
            "aportes_minimos_meses": SEGURO_DESEMPLEO_CATALOGO[key][
                "aportes_minimos_meses"
            ],
            "periodo_computo": SEGURO_DESEMPLEO_CATALOGO[key]["periodo_computo"],
            "duracion_prestacion": SEGURO_DESEMPLEO_CATALOGO[key][
                "duracion_prestacion"
            ],
            "rango_mensual_simulado_usd": SEGURO_DESEMPLEO_CATALOGO[key][
                "rango_mensual_simulado_usd"
            ],
            "plazo_solicitud_dias_habiles": SEGURO_DESEMPLEO_CATALOGO[key][
                "plazo_solicitud_dias_habiles"
            ],
            "requisitos_elegibilidad": list(
                SEGURO_DESEMPLEO_CATALOGO[key]["requisitos_elegibilidad"]
            ),
            "documentacion_requerida": list(
                SEGURO_DESEMPLEO_CATALOGO[key]["documentacion_requerida"]
            ),
        }
        for key in claves
    ]

    return {
        "estado": "ok",
        "filtro_modalidad_laboral": filtro_aplicado,
        "total_regimenes": len(regimenes),
        "regimenes": regimenes,
        "modalidades_laborales_soportadas": list(MODALIDADES_LABORALES_SOPORTADAS),
        "aviso_privacidad": _AVISO_PRIVACIDAD,
        "simulado": True,
    }


def inscribir_curso_capacitacion(
    codigo_curso: str,
    sede_o_modalidad: str,
    referencia_ciudadano: str = "CIUDADANO-DEMO",
) -> dict[str, Any]:
    """Registra una inscripción simulada a un curso público y emite un código CAP-20261201-XXXX.

    Valida código de curso y modalidad disponible y rechaza activamente currículums
    con datos personales, identificadores fiscales de empleadores y cuentas bancarias
    (CBU/IBAN) en los argumentos ingresados (política Zero-PII).

    Args:
        codigo_curso: Código canónico del curso ("CUR-WEB-01", "CUR-ELE-02",
            "CUR-DIG-03" o "CUR-ADM-04").
        sede_o_modalidad: Modalidad solicitada usando el valor canónico exacto
            ("Presencial", "Virtual" o "Híbrida").
        referencia_ciudadano: Identificador sintético corto con prefijo demostrativo
            y sin datos personales (por defecto "CIUDADANO-DEMO").

    Returns:
        Diccionario en español con la confirmación determinista CAP-20261201-XXXX
        o un error estructurado. Cuando `estado` sea "error" (por ejemplo,
        `CURSO_NO_VALIDO` o `MODALIDAD_NO_DISPONIBLE_PARA_CURSO`), la respuesta ya
        contiene los códigos y nombres de cursos válidos o las modalidades
        habilitadas; responda directamente en español sin invocar
        `consultar_cursos_capacitacion` ni otra herramienta adicional en el mismo
        turno, salvo que el ciudadano solicite explícitamente detalles del catálogo.
    """
    if isinstance(referencia_ciudadano, str) and _contiene_pii_real(referencia_ciudadano):
        return _error_pii_no_permitido()

    if not isinstance(codigo_curso, str):
        return _error_curso_no_valido()
    curso_limpio = codigo_curso.strip().upper()
    if len(curso_limpio) > MAX_INPUT_LEN or curso_limpio not in CURSOS_CAPACITACION_CATALOGO:
        return _error_curso_no_valido()

    if not isinstance(sede_o_modalidad, str) or not sede_o_modalidad.strip():
        return _error_modalidad_no_valida()
    sede_limpia = " ".join(sede_o_modalidad.strip().split())
    if _contiene_pii_tecnico(sede_limpia):
        return _error_pii_no_permitido()
    if len(sede_limpia) > MAX_INPUT_LEN:
        return _error_modalidad_no_valida()

    curso = CURSOS_CAPACITACION_CATALOGO[curso_limpio]
    clave_sede_mod = _normalizar_clave(sede_limpia)
    modalidad_canonica = _ALIAS_MODALIDADES.get(clave_sede_mod)

    if modalidad_canonica is None:
        if clave_sede_mod in _SEDES_POR_CURSO:
            if _SEDES_POR_CURSO[clave_sede_mod] != curso_limpio:
                return {
                    "estado": "error",
                    "codigo_error": "MODALIDAD_NO_DISPONIBLE_PARA_CURSO",
                    "mensaje": (
                        f"La sede indicada no corresponde al curso {curso_limpio} "
                        f"({curso['nombre']}). Seleccione una modalidad habilitada "
                        f"o la sede {curso['sede_referencia']}."
                    ),
                    "codigo_curso": curso_limpio,
                    "modalidades_disponibles": list(curso["modalidades_disponibles"]),
                    "sede_referencia": curso["sede_referencia"],
                }
            modalidad_canonica = _ALIAS_SEDES_A_MODALIDAD[clave_sede_mod]
        else:
            return _error_modalidad_no_valida()

    if modalidad_canonica not in curso["modalidades_disponibles"]:
        return {
            "estado": "error",
            "codigo_error": "MODALIDAD_NO_DISPONIBLE_PARA_CURSO",
            "mensaje": (
                f"El curso {curso_limpio} ({curso['nombre']}) no se dicta en modalidad "
                f"{modalidad_canonica}. Modalidades habilitadas: "
                f"{', '.join(curso['modalidades_disponibles'])}."
            ),
            "codigo_curso": curso_limpio,
            "modalidades_disponibles": list(curso["modalidades_disponibles"]),
        }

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
        return _error_pii_no_permitido()

    if len(ref_limpia) > MAX_REF_LEN or not _SYNTHETIC_REF_RE.match(ref_limpia):
        return {
            "estado": "error",
            "codigo_error": "REFERENCIA_INVALIDA",
            "mensaje": (
                "La referencia ciudadana debe ser un identificador sintético breve "
                "(máximo 40 caracteres) con prefijo demostrativo, por ejemplo "
                "CIUDADANO-DEMO o CIUDADANO-01, sin datos personales."
            ),
        }

    ref_normalizada = ref_limpia.upper()
    clave_hash = f"{curso_limpio}|{modalidad_canonica}|{ref_normalizada}"
    sufijo = hashlib.sha256(clave_hash.encode("utf-8")).hexdigest()[:4].upper()
    codigo_inscripcion = f"CAP-{_FECHA_REFERENCIA_INSCRIPCION}-{sufijo}"

    return {
        "estado": "confirmado",
        "codigo_inscripcion": codigo_inscripcion,
        "codigo_curso": curso_limpio,
        "nombre_curso": curso["nombre"],
        "area": curso["area"],
        "modalidad": modalidad_canonica,
        "sede_referencia": (
            "Campus Virtual Público de Capacitación"
            if modalidad_canonica == "Virtual"
            else curso["sede_referencia"]
        ),
        "carga_horaria_horas": curso["carga_horaria_horas"],
        "horario_orientativo": curso["horario_orientativo"],
        "fecha_inicio_proxima_cohorte": curso["fecha_inicio_proxima_cohorte"],
        "fecha_referencia": _FECHA_REFERENCIA_ISO,
        "arancel": curso["arancel"],
        "referencia_ciudadano": ref_normalizada,
        "instrucciones": (
            f"Conserve el código {codigo_inscripcion} para confirmar su vacante en "
            f"{curso['nombre']} (modalidad {modalidad_canonica}) antes del inicio "
            f"previsto el {curso['fecha_inicio_proxima_cohorte']}. No se recopilan "
            "currículums con datos personales ni información bancaria."
        ),
        "aviso_privacidad": _AVISO_PRIVACIDAD,
        "simulado": True,
    }


def consultar_estado_postulacion_laboral(id_expediente: str) -> dict[str, Any]:
    """Consulta el estado de un expediente laboral sintético mediante su código EMP-XXXX.

    Args:
        id_expediente: Código identificador del expediente en formato EMP-XXXX
            (por ejemplo, "EMP-1001" o "EMP-1002").

    Returns:
        Diccionario en español con el estado actual y siguiente paso del expediente
        laboral o un error estructurado.
    """
    if not isinstance(id_expediente, str):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_EXPEDIENTE_INVALIDO",
            "mensaje": (
                "El formato del identificador de expediente no es válido. "
                "Utilice el formato EMP-XXXX (por ejemplo, EMP-1001)."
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
                "El formato del identificador de expediente no es válido. "
                "Utilice el formato EMP-XXXX (por ejemplo, EMP-1001)."
            ),
        }

    registro = EXPEDIENTES_LABORALES_SINTETICOS.get(limpio)
    if registro is None:
        return {
            "estado": "error",
            "codigo_error": "EXPEDIENTE_NO_ENCONTRADO",
            "mensaje": (
                f"No se encontró un expediente laboral registrado con el código {limpio}. "
                "Verifique el identificador e inténtelo nuevamente."
            ),
        }

    return {
        "estado": "ok",
        "id_expediente": limpio,
        "tipo_tramite": registro["tipo_tramite"],
        "estado_expediente": registro["estado_expediente"],
        "modalidad": registro["modalidad"],
        "sede_referencia": registro["sede_referencia"],
        "fecha_registro": registro["fecha_registro"],
        "fecha_estimada_actualizacion": registro["fecha_estimada_actualizacion"],
        "siguiente_paso": registro["siguiente_paso"],
        "documentos_pendientes": list(registro["documentos_pendientes"]),
        "aviso_privacidad": _AVISO_PRIVACIDAD,
        "simulado": True,
    }
