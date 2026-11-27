"""Deterministic, pure, stateless Spanish mocked tools for ciudadano-vivienda.

Covers public social housing & rental-aid programs, municipal building/renovation
permit requirements, deterministic SHA-256 synthetic cadastral certificate requests
(`SOLV-20261201-XXXX`) with active Zero-PII & real-address/deed rejection, and
synthetic housing dossier tracking (`VIV-XXXX`).
Zero real PII, zero real street addresses/deeds/mortgage data, and zero mutable state.
"""
from __future__ import annotations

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
_FECHA_REFERENCIA_SOLICITUD = "20261201"
_FECHA_REFERENCIA_ISO = "2026-12-01"

_SOLICITUD_ID_RE = re.compile(r"^VIV-[0-9]{4}$")

_PII_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Email addresses (bounded quantifiers for linear-time scan safety)
    re.compile(
        r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,24}"
    ),
    # Brazilian CPF (NNN.NNN.NNN-NN)
    re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"),
    # Spanish DNI / NIE
    re.compile(r"\b(?:\d{8}[A-Za-z]|[XYZxyz]\d{7}[A-Za-z])\b"),
    # Long digit sequences (phones, cards, mortgage/bank accounts, real deed/ID numbers)
    re.compile(r"(?:\d[\s.-]?){8,}"),
    # Bearer tokens or Google API keys
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{12,}", re.IGNORECASE),
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    # Real home street addresses (street type + street name + house number)
    re.compile(
        r"\b(?:calle|av\.?|avenida|bv\.?|boulevard|pasaje|pje\.?|paseo|carrera|cra\.?|diagonal)\s+"
        r"(?:[A-Za-zÁÉÍÓÚáéíóúÑñÜü]{2,20}\s+){1,4}(?:n\.?º?|n°|#)?\s*\d{1,6}\b",
        re.IGNORECASE,
    ),
    # Real property deed / folio / cadastral parcel / apartment identifiers
    re.compile(
        r"\b(?:escritura|folio|matr[ií]cula|partida|parcela|manzana|lote|piso|depto|dpto|hipoteca)"
        r"\s*(?:n\.?º?|n°|#|:)?\s*\d{2,}\b",
        re.IGNORECASE,
    ),
)

_AVISO_PRIVACIDAD = (
    "Este asistente es exclusivamente informativo y administrativo: nunca solicita "
    "domicilios reales, números de escrituras, datos bancarios hipotecarios ni otros "
    "datos personales, y no media litigios privados entre propietarios e inquilinos."
)

_PROGRAMAS_VIVIENDA_ORDEN: tuple[str, ...] = (
    "primera_vivienda_social",
    "subsidio_alquiler_joven",
    "mejoramiento_habitacional",
    "regularizacion_dominial",
)

MODALIDADES_VIVIENDA_DISPONIBLES: tuple[str, ...] = (
    "Primera Vivienda Social",
    "Subsidio de Alquiler Joven",
    "Mejoramiento Habitacional",
    "Regularización Dominial",
)

