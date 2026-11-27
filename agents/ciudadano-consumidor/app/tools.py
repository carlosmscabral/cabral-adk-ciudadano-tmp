"""Deterministic, pure, stateless Spanish mocked tools for ciudadano-consumidor.

Covers consumer protection rights catalog, free administrative mediation
prerequisites, deterministic SHA-256 complaint registration (`REC-20261201-XXXX`)
with active Zero-PII / credit-card / invoice-number rejection across all user
inputs, and synthetic mediation case status lookup (`CON-XXXX`). Zero real PII
and zero mutable runtime state.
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
_MIN_RUBRO_LEN = 3
_MIN_RESUMEN_LEN = 8
_PII_SCAN_MAX_CHARS = 512

_FECHA_REFERENCIA_RECLAMO = "20261201"
_FECHA_REFERENCIA_ISO = "2026-12-01"

_RECLAMO_ID_RE = re.compile(r"^CON-[0-9]{4}$")

_PII_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Email addresses
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    # Brazilian CPF (NNN.NNN.NNN-NN)
    re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"),
    # Spanish DNI / NIE
    re.compile(r"\b(?:\d{8}[A-Za-z]|[XYZxyz]\d{7}[A-Za-z])\b"),
    # Credit/debit card numbers, phones, national IDs, bank accounts (8+ digits)
    re.compile(r"(?:\d[\s.-]?){8,}"),
    # Real invoice or receipt numbers containing structured numeric IDs
    re.compile(
        r"\b(?:factura|boleta|comprobante|recibo|ticket)\s*(?:n[°º]?|nro\.?|num\.?|#)?\s*[A-Za-z]?-?\d{4,}\b",
        re.IGNORECASE,
    ),
    # Bearer tokens or Google API keys
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{12,}", re.IGNORECASE),
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
)

_AVISO_ALCANCE_LEGAL = (
    "Este asistente brinda orientación demostrativa sobre defensa del consumidor y "
    "mediación administrativa gratuita: no reemplaza patrocinio letrado ni brinda "
    "representación judicial vinculante. Nunca comparta números de tarjetas bancarias, "
    "facturas reales con PII ni datos de contacto personales en este canal."
)

_CATEGORIAS_ORDEN: tuple[str, ...] = (
    "garantia_legal_reparaciones",
    "facturacion_indebida_servicios",
    "telecomunicaciones_internet",
    "comercio_electronico_retracto",
)

DERECHOS_CONSUMIDOR_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "garantia_legal_reparaciones": MappingProxyType(
                {
                    "nombre_oficial": "Garantía Legal y Reparaciones",
                    "plazo_legal_simulado": (
                        "6 meses para bienes muebles nuevos y 3 meses para bienes usados "
                        "desde la entrega efectiva (plazo demostrativo)."
                    ),
                    "derecho_retracto": (
                        "En compras presenciales no aplica retracto automático sin falla, "
                        "pero sí garantía legal obligatoria ante defectos de fabricación o "
                        "reparación insatisfactoria."
                    ),
                    "alcance_derechos": (
                        "Cubre defectos de fabricación, fallas de funcionamiento y demoras "
                        "injustificadas en servicio técnico oficial; si la reparación no "
                        "resulta satisfactoria, el consumidor puede solicitar sustitución "
                        "del bien, devolución del importe o quita proporcional."
                    ),
                    "evidencia_recomendada": (
                        "Conservar copia del comprobante de compra y constancia de garantía "
                        "para presentar solo en la mesa oficial (ocultando datos bancarios).",
                        "Guardar número de orden de servicio técnico o fechas de ingreso "
                        "del producto a reparación.",
                        "No compartir números de tarjeta, facturas reales con PII ni datos "
                        "de contacto personales en este chat.",
                    ),
                    "canales_reclamo": (
                        "Reclamo previo ante el servicio de atención al cliente del proveedor.",
                        "Solicitud de conciliación administrativa gratuita en Defensa del Consumidor.",
                    ),
                    "ventana_estimada_audiencia": (
                        "Entre 8 y 12 días hábiles desde la notificación al proveedor (simulado)."
                    ),
                }
            ),
            "facturacion_indebida_servicios": MappingProxyType(
                {
                    "nombre_oficial": "Facturación Indebida y Servicios",
                    "plazo_legal_simulado": (
                        "30 días corridos desde la emisión del resumen o factura para "
                        "impugnar cargos duplicados o no contratados (plazo demostrativo)."
                    ),
                    "derecho_retracto": (
                        "Los servicios contratados a distancia cuentan con 10 días corridos "
                        "para revocar la aceptación sin penalidad ni gastos de baja."
                    ),
                    "alcance_derechos": (
                        "Protege frente a cobros duplicados, recargos no informados, "
                        "suscripciones activadas sin consentimiento expreso y aumentos "
                        "tarifarios sin aviso previo."
                    ),
                    "evidencia_recomendada": (
                        "Resguardar copia del resumen donde figura el cargo cuestionado "
                        "tachando números de tarjeta y datos personales sensibles.",
                        "Conservar el número de gestión o constancia del reclamo efectuado "
                        "ante la empresa prestadora.",
                        "No ingresar números de tarjeta ni números de factura reales en este canal.",
                    ),
                    "canales_reclamo": (
                        "Impugnación formal del cargo ante el proveedor solicitando nota de crédito.",
                        "Apertura gratuita de instancia de mediación administrativa de consumo.",
                    ),
                    "ventana_estimada_audiencia": (
                        "Entre 7 y 10 días hábiles desde la notificación al proveedor (simulado)."
                    ),
                }
            ),
            "telecomunicaciones_internet": MappingProxyType(
                {
                    "nombre_oficial": "Telecomunicaciones e Internet",
                    "plazo_legal_simulado": (
                        "15 días corridos para reclamar cortes prolongados, incumplimiento "
                        "de velocidad contratada o solicitudes de baja no procesadas "
                        "(plazo demostrativo)."
                    ),
                    "derecho_retracto": (
                        "Las altas telefónicas o digitales de planes de telefonía e internet "
                        "admiten revocación gratuita dentro de los 10 días corridos desde "
                        "la contratación o instalación."
                    ),
                    "alcance_derechos": (
                        "Garantiza la baja por el mismo medio de contratación sin cargos "
                        "ocultos, el descuento proporcional por interrupciones prolongadas "
                        "y la información clara sobre promociones y tarifas."
                    ),
                    "evidencia_recomendada": (
                        "Anotar el número de gestión de baja o reclamo técnico otorgado "
                        "por la operadora.",
                        "Registrar fechas y horas de interrupción del servicio sin incluir "
                        "domicilios particulares ni teléfonos personales en el chat.",
                        "Conservar condiciones promocionales publicadas al contratar.",
                    ),
                    "canales_reclamo": (
                        "Reclamo técnico o solicitud de baja ante la empresa prestadora.",
                        "Conciliación gratuita de Defensa del Consumidor ante incumplimiento.",
                    ),
                    "ventana_estimada_audiencia": (
                        "Entre 6 y 10 días hábiles desde la notificación al proveedor (simulado)."
                    ),
                }
            ),
            "comercio_electronico_retracto": MappingProxyType(
                {
                    "nombre_oficial": "Comercio Electrónico y Retracto",
                    "plazo_legal_simulado": (
                        "10 días corridos desde la entrega del producto o la celebración "
                        "del contrato a distancia para ejercer el derecho de retracto sin "
                        "expresión de causa ni penalidad (plazo demostrativo)."
                    ),
                    "derecho_retracto": (
                        "Derecho de arrepentimiento y devolución gratuita dentro de los "
                        "10 días corridos en compras online; el costo de devolución corre "
                        "por cuenta del proveedor y corresponde el reintegro íntegro del pago."
                    ),
                    "alcance_derechos": (
                        "Cubre incumplimientos de entrega, productos distintos a lo "
                        "publicado, demoras en reintegros tras cancelación y ejercicio del "
                        "botón de arrepentimiento en tiendas digitales."
                    ),
                    "evidencia_recomendada": (
                        "Guardar captura de la publicación, oferta de precio y confirmación "
                        "de compra ocultando datos bancarios y domicilio personal.",
                        "Conservar constancia de la solicitud de retracto o cancelación "
                        "realizada dentro del plazo de 10 días corridos.",
                        "Nunca compartir números de tarjeta de crédito ni facturas reales "
                        "con PII en este asistente.",
                    ),
                    "canales_reclamo": (
                        "Uso del botón de arrepentimiento o canal de soporte de la tienda online.",
                        "Registro de reclamo y mediación administrativa gratuita si no se reintegra.",
                    ),
                    "ventana_estimada_audiencia": (
                        "Entre 5 y 10 días hábiles desde la notificación al proveedor (simulado)."
                    ),
                }
            ),
        }
    )
)

CATEGORIAS_CONSUMIDOR_DISPONIBLES: tuple[str, ...] = tuple(
    DERECHOS_CONSUMIDOR_CATALOGO[k]["nombre_oficial"] for k in _CATEGORIAS_ORDEN
)

TIPOS_CONFLICTO_DISPONIBLES: tuple[str, ...] = CATEGORIAS_CONSUMIDOR_DISPONIBLES

MEDIACION_REQUISITOS_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "garantia_legal_reparaciones": MappingProxyType(
                {
                    "nombre_oficial": "Garantía Legal y Reparaciones",
                    "mediacion_gratuita": True,
                    "costo_ciudadano": (
                        "Gratuito ($0 — instancia administrativa de conciliación sin costo "
                        "para el consumidor)."
                    ),
                    "patrocinio_letrado_obligatorio": False,
                    "pasos_conciliacion": (
                        "1. Verificar el reclamo previo ante el comercio o servicio técnico.",
                        "2. Registrar el reclamo administrativo con resumen sintético del defecto.",
                        "3. Notificación formal al proveedor y traslado de la pretensión (cambio, reparación o reintegro).",
                        "4. Audiencia virtual gratuita de conciliación con mediador oficial.",
                        "5. Homologación del acuerdo o emisión de constancia de cierre sin acuerdo.",
                    ),
                    "plazo_estimado_notificacion_dias_habiles": 5,
                    "plazo_estimado_audiencia_dias_habiles": 12,
                    "plazo_estimado_resolucion": (
                        "Notificación en hasta 5 días hábiles y audiencia virtual dentro de "
                        "los 12 días hábiles posteriores (simulado)."
                    ),
                    "documentacion_sin_pii_sugerida": (
                        "Copia del comprobante de compra con datos bancarios ocultos (presentar solo en el portal oficial).",
                        "Constancia o detalle de las fechas de ingreso a servicio técnico.",
                        "Descripción objetiva de la falla y solución pretendida (reparación, reemplazo o devolución).",
                    ),
                }
            ),
            "facturacion_indebida_servicios": MappingProxyType(
                {
                    "nombre_oficial": "Facturación Indebida y Servicios",
                    "mediacion_gratuita": True,
                    "costo_ciudadano": (
                        "Gratuito ($0 — instancia administrativa de conciliación sin costo "
                        "para el consumidor)."
                    ),
                    "patrocinio_letrado_obligatorio": False,
                    "pasos_conciliacion": (
                        "1. Identificar el período y concepto del cargo cuestionado sin divulgar datos bancarios.",
                        "2. Registrar el reclamo de conciliación administrativa gratuita.",
                        "3. Notificación al prestador del servicio para respuesta y propuesta de ajuste.",
                        "4. Audiencia de conciliación virtual gratuita para pactar nota de crédito o devolución.",
                        "5. Firma y homologación administrativa del acuerdo.",
                    ),
                    "plazo_estimado_notificacion_dias_habiles": 4,
                    "plazo_estimado_audiencia_dias_habiles": 10,
                    "plazo_estimado_resolucion": (
                        "Notificación en hasta 4 días hábiles y audiencia virtual dentro de "
                        "los 10 días hábiles posteriores (simulado)."
                    ),
                    "documentacion_sin_pii_sugerida": (
                        "Resumen del servicio con número de tarjeta y datos personales censurados (solo en mesa oficial).",
                        "Constancia del reclamo previo ante el prestador.",
                        "Detalle del monto o concepto impugnado.",
                    ),
                }
            ),
            "telecomunicaciones_internet": MappingProxyType(
                {
                    "nombre_oficial": "Telecomunicaciones e Internet",
                    "mediacion_gratuita": True,
                    "costo_ciudadano": (
                        "Gratuito ($0 — instancia administrativa de conciliación sin costo "
                        "para el consumidor)."
                    ),
                    "patrocinio_letrado_obligatorio": False,
                    "pasos_conciliacion": (
                        "1. Reunir constancia del pedido de baja o número de reclamo técnico ante la operadora.",
                        "2. Iniciar la solicitud de mediación administrativa gratuita.",
                        "3. Notificación a la empresa de telecomunicaciones para descargo.",
                        "4. Audiencia de conciliación virtual gratuita para confirmar baja, bonificación o reintegro.",
                        "5. Homologación del acuerdo y verificación de cumplimiento.",
                    ),
                    "plazo_estimado_notificacion_dias_habiles": 4,
                    "plazo_estimado_audiencia_dias_habiles": 10,
                    "plazo_estimado_resolucion": (
                        "Notificación en hasta 4 días hábiles y audiencia virtual dentro de "
                        "los 10 días hábiles posteriores (simulado)."
                    ),
                    "documentacion_sin_pii_sugerida": (
                        "Constancia de solicitud de baja o reclamo previo ante la operadora (sin teléfonos personales en este chat).",
                        "Condiciones del plan o promoción vigente al momento del alta.",
                        "Resumen sintético del incumplimiento técnico o comercial.",
                    ),
                }
            ),
            "comercio_electronico_retracto": MappingProxyType(
                {
                    "nombre_oficial": "Comercio Electrónico y Retracto",
                    "mediacion_gratuita": True,
                    "costo_ciudadano": (
                        "Gratuito ($0 — instancia administrativa de conciliación sin costo "
                        "para el consumidor)."
                    ),
                    "patrocinio_letrado_obligatorio": False,
                    "pasos_conciliacion": (
                        "1. Ejercer el derecho de retracto o reclamo por incumplimiento ante la tienda online.",
                        "2. Registrar el reclamo en la plataforma de conciliación gratuita.",
                        "3. Notificación al comercio electrónico y plataforma intermediaria.",
                        "4. Audiencia virtual gratuita para acordar reintegro íntegro o entrega efectiva.",
                        "5. Homologación del acuerdo conciliatorio.",
                    ),
                    "plazo_estimado_notificacion_dias_habiles": 3,
                    "plazo_estimado_audiencia_dias_habiles": 10,
                    "plazo_estimado_resolucion": (
                        "Notificación en hasta 3 días hábiles y audiencia virtual dentro de "
                        "los 10 días hábiles posteriores (simulado)."
                    ),
                    "documentacion_sin_pii_sugerida": (
                        "Captura de la oferta publicada y confirmación de pedido con datos bancarios ocultos (solo en mesa oficial).",
                        "Constancia del pedido de retracto o cancelación dentro de los 10 días corridos.",
                        "Detalle sintético de la demora en entrega o devolución del importe.",
                    ),
                }
            ),
        }
    )
)

_ALIAS_CATEGORIAS: MappingProxyType[str, str] = MappingProxyType(
    {
        "garantia legal y reparaciones": "garantia_legal_reparaciones",
        "garantia legal": "garantia_legal_reparaciones",
        "garantia": "garantia_legal_reparaciones",
        "reparaciones": "garantia_legal_reparaciones",
        "reparacion": "garantia_legal_reparaciones",
        "producto defectuoso": "garantia_legal_reparaciones",
        "facturacion indebida y servicios": "facturacion_indebida_servicios",
        "facturacion indebida": "facturacion_indebida_servicios",
        "facturacion": "facturacion_indebida_servicios",
        "cobro indebido": "facturacion_indebida_servicios",
        "cobros indebidos": "facturacion_indebida_servicios",
        "servicios": "facturacion_indebida_servicios",
        "telecomunicaciones e internet": "telecomunicaciones_internet",
        "telecomunicaciones": "telecomunicaciones_internet",
        "internet": "telecomunicaciones_internet",
        "telefonia": "telecomunicaciones_internet",
        "celular": "telecomunicaciones_internet",
        "comercio electronico y retracto": "comercio_electronico_retracto",
        "comercio electronico": "comercio_electronico_retracto",
        "ecommerce": "comercio_electronico_retracto",
        "e commerce": "comercio_electronico_retracto",
        "retracto": "comercio_electronico_retracto",
        "derecho de retracto": "comercio_electronico_retracto",
        "compra online": "comercio_electronico_retracto",
        "compras online": "comercio_electronico_retracto",
        "arrepentimiento": "comercio_electronico_retracto",
    }
)

_ALIAS_TIPOS_CONFLICTO: MappingProxyType[str, str] = _ALIAS_CATEGORIAS

RECLAMOS_SINTETICOS: MappingProxyType[str, MappingProxyType[str, Any]] = MappingProxyType(
    {
        "CON-1001": MappingProxyType(
            {
                "categoria": "Garantía Legal y Reparaciones",
                "rubro_comercio": "Electrodomésticos y Tecnología (comercio sintético)",
                "estado_reclamo": "Notificado al proveedor",
                "fecha_apertura": "2026-11-22",
                "proxima_instancia": "Descargo del proveedor previsto hasta el 2026-12-03",
                "siguiente_paso": (
                    "El proveedor fue notificado del expediente CON-1001 y dispone hasta "
                    "el 2026-12-03 para presentar una propuesta de reparación o reemplazo "
                    "en garantía."
                ),
            }
        ),
        "CON-1002": MappingProxyType(
            {
                "categoria": "Comercio Electrónico y Retracto",
                "rubro_comercio": "Tienda Online de Indumentaria (comercio sintético)",
                "estado_reclamo": "Audiencia de conciliación programada",
                "fecha_apertura": "2026-11-18",
                "proxima_instancia": "Audiencia virtual gratuita el 2026-12-05 a las 10:30",
                "siguiente_paso": (
                    "La audiencia de conciliación gratuita para CON-1002 está programada "
                    "para el 2026-12-05 a las 10:30 en modalidad virtual. Conserve su "
                    "código de expediente sin compartir números de tarjetas bancarias."
                ),
            }
        ),
        "CON-1003": MappingProxyType(
            {
                "categoria": "Telecomunicaciones e Internet",
                "rubro_comercio": "Proveedor de Internet Residencial (comercio sintético)",
                "estado_reclamo": "Acuerdo homologado",
                "fecha_apertura": "2026-11-05",
                "proxima_instancia": "Cumplimiento del acuerdo verificado el 2026-11-24",
                "siguiente_paso": (
                    "El acuerdo conciliatorio del expediente CON-1003 fue homologado el "
                    "2026-11-24 con nota de crédito por facturación indebida y baja "
                    "confirmada sin penalidad."
                ),
            }
        ),
        "CON-1004": MappingProxyType(
            {
                "categoria": "Facturación Indebida y Servicios",
                "rubro_comercio": "Servicios de Suscripción Digital (comercio sintético)",
                "estado_reclamo": "Requiere comprobante de compra",
                "fecha_apertura": "2026-11-25",
                "proxima_instancia": "Presentación de constancia de operación hasta el 2026-12-08",
                "siguiente_paso": (
                    "Para continuar con el expediente CON-1004 se requiere adjuntar en la "
                    "mesa oficial una copia del comprobante de compra con datos bancarios "
                    "ocultos antes del 2026-12-08 (no envíe tarjetas ni facturas en este chat)."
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
    """Detects real PII, credit card numbers, or invoice IDs with an internal O(1) slice bound."""
    muestra = texto[:_PII_SCAN_MAX_CHARS]
    return any(patron.search(muestra) for patron in _PII_PATTERNS)


def _resolver_categoria(categoria: str) -> str | None:
    """Resolves a Spanish consumer-rights category alias to its canonical key."""
    if not isinstance(categoria, str):
        return None
    limpio = categoria.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_CATEGORIAS.get(_normalizar_clave(limpio))


def _resolver_tipo_conflicto(tipo_conflicto: str) -> str | None:
    """Resolves a Spanish mediation conflict type alias to its canonical key."""
    if not isinstance(tipo_conflicto, str):
        return None
    limpio = tipo_conflicto.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_TIPOS_CONFLICTO.get(_normalizar_clave(limpio))


def _error_categoria_no_reconocida() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported consumer categories."""
    return {
        "estado": "error",
        "codigo_error": "CATEGORIA_CONSUMIDOR_NO_RECONOCIDA",
        "mensaje": (
            "No se reconoció la categoría de defensa del consumidor solicitada. "
            "Seleccione una de las categorías disponibles."
        ),
        "categorias_disponibles": list(CATEGORIAS_CONSUMIDOR_DISPONIBLES),
    }


