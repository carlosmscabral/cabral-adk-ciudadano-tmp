"""Deterministic, pure, stateless Spanish mocked tools for ciudadano-documentos.

Covers official document requirements/fees/timelines, appointment availability,
deterministic SHA-256 appointment booking (`CITA-YYYYMMDD-XXXX`) with active PII
rejection, and synthetic procedure status lookup (`TRM-XXXX`). Zero real PII and
zero mutable module-level state.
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
_TRAMITE_ID_RE = re.compile(r"^TRM-[0-9]{4}$")

_PII_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Email addresses
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    # Brazilian CPF (NNN.NNN.NNN-NN)
    re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"),
    # Spanish DNI / NIE
    re.compile(r"\b(?:\d{8}[A-Za-z]|[XYZxyz]\d{7}[A-Za-z])\b"),
    # Long digit sequences (phones, cards, real national IDs)
    re.compile(r"(?:\d[\s.-]?){8,}"),
    # Bearer tokens or Google API keys
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{12,}", re.IGNORECASE),
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
)

_DOCUMENTOS_ORDEN: tuple[str, ...] = (
    "dni_cedula",
    "pasaporte",
    "acta_nacimiento",
    "licencia_conducir",
)

DOCUMENTOS_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = MappingProxyType(
    {
        "dni_cedula": MappingProxyType(
            {
                "nombre_oficial": "DNI / Cédula de Identidad",
                "tasa_usd": 15.0,
                "tasa_formateada": "15,00 USD (tarifa simulada)",
                "plazo_entrega": "5 días hábiles",
                "plazo_dias_habiles": 5,
                "vigencia": "10 años",
                "canal_entrega": "Retiro presencial en la sede seleccionada",
                "requisitos": (
                    "Comprobante de cita confirmada.",
                    "Copia simple del acta de nacimiento (para primera emisión) o documento anterior (para renovación).",
                    "Comprobante de pago de la tasa administrativa.",
                    "Toma presencial de fotografía y huellas biométricas en sede.",
                ),
            }
        ),
        "pasaporte": MappingProxyType(
            {
                "nombre_oficial": "Pasaporte",
                "tasa_usd": 85.0,
                "tasa_formateada": "85,00 USD (tarifa simulada)",
                "plazo_entrega": "7 días hábiles",
                "plazo_dias_habiles": 7,
                "vigencia": "10 años (adultos) / 5 años (menores)",
                "canal_entrega": "Retiro presencial en la sede seleccionada",
                "requisitos": (
                    "DNI o Cédula de Identidad vigente.",
                    "Comprobante de cita confirmada.",
                    "Comprobante de pago de la tasa de emisión.",
                    "Pasaporte anterior en caso de renovación (si se posee).",
                    "Captura biométrica presencial en sede.",
                ),
            }
        ),
        "acta_nacimiento": MappingProxyType(
            {
                "nombre_oficial": "Acta de Nacimiento",
                "tasa_usd": 8.0,
                "tasa_formateada": "8,00 USD (tarifa simulada)",
                "plazo_entrega": "2 días hábiles",
                "plazo_dias_habiles": 2,
                "vigencia": "Sin vencimiento (copia certificada válida por 6 meses para trámites)",
                "canal_entrega": "Retiro presencial en la sede seleccionada",
                "requisitos": (
                    "Datos registrales de referencia (año y sede de inscripción).",
                    "Comprobante de cita confirmada para retiro presencial o solicitud en ventanilla.",
                    "Comprobante de pago de la tasa de certificación.",
                    "Documento de identidad vigente del solicitante autorizado.",
                ),
            }
        ),
        "licencia_conducir": MappingProxyType(
            {
                "nombre_oficial": "Licencia de Conducir",
                "tasa_usd": 45.0,
                "tasa_formateada": "45,00 USD (tarifa simulada)",
                "plazo_entrega": "3 días hábiles",
                "plazo_dias_habiles": 3,
                "vigencia": "5 años",
                "canal_entrega": "Retiro presencial en la sede seleccionada",
                "requisitos": (
                    "DNI o Cédula de Identidad vigente.",
                    "Certificado de aptitud psicofísica vigente (emitido por centro habilitado).",
                    "Comprobante de aprobación del examen teórico-práctico (primera emisión) o licencia anterior (renovación).",
                    "Comprobante de cita confirmada y pago de tasa.",
                ),
            }
        ),
    }
)

_ALIAS_DOCUMENTOS: MappingProxyType[str, str] = MappingProxyType(
    {
        "dni": "dni_cedula",
        "cedula": "dni_cedula",
        "cedula de identidad": "dni_cedula",
        "dni cedula": "dni_cedula",
        "dni cedula de identidad": "dni_cedula",
        "documento nacional de identidad": "dni_cedula",
        "documento de identidad": "dni_cedula",
        "carnet de identidad": "dni_cedula",
        "pasaporte": "pasaporte",
        "pasaporte ordinario": "pasaporte",
        "pasaporte electronico": "pasaporte",
        "pasaporte ciudadano": "pasaporte",
        "acta": "acta_nacimiento",
        "acta de nacimiento": "acta_nacimiento",
        "partida de nacimiento": "acta_nacimiento",
        "certificado de nacimiento": "acta_nacimiento",
        "nacimiento": "acta_nacimiento",
        "licencia": "licencia_conducir",
        "licencia de conducir": "licencia_conducir",
        "licencia de manejo": "licencia_conducir",
        "carnet de conducir": "licencia_conducir",
        "registro de conducir": "licencia_conducir",
        "brevete": "licencia_conducir",
    }
)

SEDES_DISPONIBLES: tuple[str, ...] = ("Sede Central", "Sede Norte", "Sede Sur")

_ALIAS_SEDES: MappingProxyType[str, str] = MappingProxyType(
    {
        "central": "Sede Central",
        "sede central": "Sede Central",
        "norte": "Sede Norte",
        "sede norte": "Sede Norte",
        "sur": "Sede Sur",
        "sede sur": "Sede Sur",
    }
)

AGENDA_DISPONIBLE: MappingProxyType[
    str, MappingProxyType[str, MappingProxyType[str, tuple[str, ...]]]
] = MappingProxyType(
    {
        "dni_cedula": MappingProxyType(
            {
                "Sede Central": MappingProxyType(
                    {
                        "2026-12-01": ("09:00", "11:00", "14:30"),
                        "2026-12-02": ("10:00", "15:00"),
                    }
                ),
                "Sede Norte": MappingProxyType(
                    {
                        "2026-12-01": ("09:30", "13:00"),
                        "2026-12-03": ("10:30", "15:30"),
                    }
                ),
                "Sede Sur": MappingProxyType(
                    {
                        "2026-12-02": ("08:30", "11:30"),
                        "2026-12-03": ("14:00", "16:00"),
                    }
                ),
            }
        ),
        "pasaporte": MappingProxyType(
            {
                "Sede Central": MappingProxyType(
                    {
                        "2026-12-01": ("09:00", "12:00", "15:00"),
                        "2026-12-03": ("09:30", "14:00"),
                    }
                ),
                "Sede Norte": MappingProxyType(
                    {
                        "2026-12-02": ("10:00", "14:30"),
                        "2026-12-03": ("11:00",),
                    }
                ),
                "Sede Sur": MappingProxyType(
                    {
                        "2026-12-01": ("10:30", "16:00"),
                        "2026-12-02": ("13:30",),
                    }
                ),
            }
        ),
        "acta_nacimiento": MappingProxyType(
            {
                "Sede Central": MappingProxyType(
                    {
                        "2026-12-01": ("08:30", "11:00"),
                        "2026-12-02": ("09:00", "14:00"),
                    }
                ),
                "Sede Norte": MappingProxyType(
                    {
                        "2026-12-01": ("10:00",),
                        "2026-12-02": ("11:30", "15:00"),
                    }
                ),
                "Sede Sur": MappingProxyType(
                    {
                        "2026-12-02": ("09:30",),
                        "2026-12-03": ("10:00", "14:30"),
                    }
                ),
            }
        ),
        "licencia_conducir": MappingProxyType(
            {
                "Sede Central": MappingProxyType(
                    {
                        "2026-12-01": ("09:00", "13:30"),
                        "2026-12-03": ("09:00", "15:00"),
                    }
                ),
                "Sede Norte": MappingProxyType(
                    {
                        "2026-12-02": ("08:30", "12:00"),
                        "2026-12-03": ("14:00",),
                    }
                ),
                "Sede Sur": MappingProxyType(
                    {
                        "2026-12-01": ("11:00", "15:30"),
                        "2026-12-03": ("10:30",),
                    }
                ),
            }
        ),
    }
)

TRAMITES_SINTETICOS: MappingProxyType[str, MappingProxyType[str, Any]] = MappingProxyType(
    {
        "TRM-1001": MappingProxyType(
            {
                "documento": "DNI / Cédula de Identidad",
                "estado_tramite": "En revisión",
                "sede": "Sede Central",
                "fecha_solicitud": "2026-11-18",
                "fecha_estimada_entrega": "2026-11-28",
                "siguiente_paso": (
                    "Esperar la validación biométrica final y volver a consultar "
                    "con el código TRM-1001."
                ),
                "documentos_pendientes": (),
            }
        ),
        "TRM-1002": MappingProxyType(
            {
                "documento": "Pasaporte",
                "estado_tramite": "Listo para retiro",
                "sede": "Sede Norte",
                "fecha_solicitud": "2026-11-10",
                "fecha_estimada_entrega": "2026-11-24",
                "siguiente_paso": (
                    "Acudir a Sede Norte en horario de atención (08:30 a 16:30) "
                    "con su documento de identidad vigente y el comprobante del trámite TRM-1002."
                ),
                "documentos_pendientes": (),
            }
        ),
        "TRM-1003": MappingProxyType(
            {
                "documento": "Acta de Nacimiento",
                "estado_tramite": "Aprobado",
                "sede": "Sede Sur",
                "fecha_solicitud": "2026-11-22",
                "fecha_estimada_entrega": "2026-11-27",
                "siguiente_paso": (
                    "El acta fue aprobada y se encuentra en etapa de impresión certificada; "
                    "estará disponible para retiro en Sede Sur a partir del 2026-11-27."
                ),
                "documentos_pendientes": (),
            }
        ),
        "TRM-1004": MappingProxyType(
            {
                "documento": "Licencia de Conducir",
                "estado_tramite": "Requiere documentación adicional",
                "sede": "Sede Central",
                "fecha_solicitud": "2026-11-15",
                "fecha_estimada_entrega": "Pendiente de subsanación",
                "siguiente_paso": (
                    "Presentar el certificado de aptitud psicofísica actualizado en Sede Central "
                    "indicando el código TRM-1004 para reanudar la emisión."
                ),
                "documentos_pendientes": (
                    "Certificado de aptitud psicofísica vigente",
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
    """Detects common real PII or credential patterns (bounded to 512 chars)."""
    muestra = texto[:_PII_SCAN_MAX_CHARS]
    return any(patron.search(muestra) for patron in _PII_PATTERNS)


def _documentos_soportados_lista() -> list[str]:
    """Returns a fresh list of official Spanish document names."""
    return [DOCUMENTOS_CATALOGO[k]["nombre_oficial"] for k in _DOCUMENTOS_ORDEN]


def _resolver_documento(tipo_documento: str) -> str | None:
    """Resolves a Spanish document alias to its canonical catalog key."""
    if not isinstance(tipo_documento, str):
        return None
    limpio = tipo_documento.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_DOCUMENTOS.get(_normalizar_clave(limpio))


def _resolver_sede(sede: str) -> str | None:
    """Resolves a Spanish office alias to its canonical synthetic office name."""
    if not isinstance(sede, str):
        return None
    limpio = sede.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_SEDES.get(_normalizar_clave(limpio))


def _error_documento_no_reconocido() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported document types."""
    return {
        "estado": "error",
        "codigo_error": "DOCUMENTO_NO_RECONOCIDO",
        "mensaje": (
            "No se reconoció el tipo de documento solicitado. "
            "Indique uno de los documentos soportados."
        ),
        "documentos_soportados": _documentos_soportados_lista(),
    }