PROGRAMAS_VIVIENDA_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "primera_vivienda_social": MappingProxyType(
                {
                    "modalidad": "Primera Vivienda Social",
                    "descripcion": (
                        "Acceso financiado y subsidiado a primera vivienda única familiar "
                        "en desarrollos habitacionales públicos."
                    ),
                    "tipo_apoyo": "Crédito habitacional subsidiado con tasa social simulada",
                    "tope_financiamiento_o_subsidio_usd": 45000,
                    "plazo_evaluacion_dias_habiles": 30,
                    "requisitos_elegibilidad": (
                        "Grupo familiar residente sin vivienda propia registrada a su nombre.",
                        "Ingresos familiares dentro de la franja social vigente en la convocatoria.",
                        "Inscripción en el padrón demostrativo de demanda habitacional.",
                    ),
                    "pasos_postulacion": (
                        "Consultar bases y condiciones vigentes del programa Primera Vivienda Social.",
                        "Reunir la documentación orientativa sin enviar datos personales por chat.",
                        "Presentar la solicitud formal en la ventanilla presencial de Vivienda para obtener código VIV-XXXX.",
                    ),
                    "documentacion_no_pii": (
                        "Declaración jurada de no titularidad inmobiliaria (trámite presencial).",
                        "Constancia orientativa de ingresos del grupo familiar en ventanilla oficial.",
                        "Comprobante de residencia municipal vigente al momento de la entrevista.",
                    ),
                }
            ),
            "subsidio_alquiler_joven": MappingProxyType(
                {
                    "modalidad": "Subsidio de Alquiler Joven",
                    "descripcion": (
                        "Aporte mensual no reintegrable orientado a jóvenes trabajadores o "
                        "estudiantes para cubrir parte del alquiler de vivienda residencial."
                    ),
                    "tipo_apoyo": "Subsidio mensual simulado hasta por 12 meses renovables",
                    "tope_financiamiento_o_subsidio_usd": 250,
                    "plazo_evaluacion_dias_habiles": 15,
                    "requisitos_elegibilidad": (
                        "Persona solicitante de entre 18 y 35 años que alquile vivienda única residencial.",
                        "Contrato de alquiler formalizable en el distrito correspondiente.",
                        "Ingresos individuales dentro del tope mensual fijado por el programa.",
                    ),
                    "pasos_postulacion": (
                        "Verificar el cumplimiento de edad e ingresos en la guía del Subsidio de Alquiler Joven.",
                        "Solicitar turno de verificación presencial en la oficina municipal de vivienda.",
                        "Dar seguimiento al expediente asignado mediante su identificador sintético VIV-XXXX.",
                    ),
                    "documentacion_no_pii": (
                        "Copia simple del modelo o borrador de contrato habitacional en ventanilla presencial.",
                        "Constancia de actividad laboral o de estudios regulares.",
                        "No comparta direcciones reales ni datos bancarios por este chat.",
                    ),
                }
            ),
            "mejoramiento_habitacional": MappingProxyType(
                {
                    "modalidad": "Mejoramiento Habitacional",
                    "descripcion": (
                        "Asistencia técnica y aporte para refacciones esenciales de cubierta, "
                        "instalaciones sanitarias, accesibilidad y eficiencia térmica."
                    ),
                    "tipo_apoyo": "Aporte simulado para materiales y mano de obra certificada",
                    "tope_financiamiento_o_subsidio_usd": 8000,
                    "plazo_evaluacion_dias_habiles": 20,
                    "requisitos_elegibilidad": (
                        "Vivienda única de ocupación permanente con necesidad de refacción estructural o sanitaria.",
                        "Disponibilidad para visita de relevamiento técnico municipal.",
                        "No haber recibido el mismo beneficio en los últimos 3 años.",
                    ),
                    "pasos_postulacion": (
                        "Revisar el alcance de mejoras cubiertas por Mejoramiento Habitacional.",
                        "Presentar nota de solicitud técnica en la oficina barrial de vivienda.",
                        "Coordinar la visita técnica de verificación cuando el expediente VIV-XXXX pase a preaprobado.",
                    ),
                    "documentacion_no_pii": (
                        "Croquis descriptivo de las refacciones necesarias (sin datos personales en chat).",
                        "Acreditación presencial de ocupación de vivienda única en ventanilla.",
                        "Presupuesto orientativo de materiales de referencia municipal.",
                    ),
                }
            ),
            "regularizacion_dominial": MappingProxyType(
                {
                    "modalidad": "Regularización Dominial",
                    "descripcion": (
                        "Acompañamiento administrativo y agrimensura pública para formalizar "
                        "títulos de propiedad en barrios incluidos en programas de regularización."
                    ),
                    "tipo_apoyo": "Gestión administrativa y mensura social subsidiada",
                    "tope_financiamiento_o_subsidio_usd": 3500,
                    "plazo_evaluacion_dias_habiles": 45,
                    "requisitos_elegibilidad": (
                        "Ocupación pacífica y continua de vivienda familiar en polígono habilitado.",
                        "Inmueble destinado exclusivamente a vivienda única residencial.",
                        "Aprobación previa del relevamiento catastral y social en sede oficial.",
                    ),
                    "pasos_postulacion": (
                        "Confirmar inclusión en la convocatoria de Regularización Dominial.",
                        "Agendar asesoramiento presencial en la Dirección de Tierras y Catastro.",
                        "Seguir las etapas de relevamiento técnico con el código VIV-XXXX.",
                    ),
                    "documentacion_no_pii": (
                        "Constancias presenciales de posesión y servicios (nunca enviar escrituras por chat).",
                        "Plano de mensura social tramitado junto al equipo técnico público.",
                        "Formulario de adhesión presencial en ventanilla de Catastro.",
                    ),
                }
            ),
        }
    )
)