def _error_tipo_conflicto_no_reconocido() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported mediation conflict types."""
    return {
        "estado": "error",
        "codigo_error": "TIPO_CONFLICTO_NO_RECONOCIDO",
        "mensaje": (
            "No se reconoció el tipo de conflicto indicado para mediación. "
            "Seleccione uno de los tipos de conflicto disponibles."
        ),
        "tipos_conflicto_disponibles": list(TIPOS_CONFLICTO_DISPONIBLES),
    }


def _error_dato_personal_no_permitido() -> dict[str, Any]:
    """Builds the standard Spanish error payload when PII, cards, or real invoices are detected."""
    return {
        "estado": "error",
        "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
        "mensaje": (
            "Por seguridad, no ingrese números de tarjetas bancarias, números de "
            "facturas reales con PII, teléfonos, correos electrónicos ni documentos "
            "personales. Utilice únicamente una descripción sintética sin datos "
            "personales y la referencia CIUDADANO-DEMO."
        ),
    }


def consultar_derechos_consumidor(categoria: str = "") -> dict[str, Any]:
    """Consulta derechos del consumidor, plazos legales simulados, retracto y evidencia recomendada.

    Args:
        categoria: Filtro opcional usando el nombre canónico de la categoría:
            "Garantía Legal y Reparaciones", "Facturación Indebida y Servicios",
            "Telecomunicaciones e Internet", "Comercio Electrónico y Retracto", o
            "" para listar las 4 categorías disponibles.

    Returns:
        Diccionario en español con los derechos, plazos simulados, derecho de
        retracto y evidencia recomendada, o un error estructurado.
    """
    if not isinstance(categoria, str):
        return _error_categoria_no_reconocida()

    limpio = categoria.strip()
    if len(limpio) > MAX_INPUT_LEN:
        return _error_categoria_no_reconocida()

    filtro_aplicado = ""
    if not limpio:
        claves = _CATEGORIAS_ORDEN
    else:
        cat_key = _resolver_categoria(limpio)
        if cat_key is None:
            return _error_categoria_no_reconocida()
        filtro_aplicado = DERECHOS_CONSUMIDOR_CATALOGO[cat_key]["nombre_oficial"]
        claves = (cat_key,)

    categorias_resultado = [
        {
            "codigo_categoria": key,
            "categoria": DERECHOS_CONSUMIDOR_CATALOGO[key]["nombre_oficial"],
            "plazo_legal_simulado": DERECHOS_CONSUMIDOR_CATALOGO[key]["plazo_legal_simulado"],
            "derecho_retracto": DERECHOS_CONSUMIDOR_CATALOGO[key]["derecho_retracto"],
            "alcance_derechos": DERECHOS_CONSUMIDOR_CATALOGO[key]["alcance_derechos"],
            "evidencia_recomendada": list(
                DERECHOS_CONSUMIDOR_CATALOGO[key]["evidencia_recomendada"]
            ),
            "canales_reclamo": list(DERECHOS_CONSUMIDOR_CATALOGO[key]["canales_reclamo"]),
        }
        for key in claves
    ]

    return {
        "estado": "ok",
        "filtro_categoria": filtro_aplicado,
        "total_categorias": len(categorias_resultado),
        "categorias": categorias_resultado,
        "categorias_disponibles": list(CATEGORIAS_CONSUMIDOR_DISPONIBLES),
        "aviso_alcance": _AVISO_ALCANCE_LEGAL,
        "simulado": True,
    }


def consultar_requisitos_mediacion(tipo_conflicto: str) -> dict[str, Any]:
    """Consulta pasos de conciliación administrativa, gratuidad y plazos estimados por conflicto.

    Args:
        tipo_conflicto: Nombre canónico del tipo de conflicto de consumo:
            "Garantía Legal y Reparaciones", "Facturación Indebida y Servicios",
            "Telecomunicaciones e Internet" o "Comercio Electrónico y Retracto".

    Returns:
        Diccionario en español con los pasos de conciliación, gratuidad, plazos
        simulados y documentación sin PII sugerida, o un error estructurado.
    """
    conflicto_key = _resolver_tipo_conflicto(tipo_conflicto)
    if conflicto_key is None:
        return _error_tipo_conflicto_no_reconocido()

    ficha = MEDIACION_REQUISITOS_CATALOGO[conflicto_key]
    return {
        "estado": "ok",
        "codigo_conflicto": conflicto_key,
        "tipo_conflicto": ficha["nombre_oficial"],
        "mediacion_gratuita": ficha["mediacion_gratuita"],
        "costo_ciudadano": ficha["costo_ciudadano"],
        "patrocinio_letrado_obligatorio": ficha["patrocinio_letrado_obligatorio"],
        "pasos_conciliacion": list(ficha["pasos_conciliacion"]),
        "plazo_estimado_notificacion_dias_habiles": ficha[
            "plazo_estimado_notificacion_dias_habiles"
        ],
        "plazo_estimado_audiencia_dias_habiles": ficha[
            "plazo_estimado_audiencia_dias_habiles"
        ],
        "plazo_estimado_resolucion": ficha["plazo_estimado_resolucion"],
        "documentacion_sin_pii_sugerida": list(ficha["documentacion_sin_pii_sugerida"]),
        "tipos_conflicto_disponibles": list(TIPOS_CONFLICTO_DISPONIBLES),
        "aviso_alcance": _AVISO_ALCANCE_LEGAL,
        "simulado": True,
    }


def registrar_reclamo_consumidor(
    categoria: str,
    rubro_comercio: str,
    resumen_sintetico: str,
    referencia_ciudadano: str = "CIUDADANO-DEMO",
) -> dict[str, Any]:
    """Registra un reclamo de consumo simulado libre de PII y genera código REC-20261201-XXXX.

    Escanea PII, tarjetas bancarias y números de facturas reales en todos los
    campos de entrada y genera un código determinista SHA-256 con ventana
    estimada de audiencia de conciliación gratuita.

    Args:
        categoria: Nombre canónico de la categoría de consumo:
            "Garantía Legal y Reparaciones", "Facturación Indebida y Servicios",
            "Telecomunicaciones e Internet" o "Comercio Electrónico y Retracto".
        rubro_comercio: Rubro comercial sintético sin datos personales ni PII
            (por ejemplo, "Tienda de Electrodomésticos").
        resumen_sintetico: Breve descripción objetiva del conflicto sin tarjetas,
            facturas reales ni datos personales (entre 8 y 120 caracteres).
        referencia_ciudadano: Identificador sintético corto sin datos personales
            reales (por defecto "CIUDADANO-DEMO").

    Returns:
        Diccionario en español con el código determinista REC-20261201-XXXX y la
        ventana estimada de audiencia, o un error estructurado.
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

    if not isinstance(categoria, str):
        return _error_categoria_no_reconocida()
    if _contiene_pii_real(categoria):
        return _error_dato_personal_no_permitido()
    cat_key = _resolver_categoria(categoria)
    if cat_key is None:
        return _error_categoria_no_reconocida()

    if not isinstance(rubro_comercio, str) or not rubro_comercio.strip():
        return {
            "estado": "error",
            "codigo_error": "RUBRO_COMERCIO_INVALIDO",
            "mensaje": (
                "Debe indicar un rubro comercial sintético de entre 3 y 120 caracteres "
                "(por ejemplo, Tienda de Electrodomésticos)."
            ),
        }
    rubro_limpio = " ".join(rubro_comercio.strip().split())
    if _contiene_pii_real(rubro_limpio):
        return _error_dato_personal_no_permitido()
    if len(rubro_limpio) < _MIN_RUBRO_LEN or len(rubro_limpio) > MAX_INPUT_LEN:
        return {
            "estado": "error",
            "codigo_error": "RUBRO_COMERCIO_INVALIDO",
            "mensaje": (
                "El rubro comercial debe tener entre 3 y 120 caracteres "
                "(por ejemplo, Tienda de Electrodomésticos)."
            ),
        }

    if not isinstance(resumen_sintetico, str) or not resumen_sintetico.strip():
        return {
            "estado": "error",
            "codigo_error": "RESUMEN_RECLAMO_INVALIDO",
            "mensaje": (
                "Debe ingresar un resumen sintético objetivo del reclamo de entre 8 y "
                "120 caracteres sin datos personales ni bancarios."
            ),
        }
    resumen_limpio = " ".join(resumen_sintetico.strip().split())
    if _contiene_pii_real(resumen_limpio):
        return _error_dato_personal_no_permitido()
    if len(resumen_limpio) < _MIN_RESUMEN_LEN or len(resumen_limpio) > MAX_INPUT_LEN:
        return {
            "estado": "error",
            "codigo_error": "RESUMEN_RECLAMO_INVALIDO",
            "mensaje": (
                "El resumen sintético del reclamo debe tener entre 8 y 120 caracteres "
                "sin datos personales, tarjetas ni números de factura."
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
        return _error_dato_personal_no_permitido()
    if len(ref_limpia) > MAX_REF_LEN or not _SYNTHETIC_REF_RE.match(ref_limpia):
        return {
            "estado": "error",
            "codigo_error": "REFERENCIA_INVALIDA",
            "mensaje": (
                "La referencia ciudadana supera el máximo de 40 caracteres. "
                "Utilice un identificador sintético breve como CIUDADANO-DEMO."
            ),
        }

    ficha_cat = DERECHOS_CONSUMIDOR_CATALOGO[cat_key]
    rubro_norm = _normalizar_clave(rubro_limpio)
    resumen_norm = _normalizar_clave(resumen_limpio)
    ref_normalizada = ref_limpia.upper()
    clave_hash = f"{cat_key}|{rubro_norm}|{resumen_norm}|{ref_normalizada}"
    sufijo = hashlib.sha256(clave_hash.encode("utf-8")).hexdigest()[:4].upper()
    codigo_reclamo = f"REC-{_FECHA_REFERENCIA_RECLAMO}-{sufijo}"

    return {
        "estado": "registrado",
        "codigo_reclamo": codigo_reclamo,
        "categoria": ficha_cat["nombre_oficial"],
        "rubro_comercio": rubro_limpio,
        "resumen_sintetico": resumen_limpio,
        "referencia_ciudadano": ref_normalizada,
        "fecha_registro": _FECHA_REFERENCIA_ISO,
        "mediacion_gratuita": True,
        "ventana_estimada_audiencia": ficha_cat["ventana_estimada_audiencia"],
        "instrucciones": (
            f"Conserve el código {codigo_reclamo} para seguimiento de su reclamo en la "
            f"categoría {ficha_cat['nombre_oficial']}. No se almacenan tarjetas bancarias, "
            "facturas reales ni datos personales."
        ),
        "aviso_alcance": _AVISO_ALCANCE_LEGAL,
        "simulado": True,
    }


def consultar_estado_reclamo(id_reclamo: str) -> dict[str, Any]:
    """Consulta el estado de un expediente sintético de defensa del consumidor (CON-XXXX).

    Args:
        id_reclamo: Código identificador del expediente en formato CON-XXXX
            (por ejemplo, "CON-1002" o "CON-1003").

    Returns:
        Diccionario en español con el estado del expediente, próxima instancia y
        siguiente paso, o un error estructurado.
    """
    if not isinstance(id_reclamo, str):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_RECLAMO_INVALIDO",
            "mensaje": (
                "El formato del identificador de reclamo no es válido. "
                "Utilice el formato CON-XXXX (por ejemplo, CON-1002)."
            ),
        }

    if _contiene_pii_real(id_reclamo):
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad, no ingrese datos personales reales (como correo electrónico, "
                "teléfono o número real de documento). Utilice únicamente un identificador "
                "sintético válido como CIUDADANO-DEMO."
            ),
        }
    limpio = id_reclamo.strip().upper()
    if not _RECLAMO_ID_RE.match(limpio):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_RECLAMO_INVALIDO",
            "mensaje": (
                "El formato del identificador de reclamo no es válido. "
                "Utilice el formato CON-XXXX (por ejemplo, CON-1002)."
            ),
        }

    ficha = RECLAMOS_SINTETICOS.get(limpio)
    if ficha is None:
        return {
            "estado": "error",
            "codigo_error": "RECLAMO_NO_ENCONTRADO",
            "mensaje": (
                f"No se encontró ningún expediente registrado con el código {limpio}. "
                "Verifique el identificador e inténtelo nuevamente."
            ),
        }

    return {
        "estado": "ok",
        "id_reclamo": limpio,
        "categoria": ficha["categoria"],
        "rubro_comercio": ficha["rubro_comercio"],
        "estado_reclamo": ficha["estado_reclamo"],
        "fecha_apertura": ficha["fecha_apertura"],
        "proxima_instancia": ficha["proxima_instancia"],
        "siguiente_paso": ficha["siguiente_paso"],
        "aviso_alcance": _AVISO_ALCANCE_LEGAL,
        "simulado": True,
    }