def _error_sede_no_valida() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported offices."""
    return {
        "estado": "error",
        "codigo_error": "SEDE_NO_VALIDA",
        "mensaje": (
            "La sede indicada no es válida. "
            "Seleccione una de las sedes disponibles."
        ),
        "sedes_disponibles": list(SEDES_DISPONIBLES),
    }


def _formatear_fechas_sede(
    fechas_map: MappingProxyType[str, tuple[str, ...]],
) -> list[dict[str, Any]]:
    """Converts immutable schedule mappings into freshly allocated JSON-ready dicts."""
    return [
        {"fecha": fecha, "horarios": list(horarios)}
        for fecha, horarios in fechas_map.items()
    ]


def consultar_requisitos_documento(tipo_documento: str) -> dict[str, Any]:
    """Consulta requisitos, tasa simulada, plazo de entrega y vigencia de un documento oficial.

    Args:
        tipo_documento: Nombre o alias del documento en español (por ejemplo:
            "DNI", "Cédula", "Pasaporte", "Acta de Nacimiento" o "Licencia de Conducir").

    Returns:
        Diccionario en español con los requisitos, tasa, plazo, vigencia o error estructurado.
    """
    doc_key = _resolver_documento(tipo_documento)
    if doc_key is None:
        return _error_documento_no_reconocido()

    ficha = DOCUMENTOS_CATALOGO[doc_key]
    return {
        "estado": "ok",
        "codigo_documento": doc_key,
        "documento": ficha["nombre_oficial"],
        "requisitos": list(ficha["requisitos"]),
        "tasa_usd": ficha["tasa_usd"],
        "tasa_formateada": ficha["tasa_formateada"],
        "plazo_entrega": ficha["plazo_entrega"],
        "plazo_dias_habiles": ficha["plazo_dias_habiles"],
        "vigencia": ficha["vigencia"],
        "canal_entrega": ficha["canal_entrega"],
        "aviso": (
            "Datos demostrativos deterministas; "
            "no sustituyen aranceles oficiales vigentes."
        ),
    }


def consultar_disponibilidad_citas(
    tipo_documento: str, sede: str = ""
) -> dict[str, Any]:
    """Consulta sedes, fechas y horarios disponibles para tramitar un documento oficial.

    Args:
        tipo_documento: Tipo de documento en español (DNI/Cédula, Pasaporte,
            Acta de Nacimiento o Licencia de Conducir).
        sede: Filtro opcional de sede ("Sede Central", "Sede Norte" o "Sede Sur").
            Si se omite o queda vacío, devuelve la disponibilidad de todas las sedes.

    Returns:
        Diccionario en español con la disponibilidad por sede o un error estructurado.
    """
    doc_key = _resolver_documento(tipo_documento)
    if doc_key is None:
        return _error_documento_no_reconocido()

    agenda_doc = AGENDA_DISPONIBLE[doc_key]
    filtro_sede = ""
    if isinstance(sede, str) and sede.strip():
        sede_canonica = _resolver_sede(sede)
        if sede_canonica is None:
            return _error_sede_no_valida()
        filtro_sede = sede_canonica
        sedes_a_mostrar: tuple[str, ...] = (sede_canonica,)
    elif not isinstance(sede, str):
        return _error_sede_no_valida()
    else:
        sedes_a_mostrar = SEDES_DISPONIBLES

    disponibilidad = [
        {
            "sede": nombre_sede,
            "fechas": _formatear_fechas_sede(agenda_doc[nombre_sede]),
        }
        for nombre_sede in sedes_a_mostrar
    ]

    return {
        "estado": "ok",
        "codigo_documento": doc_key,
        "documento": DOCUMENTOS_CATALOGO[doc_key]["nombre_oficial"],
        "filtro_sede": filtro_sede,
        "disponibilidad": disponibilidad,
        "sedes_disponibles": list(SEDES_DISPONIBLES),
    }


def agendar_cita_documento(
    tipo_documento: str,
    sede: str,
    fecha: str,
    horario: str,
    referencia_ciudadano: str = "CIUDADANO-DEMO",
) -> dict[str, Any]:
    """Agenda una cita simulada y genera un código determinista CITA-YYYYMMDD-XXXX.

    Rechaza activamente datos personales reales en `referencia_ciudadano` para cumplir
    la política Zero-PII.

    Args:
        tipo_documento: Documento oficial a tramitar en español ("DNI",
            "Cédula", "Pasaporte", "Acta de Nacimiento" o "Licencia de Conducir").
        sede: Sede de atención ("Sede Central", "Sede Norte" o "Sede Sur").
        fecha: Fecha de la cita en formato ISO YYYY-MM-DD.
        horario: Horario de la cita en formato 24 horas HH:MM.
        referencia_ciudadano: Identificador sintético corto sin datos personales reales
            (por defecto "CIUDADANO-DEMO").

    Returns:
        Diccionario en español con la confirmación de cita o un error estructurado.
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

    doc_key = _resolver_documento(tipo_documento)
    if doc_key is None:
        return _error_documento_no_reconocido()

    sede_canonica = _resolver_sede(sede)
    if sede_canonica is None:
        return _error_sede_no_valida()

    if not isinstance(fecha, str):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_FECHA_INVALIDO",
            "mensaje": "El formato de fecha no es válido. Utilice el formato AAAA-MM-DD (por ejemplo, 2026-12-01).",
        }
    fecha_limpia = fecha.strip()
    if len(fecha_limpia) > MAX_INPUT_LEN or not _FECHA_RE.match(fecha_limpia):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_FECHA_INVALIDO",
            "mensaje": "El formato de fecha no es válido. Utilice el formato AAAA-MM-DD (por ejemplo, 2026-12-01).",
        }
    try:
        datetime.date.fromisoformat(fecha_limpia)
    except ValueError:
        return {
            "estado": "error",
            "codigo_error": "FORMATO_FECHA_INVALIDO",
            "mensaje": "La fecha indicada no corresponde a una fecha de calendario válida. Utilice AAAA-MM-DD.",
        }

    if not isinstance(horario, str):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_HORARIO_INVALIDO",
            "mensaje": "El formato de horario no es válido. Utilice el formato 24 horas HH:MM (por ejemplo, 09:00).",
        }
    horario_limpio = horario.strip()
    if len(horario_limpio) > MAX_INPUT_LEN or not _HORARIO_RE.match(horario_limpio):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_HORARIO_INVALIDO",
            "mensaje": "El formato de horario no es válido. Utilice el formato 24 horas HH:MM (por ejemplo, 09:00).",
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
                "Por seguridad, no ingrese datos personales reales (como correo electrónico, "
                "teléfono o número real de documento). Utilice una referencia sintética como CIUDADANO-DEMO."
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

    agenda_sede = AGENDA_DISPONIBLE[doc_key][sede_canonica]
    horarios_fecha = agenda_sede.get(fecha_limpia, ())
    if horario_limpio not in horarios_fecha:
        return {
            "estado": "error",
            "codigo_error": "HORARIO_NO_DISPONIBLE",
            "mensaje": (
                f"El horario {horario_limpio} del {fecha_limpia} no está disponible "
                f"para {DOCUMENTOS_CATALOGO[doc_key]['nombre_oficial']} en {sede_canonica}."
            ),
            "horarios_disponibles_en_sede": _formatear_fechas_sede(agenda_sede),
        }

    ref_normalizada = ref_limpia.upper()
    clave_hash = (
        f"{doc_key}|{sede_canonica}|{fecha_limpia}|{horario_limpio}|{ref_normalizada}"
    )
    sufijo = hashlib.sha256(clave_hash.encode("utf-8")).hexdigest()[:4].upper()
    codigo_confirmacion = f"CITA-{fecha_limpia.replace('-', '')}-{sufijo}"

    return {
        "estado": "confirmada",
        "codigo_confirmacion": codigo_confirmacion,
        "documento": DOCUMENTOS_CATALOGO[doc_key]["nombre_oficial"],
        "sede": sede_canonica,
        "fecha": fecha_limpia,
        "horario": horario_limpio,
        "referencia_ciudadano": ref_normalizada,
        "instrucciones": (
            f"Preséntese 15 minutos antes en {sede_canonica} con su código de confirmación "
            "y los requisitos correspondientes. No se almacenan datos personales reales."
        ),
        "simulado": True,
    }