_ALIAS_MODALIDADES_VIVIENDA: MappingProxyType[str, str] = MappingProxyType(
    {
        "primera vivienda social": "primera_vivienda_social",
        "primera vivienda": "primera_vivienda_social",
        "vivienda social": "primera_vivienda_social",
        "subsidio de alquiler joven": "subsidio_alquiler_joven",
        "subsidio alquiler joven": "subsidio_alquiler_joven",
        "alquiler joven": "subsidio_alquiler_joven",
        "subsidio de alquiler": "subsidio_alquiler_joven",
        "subsidio alquiler": "subsidio_alquiler_joven",
        "alquiler": "subsidio_alquiler_joven",
        "mejoramiento habitacional": "mejoramiento_habitacional",
        "mejoramiento": "mejoramiento_habitacional",
        "refaccion": "mejoramiento_habitacional",
        "mejora de vivienda": "mejoramiento_habitacional",
        "regularizacion dominial": "regularizacion_dominial",
        "regularizacion": "regularizacion_dominial",
        "escrituracion social": "regularizacion_dominial",
        "titulacion": "regularizacion_dominial",
    }
)

_TIPOS_OBRA_ORDEN: tuple[str, ...] = (
    "obra_menor",
    "ampliacion_residencial",
    "demolicion_parcial",
    "habilitacion_obra_nueva",
)

TIPOS_OBRA_DISPONIBLES: tuple[str, ...] = (
    "Obra Menor",
    "Ampliación Residencial",
    "Demolición Parcial",
    "Habilitación de Obra Nueva",
)

PERMISOS_OBRA_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "obra_menor": MappingProxyType(
                {
                    "tipo_obra": "Obra Menor",
                    "descripcion": (
                        "Refacciones interiores no estructurales, cambio de revestimientos, "
                        "reparación de cubierta liviana o cerramientos de hasta 30 m²."
                    ),
                    "requiere_profesional_matriculado": False,
                    "planos_requeridos": (
                        "Croquis acotado de planta y cortes simples de la intervención.",
                        "Memoria descriptiva breve de materiales y trabajos a ejecutar.",
                    ),
                    "tasa_municipal_simulada_usd": 45,
                    "plazo_aprobacion_dias_habiles": 5,
                    "vigencia_permiso_meses": 6,
                    "pasos_tramite": (
                        "Completar formulario municipal de aviso de Obra Menor sin ingresar PII por chat.",
                        "Adjuntar croquis acotado y memoria descriptiva en mesa de obras particulares.",
                        "Abonar la tasa municipal simulada y retirar la autorización habilitante.",
                    ),
                }
            ),
            "ampliacion_residencial": MappingProxyType(
                {
                    "tipo_obra": "Ampliación Residencial",
                    "descripcion": (
                        "Incorporación de nuevos ambientes o superficie cubierta adicional "
                        "sobre vivienda existente con intervención estructural."
                    ),
                    "requiere_profesional_matriculado": True,
                    "planos_requeridos": (
                        "Plano de arquitectura (planta, fachadas y cortes) firmado por profesional matriculado.",
                        "Plano de estructura y cálculo resistente visado.",
                        "Plano de instalaciones sanitarias y eléctricas proyectadas.",
                    ),
                    "tasa_municipal_simulada_usd": 180,
                    "plazo_aprobacion_dias_habiles": 15,
                    "vigencia_permiso_meses": 12,
                    "pasos_tramite": (
                        "Verificar indicadores urbanísticos mediante certificado de Uso de Suelo.",
                        "Presentar legajo de planos firmados por profesional matriculado.",
                        "Aguardar revisión técnica municipal y emitir permiso de obra.",
                    ),
                }
            ),
            "demolicion_parcial": MappingProxyType(
                {
                    "tipo_obra": "Demolición Parcial",
                    "descripcion": (
                        "Retiro controlado de muros, tabiques o sectores específicos de una "
                        "construcción preservando la estabilidad de linderos."
                    ),
                    "requiere_profesional_matriculado": True,
                    "planos_requeridos": (
                        "Plano de demolición señalando sectores a demoler y a conservar.",
                        "Plan de seguridad de obra, vallado perimetral y protección de medianeras.",
                        "Constancia de desconexión preventiva de servicios en el sector intervenido.",
                    ),
                    "tasa_municipal_simulada_usd": 140,
                    "plazo_aprobacion_dias_habiles": 10,
                    "vigencia_permiso_meses": 6,
                    "pasos_tramite": (
                        "Presentar plano de demolición y plan de seguridad firmado por responsable técnico.",
                        "Aprobar la inspección preventiva previa de condiciones de seguridad.",
                        "Ejecutar trabajos dentro del horario reglamentario con cartel de obra visible.",
                    ),
                }
            ),
            "habilitacion_obra_nueva": MappingProxyType(
                {
                    "tipo_obra": "Habilitación de Obra Nueva",
                    "descripcion": (
                        "Construcción integral de vivienda nueva desde cimientos bajo normativa "
                        "edilicia y código de planeamiento urbano vigente."
                    ),
                    "requiere_profesional_matriculado": True,
                    "planos_requeridos": (
                        "Plano general de arquitectura completo firmado por profesional matriculado.",
                        "Plano de cálculo estructural y estudio de suelos de referencia.",
                        "Planos de instalaciones eléctricas, sanitarias y prevención contra incendios.",
                        "Certificado catastral vigente de Uso de Suelo y Límites y Mensura.",
                    ),
                    "tasa_municipal_simulada_usd": 350,
                    "plazo_aprobacion_dias_habiles": 25,
                    "vigencia_permiso_meses": 24,
                    "pasos_tramite": (
                        "Tramitar certificado catastral de Uso de Suelo para la zona correspondiente.",
                        "Ingresar expediente técnico completo con firma de dirección de obra.",
                        "Superar evaluación urbanística y estructural para obtener código VIV-XXXX.",
                    ),
                }
            ),
        }
    )
)

_ALIAS_TIPOS_OBRA: MappingProxyType[str, str] = MappingProxyType(
    {
        "obra menor": "obra_menor",
        "reforma menor": "obra_menor",
        "refaccion menor": "obra_menor",
        "renovacion menor": "obra_menor",
        "ampliacion residencial": "ampliacion_residencial",
        "ampliacion": "ampliacion_residencial",
        "ampliacion de vivienda": "ampliacion_residencial",
        "demolicion parcial": "demolicion_parcial",
        "demolicion": "demolicion_parcial",
        "habilitacion de obra nueva": "habilitacion_obra_nueva",
        "habilitacion obra nueva": "habilitacion_obra_nueva",
        "obra nueva": "habilitacion_obra_nueva",
        "construccion nueva": "habilitacion_obra_nueva",
    }
)

ZONAS_CATASTRALES_DISPONIBLES: tuple[str, ...] = (
    "Zona Catastral Centro",
    "Zona Catastral Norte",
    "Zona Catastral Sur",
    "Zona Periurbana",
)

_ALIAS_ZONAS_CATASTRALES: MappingProxyType[str, str] = MappingProxyType(
    {
        "zona catastral centro": "Zona Catastral Centro",
        "catastral centro": "Zona Catastral Centro",
        "zona centro": "Zona Catastral Centro",
        "centro": "Zona Catastral Centro",
        "zona catastral norte": "Zona Catastral Norte",
        "catastral norte": "Zona Catastral Norte",
        "zona norte": "Zona Catastral Norte",
        "norte": "Zona Catastral Norte",
        "zona catastral sur": "Zona Catastral Sur",
        "catastral sur": "Zona Catastral Sur",
        "zona sur": "Zona Catastral Sur",
        "sur": "Zona Catastral Sur",
        "zona periurbana": "Zona Periurbana",
        "zona catastral periurbana": "Zona Periurbana",
        "periurbana": "Zona Periurbana",
        "periurbano": "Zona Periurbana",
    }
)

_OFICINAS_POR_ZONA: MappingProxyType[str, str] = MappingProxyType(
    {
        "Zona Catastral Centro": "Dirección General de Catastro — Delegación Central (sede sintética)",
        "Zona Catastral Norte": "Oficina Catastral Municipal Norte (sede sintética)",
        "Zona Catastral Sur": "Oficina Catastral Municipal Sur (sede sintética)",
        "Zona Periurbana": "Delegación de Catastro Rural y Periurbano (sede sintética)",
    }
)

_TIPOS_CERTIFICADO_ORDEN: tuple[str, ...] = (
    "valuacion_fiscal",
    "limites_y_mensura",
    "uso_de_suelo",
)

TIPOS_CERTIFICADO_DISPONIBLES: tuple[str, ...] = (
    "Valuación Fiscal",
    "Límites y Mensura",
    "Uso de Suelo",
)