def consultar_estado_tramite(id_tramite: str) -> dict[str, Any]:
    """Consulta el estado de un trámite sintético mediante su identificador TRM-XXXX.

    Args:
        id_tramite: Código identificador del trámite en formato TRM-XXXX
            (por ejemplo, "TRM-1001" o "TRM-1002").

    Returns:
        Diccionario en español con el estado y siguiente paso del trámite o error estructurado.
    """
    if not isinstance(id_tramite, str):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_TRAMITE_INVALIDO",
            "mensaje": (
                "El formato del identificador de trámite no es válido. "
                "Utilice el formato TRM-XXXX (por ejemplo, TRM-1001)."
            ),
        }

    if _contiene_pii_real(id_tramite):
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad, no ingrese datos personales reales (como correo electrónico, "
                "teléfono o número real de documento). Utilice únicamente un identificador "
                "sintético válido como CIUDADANO-DEMO."
            ),
        }
    limpio = id_tramite.strip().upper()
    if len(limpio) > MAX_INPUT_LEN or not _TRAMITE_ID_RE.match(limpio):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_TRAMITE_INVALIDO",
            "mensaje": (
                "El formato del identificador de trámite no es válido. "
                "Utilice el formato TRM-XXXX (por ejemplo, TRM-1001)."
            ),
        }

    registro = TRAMITES_SINTETICOS.get(limpio)
    if registro is None:
        return {
            "estado": "error",
            "codigo_error": "TRAMITE_NO_ENCONTRADO",
            "mensaje": (
                f"No se encontró un trámite registrado con el código {limpio}. "
                "Verifique el identificador e inténtelo nuevamente."
            ),
        }

    return {
        "estado": "ok",
        "id_tramite": limpio,
        "documento": registro["documento"],
        "estado_tramite": registro["estado_tramite"],
        "sede": registro["sede"],
        "fecha_solicitud": registro["fecha_solicitud"],
        "fecha_estimada_entrega": registro["fecha_estimada_entrega"],
        "siguiente_paso": registro["siguiente_paso"],
        "documentos_pendientes": list(registro["documentos_pendientes"]),
        "simulado": True,
    }