CERTIFICADOS_CATASTRALES_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "valuacion_fiscal": MappingProxyType(
                {
                    "nombre_oficial": "Valuación Fiscal",
                    "descripcion": (
                        "Constancia orientativa del valor fiscal catastral de referencia "
                        "asignado a la zona sintética seleccionada."
                    ),
                    "arancel_simulado_usd": 20,
                    "plazo_entrega_dias_habiles": 3,
                    "vigencia_certificado_dias": 90,
                }
            ),
            "limites_y_mensura": MappingProxyType(
                {
                    "nombre_oficial": "Límites y Mensura",
                    "descripcion": (
                        "Certificado de antecedentes planimétricos, dimensiones perimetrales "
                        "y nomenclatura catastral sintética."
                    ),
                    "arancel_simulado_usd": 35,
                    "plazo_entrega_dias_habiles": 5,
                    "vigencia_certificado_dias": 180,
                }
            ),
            "uso_de_suelo": MappingProxyType(
                {
                    "nombre_oficial": "Uso de Suelo",
                    "descripcion": (
                        "Informe de zonificación urbanística, usos admitidos y factores de "
                        "ocupación aplicables a la zona catastral sintética."
                    ),
                    "arancel_simulado_usd": 25,
                    "plazo_entrega_dias_habiles": 4,
                    "vigencia_certificado_dias": 120,
                }
            ),
        }
    )
)

_ALIAS_TIPOS_CERTIFICADO: MappingProxyType[str, str] = MappingProxyType(
    {
        "valuacion fiscal": "valuacion_fiscal",
        "valuacion": "valuacion_fiscal",
        "valor fiscal": "valuacion_fiscal",
        "avaluo fiscal": "valuacion_fiscal",
        "limites y mensura": "limites_y_mensura",
        "limites": "limites_y_mensura",
        "mensura": "limites_y_mensura",
        "deslinde": "limites_y_mensura",
        "uso de suelo": "uso_de_suelo",
        "uso del suelo": "uso_de_suelo",
        "zonificacion": "uso_de_suelo",
    }
)

SOLICITUDES_VIVIENDA_SINTETICAS: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "VIV-1001": MappingProxyType(
                {
                    "tramite": "Primera Vivienda Social",
                    "zona_catastral": "Zona Catastral Centro",
                    "estado_solicitud": "Evaluación técnica en curso",
                    "fecha_ingreso": "2026-11-14",
                    "fecha_estimada_resolucion": "2026-12-12",
                    "siguiente_paso": (
                        "El equipo habitacional está realizando la evaluación técnica de "
                        "la solicitud VIV-1001; vuelva a consultar a partir del 2026-12-12."
                    ),
                    "documentos_pendientes": (),
                }
            ),
            "VIV-1002": MappingProxyType(
                {
                    "tramite": "Mejoramiento Habitacional",
                    "zona_catastral": "Zona Catastral Norte",
                    "estado_solicitud": "Preaprobado — Pendiente visita técnica",
                    "fecha_ingreso": "2026-11-10",
                    "fecha_estimada_resolucion": "2026-12-08",
                    "siguiente_paso": (
                        "La solicitud VIV-1002 se encuentra preaprobada. Confirme la "
                        "franja horaria de la visita técnica en la Oficina Municipal de "
                        "Vivienda indicando únicamente el código VIV-1002."
                    ),
                    "documentos_pendientes": (),
                }
            ),
            "VIV-1003": MappingProxyType(
                {
                    "tramite": "Certificado Catastral — Valuación Fiscal",
                    "zona_catastral": "Zona Catastral Sur",
                    "estado_solicitud": "Certificado catastral listo para descarga",
                    "fecha_ingreso": "2026-11-22",
                    "fecha_estimada_resolucion": "2026-11-26",
                    "siguiente_paso": (
                        "El certificado catastral correspondiente al expediente VIV-1003 "
                        "ya está emitido y listo para descarga en el portal oficial o "
                        "retiro en la Oficina Catastral Municipal Sur."
                    ),
                    "documentos_pendientes": (),
                }
            ),
            "VIV-1004": MappingProxyType(
                {
                    "tramite": "Permiso de Obra — Ampliación Residencial",
                    "zona_catastral": "Zona Periurbana",
                    "estado_solicitud": "Observado — Falta plano firmado",
                    "fecha_ingreso": "2026-11-19",
                    "fecha_estimada_resolucion": "Pendiente de subsanación técnica",
                    "siguiente_paso": (
                        "Presente el plano de arquitectura firmado por profesional "
                        "matriculado en la mesa de obras particulares referenciando el "
                        "código VIV-1004 para reanudar la aprobación."
                    ),
                    "documentos_pendientes": (
                        "Plano de arquitectura firmado por profesional matriculado",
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
    """Detects real PII, street addresses, deed numbers, or credentials with an O(1) slice bound."""
    muestra = texto[:_PII_SCAN_MAX_CHARS]
    return any(patron.search(muestra) for patron in _PII_PATTERNS)


def _resolver_modalidad_vivienda(modalidad: str) -> str | None:
    """Resolves a Spanish housing program modality alias to its canonical catalog key."""
    if not isinstance(modalidad, str):
        return None
    limpio = modalidad.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_MODALIDADES_VIVIENDA.get(_normalizar_clave(limpio))


def _resolver_tipo_obra(tipo_obra: str) -> str | None:
    """Resolves a Spanish building permit type alias to its canonical catalog key."""
    if not isinstance(tipo_obra, str):
        return None
    limpio = tipo_obra.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_TIPOS_OBRA.get(_normalizar_clave(limpio))


def _resolver_zona_catastral(zona_catastral: str) -> str | None:
    """Resolves a synthetic cadastral zone alias to its canonical zone name."""
    if not isinstance(zona_catastral, str):
        return None
    limpio = zona_catastral.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_ZONAS_CATASTRALES.get(_normalizar_clave(limpio))


def _resolver_tipo_certificado(tipo_certificado: str) -> str | None:
    """Resolves a cadastral certificate type alias to its canonical catalog key."""
    if not isinstance(tipo_certificado, str):
        return None
    limpio = tipo_certificado.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_TIPOS_CERTIFICADO.get(_normalizar_clave(limpio))


def _error_modalidad_no_reconocida() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported housing program modalities."""
    return {
        "estado": "error",
        "codigo_error": "MODALIDAD_VIVIENDA_NO_RECONOCIDA",
        "mensaje": (
            "No se reconoció la modalidad de programa de vivienda indicada. "
            "Seleccione una de las modalidades soportadas o deje el filtro vacío "
            "para listar los 4 programas vigentes."
        ),
        "modalidades_disponibles": list(MODALIDADES_VIVIENDA_DISPONIBLES),
    }


def _error_tipo_obra_no_reconocido() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported building permit types."""
    return {
        "estado": "error",
        "codigo_error": "TIPO_OBRA_NO_RECONOCIDO",
        "mensaje": (
            "No se reconoció el tipo de permiso de obra indicado. "
            "Indique uno de los tipos de obra municipales disponibles."
        ),
        "tipos_obra_disponibles": list(TIPOS_OBRA_DISPONIBLES),
    }


def _error_zona_catastral_no_valida() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported synthetic cadastral zones."""
    return {
        "estado": "error",
        "codigo_error": "ZONA_CATASTRAL_NO_VALIDA",
        "mensaje": (
            "La zona catastral indicada no es válida. Seleccione una de las zonas "
            "catastrales sintéticas disponibles sin ingresar domicilios reales."
        ),
        "zonas_disponibles": list(ZONAS_CATASTRALES_DISPONIBLES),
    }


def _error_tipo_certificado_no_valido() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported cadastral certificate types."""
    return {
        "estado": "error",
        "codigo_error": "TIPO_CERTIFICADO_NO_VALIDO",
        "mensaje": (
            "El tipo de certificado catastral indicado no es válido. "
            "Seleccione uno de los tipos de certificado disponibles."
        ),
        "tipos_certificado_disponibles": list(TIPOS_CERTIFICADO_DISPONIBLES),
    }


def _error_pii_no_permitido() -> dict[str, Any]:
    """Builds the standard Spanish Zero-PII rejection payload."""
    return {
        "estado": "error",
        "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
        "mensaje": (
            "Por seguridad y privacidad, no ingrese domicilios reales, números de "
            "escritura, datos bancarios hipotecarios ni datos personales (correo, "
            "teléfono o documento real). Utilice una zona catastral sintética y una "
            "referencia corta como CIUDADANO-DEMO."
        ),
        "zonas_disponibles": list(ZONAS_CATASTRALES_DISPONIBLES),
    }


def consultar_programas_vivienda(modalidad: str = "") -> dict[str, Any]:
    """Consulta programas públicos de vivienda social, requisitos y topes simulados.

    Args:
        modalidad: Filtro opcional de modalidad de vivienda usando únicamente el
            nombre canónico exacto: "Primera Vivienda Social",
            "Subsidio de Alquiler Joven", "Mejoramiento Habitacional",
            "Regularización Dominial", o "" para listar los 4 programas vigentes.

    Returns:
        Diccionario en español con los programas de vivienda encontrados, requisitos
        y pasos de postulación, o un error estructurado.
    """
    if not isinstance(modalidad, str):
        return _error_modalidad_no_reconocida()

    filtro_modalidad = ""
    if modalidad.strip():
        mod_key = _resolver_modalidad_vivienda(modalidad)
        if mod_key is None:
            return _error_modalidad_no_reconocida()
        filtro_modalidad = PROGRAMAS_VIVIENDA_CATALOGO[mod_key]["modalidad"]
        claves_a_mostrar: tuple[str, ...] = (mod_key,)
    else:
        claves_a_mostrar = _PROGRAMAS_VIVIENDA_ORDEN

    programas = [
        {
            "codigo_programa": key,
            "modalidad": PROGRAMAS_VIVIENDA_CATALOGO[key]["modalidad"],
            "descripcion": PROGRAMAS_VIVIENDA_CATALOGO[key]["descripcion"],
            "tipo_apoyo": PROGRAMAS_VIVIENDA_CATALOGO[key]["tipo_apoyo"],
            "tope_financiamiento_o_subsidio_usd": PROGRAMAS_VIVIENDA_CATALOGO[key][
                "tope_financiamiento_o_subsidio_usd"
            ],
            "plazo_evaluacion_dias_habiles": PROGRAMAS_VIVIENDA_CATALOGO[key][
                "plazo_evaluacion_dias_habiles"
            ],
            "requisitos_elegibilidad": list(
                PROGRAMAS_VIVIENDA_CATALOGO[key]["requisitos_elegibilidad"]
            ),
            "pasos_postulacion": list(
                PROGRAMAS_VIVIENDA_CATALOGO[key]["pasos_postulacion"]
            ),
            "documentacion_no_pii": list(
                PROGRAMAS_VIVIENDA_CATALOGO[key]["documentacion_no_pii"]
            ),
        }
        for key in claves_a_mostrar
    ]

    return {
        "estado": "ok",
        "filtro_modalidad": filtro_modalidad,
        "total_programas": len(programas),
        "programas": programas,
        "modalidades_disponibles": list(MODALIDADES_VIVIENDA_DISPONIBLES),
        "aviso_privacidad": _AVISO_PRIVACIDAD,
        "simulado": True,
    }


def consultar_requisitos_permiso_obra(tipo_obra: str) -> dict[str, Any]:
    """Consulta planos requeridos, tasas simuladas y plazos para permisos municipales de obra.

    Args:
        tipo_obra: Tipo de obra municipal usando únicamente el nombre canónico
            exacto: "Obra Menor", "Ampliación Residencial", "Demolición Parcial"
            o "Habilitación de Obra Nueva".

    Returns:
        Diccionario en español con planos requeridos, tasa municipal simulada,
        plazo de aprobación y pasos del trámite, o un error estructurado.
    """
    obra_key = _resolver_tipo_obra(tipo_obra)
    if obra_key is None:
        return _error_tipo_obra_no_reconocido()

    ficha = PERMISOS_OBRA_CATALOGO[obra_key]
    return {
        "estado": "ok",
        "codigo_tipo_obra": obra_key,
        "tipo_obra": ficha["tipo_obra"],
        "descripcion": ficha["descripcion"],
        "requiere_profesional_matriculado": ficha["requiere_profesional_matriculado"],
        "planos_requeridos": list(ficha["planos_requeridos"]),
        "tasa_municipal_simulada_usd": ficha["tasa_municipal_simulada_usd"],
        "plazo_aprobacion_dias_habiles": ficha["plazo_aprobacion_dias_habiles"],
        "vigencia_permiso_meses": ficha["vigencia_permiso_meses"],
        "pasos_tramite": list(ficha["pasos_tramite"]),
        "tipos_obra_disponibles": list(TIPOS_OBRA_DISPONIBLES),
        "aviso_privacidad": _AVISO_PRIVACIDAD,
        "simulado": True,
    }


def solicitar_certificado_catastral(
    zona_catastral: str,
    tipo_certificado: str,
    referencia_ciudadano: str = "CIUDADANO-DEMO",
) -> dict[str, Any]:
    """Registra una solicitud determinista de certificado catastral y emite SOLV-20261201-XXXX.

    Rechaza activamente domicilios reales, números de escritura, datos bancarios
    hipotecarios y otros datos personales (política Zero-PII).

    Args:
        zona_catastral: Zona catastral sintética usando únicamente el nombre
            canónico exacto: "Zona Catastral Centro", "Zona Catastral Norte",
            "Zona Catastral Sur" o "Zona Periurbana".
        tipo_certificado: Tipo de certificado catastral usando únicamente el
            nombre canónico exacto: "Valuación Fiscal", "Límites y Mensura"
            o "Uso de Suelo".
        referencia_ciudadano: Identificador sintético corto sin datos personales
            reales (por defecto "CIUDADANO-DEMO").

    Returns:
        Diccionario en español con el código determinista SOLV-20261201-XXXX,
        arancel simulado y plazo de entrega, o un error estructurado.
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

    if not isinstance(zona_catastral, str):
        return _error_zona_catastral_no_valida()
    if _contiene_pii_real(zona_catastral):
        return _error_pii_no_permitido()
    zona_canonica = _resolver_zona_catastral(zona_catastral)
    if zona_canonica is None:
        return _error_zona_catastral_no_valida()

    if not isinstance(tipo_certificado, str):
        return _error_tipo_certificado_no_valido()
    if _contiene_pii_real(tipo_certificado):
        return _error_pii_no_permitido()
    cert_key = _resolver_tipo_certificado(tipo_certificado)
    if cert_key is None:
        return _error_tipo_certificado_no_valido()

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
        return _error_pii_no_permitido()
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
    clave_hash = f"{zona_canonica}|{cert_key}|{ref_normalizada}"
    sufijo = hashlib.sha256(clave_hash.encode("utf-8")).hexdigest()[:4].upper()
    codigo_solicitud = f"SOLV-{_FECHA_REFERENCIA_SOLICITUD}-{sufijo}"

    ficha_cert = CERTIFICADOS_CATASTRALES_CATALOGO[cert_key]
    oficina = _OFICINAS_POR_ZONA[zona_canonica]

    return {
        "estado": "confirmado",
        "codigo_solicitud": codigo_solicitud,
        "zona_catastral": zona_canonica,
        "tipo_certificado": ficha_cert["nombre_oficial"],
        "descripcion_certificado": ficha_cert["descripcion"],
        "arancel_simulado_usd": ficha_cert["arancel_simulado_usd"],
        "plazo_entrega_dias_habiles": ficha_cert["plazo_entrega_dias_habiles"],
        "vigencia_certificado_dias": ficha_cert["vigencia_certificado_dias"],
        "fecha_referencia": _FECHA_REFERENCIA_ISO,
        "oficina_catastral": oficina,
        "referencia_ciudadano": ref_normalizada,
        "instrucciones": (
            f"Conserve el código {codigo_solicitud} para retirar o descargar el "
            f"certificado de {ficha_cert['nombre_oficial']} correspondiente a "
            f"{zona_canonica} en {oficina}. No se almacenan domicilios ni "
            "escrituras reales."
        ),
        "aviso_privacidad": _AVISO_PRIVACIDAD,
        "simulado": True,
    }


def consultar_estado_solicitud_vivienda(id_solicitud: str) -> dict[str, Any]:
    """Consulta el estado de un expediente sintético de vivienda o catastro (VIV-XXXX).

    Args:
        id_solicitud: Código identificador del expediente en formato VIV-XXXX
            (por ejemplo, "VIV-1001" o "VIV-1003").

    Returns:
        Diccionario en español con el estado, zona catastral y siguiente paso del
        expediente, o un error estructurado.
    """
    if not isinstance(id_solicitud, str):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_SOLICITUD_INVALIDO",
            "mensaje": (
                "El formato del identificador de solicitud no es válido. "
                "Utilice el formato VIV-XXXX (por ejemplo, VIV-1001)."
            ),
        }

    if _contiene_pii_real(id_solicitud):
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad, no ingrese datos personales reales (como correo electrónico, "
                "teléfono o número real de documento). Utilice únicamente un identificador "
                "sintético válido como CIUDADANO-DEMO."
            ),
        }
    limpio = id_solicitud.strip().upper()
    if len(limpio) > MAX_INPUT_LEN or not _SOLICITUD_ID_RE.match(limpio):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_SOLICITUD_INVALIDO",
            "mensaje": (
                "El formato del identificador de solicitud no es válido. "
                "Utilice el formato VIV-XXXX (por ejemplo, VIV-1001)."
            ),
        }

    registro = SOLICITUDES_VIVIENDA_SINTETICAS.get(limpio)
    if registro is None:
        return {
            "estado": "error",
            "codigo_error": "SOLICITUD_NO_ENCONTRADA",
            "mensaje": (
                f"No se encontró un expediente de vivienda o catastro registrado con "
                f"el código {limpio}. Verifique el identificador e inténtelo nuevamente."
            ),
        }

    return {
        "estado": "ok",
        "id_solicitud": limpio,
        "tramite": registro["tramite"],
        "zona_catastral": registro["zona_catastral"],
        "estado_solicitud": registro["estado_solicitud"],
        "fecha_ingreso": registro["fecha_ingreso"],
        "fecha_estimada_resolucion": registro["fecha_estimada_resolucion"],
        "siguiente_paso": registro["siguiente_paso"],
        "documentos_pendientes": list(registro["documentos_pendientes"]),
        "aviso_privacidad": _AVISO_PRIVACIDAD,
        "simulado": True,
    }
