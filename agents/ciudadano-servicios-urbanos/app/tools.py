"""Deterministic, pure, stateless Spanish mocked tools for ciudadano-servicios-urbanos.

Covers municipal waste and recycling collection schedules by synthetic city sector,
311 urban incident SLA catalog, deterministic SHA-256 incident registration
(`INC-20261201-XXXX`) with active Zero-PII & residential-address rejection, and
synthetic incident ticket status lookup (`URB-XXXX`). Zero real PII and zero
mutable runtime state.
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
_MIN_UBICACION_LEN = 4
_PII_SCAN_MAX_CHARS = 512

_FECHA_REFERENCIA_INCIDENCIA = "20261201"
_FECHA_REFERENCIA_ISO = "2026-12-01"

_INCIDENCIA_ID_RE = re.compile(r"^URB-[0-9]{4}$")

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

_RESIDENTIAL_ADDRESS_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Apartment, floor, door, or residential unit numbers
    re.compile(
        r"\b(?:depto|departamento|dpto|piso|puerta|vivienda|domicilio|apartamento|apto|casa\s+n?[°º#]?)\s*[:.#-]?\s*\d+[A-Za-z]?\b",
        re.IGNORECASE,
    ),
    # Street + explicit house/building number (3 to 5 digits)
    re.compile(
        r"\b(?:calle|av\.?|avenida|pasaje|bulevar|boulevard|ruta|camino)\s+[A-Za-zÁÉÍÓÚÑáéíóúñ\s]{2,35}?(?:n?[°º#]\s*|\s+)\d{3,5}\b",
        re.IGNORECASE,
    ),
    # Explicit house number marker ("N° 45", "nro 123")
    re.compile(
        r"\b(?:n[°º]|nro\.?|num\.?|altura)\s*\d{2,5}\b",
        re.IGNORECASE,
    ),
)

_AVISO_EMERGENCIAS = (
    "Este asistente atiende únicamente servicios urbanos municipales no urgentes (311): "
    "no despacha policía, bomberos ni ambulancias. Ante peligros urgentes como cables "
    "eléctricos caídos con tensión, fugas activas de gas o incendios, llame de inmediato al 911."
)

SECTORES_DISPONIBLES: tuple[str, ...] = (
    "Sector Centro",
    "Sector Norte",
    "Sector Sur",
    "Sector Este",
    "Sector Oeste",
)

_ALIAS_SECTORES: MappingProxyType[str, str] = MappingProxyType(
    {
        "sector centro": "Sector Centro",
        "centro": "Sector Centro",
        "zona centro": "Sector Centro",
        "sector norte": "Sector Norte",
        "norte": "Sector Norte",
        "zona norte": "Sector Norte",
        "sector sur": "Sector Sur",
        "sur": "Sector Sur",
        "zona sur": "Sector Sur",
        "sector este": "Sector Este",
        "este": "Sector Este",
        "zona este": "Sector Este",
        "sector oeste": "Sector Oeste",
        "oeste": "Sector Oeste",
        "zona oeste": "Sector Oeste",
    }
)

CALENDARIO_RESIDUOS_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "Sector Centro": MappingProxyType(
                {
                    "residuos_domiciliarios": MappingProxyType(
                        {
                            "dias": ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado"),
                            "horario": "20:00 a 22:00",
                            "modalidad": "Contenedor soterrado o bolsa cerrada en esquina",
                        }
                    ),
                    "reciclables": MappingProxyType(
                        {
                            "dias": ("Martes", "Jueves", "Sábado"),
                            "horario": "08:00 a 12:00",
                            "materiales": ("Papel y cartón", "Plásticos limpios", "Vidrio", "Metales"),
                        }
                    ),
                    "voluminosos_y_poda": MappingProxyType(
                        {
                            "dias": ("Primer y tercer sábado del mes",),
                            "horario": "09:00 a 13:00",
                            "modalidad": "Retiro programado en vía pública sin obstruir veredas",
                        }
                    ),
                    "punto_verde_referencia": "Punto Verde Plaza Central (referencia sintética)",
                    "recomendaciones": (
                        "Sacar los residuos domiciliarios dentro de la franja horaria indicada.",
                        "Entregar los reciclables limpios, secos y separados en bolsa o caja identificada.",
                        "No colocar restos de obra ni residuos peligrosos en contenedores comunes.",
                    ),
                }
            ),
            "Sector Norte": MappingProxyType(
                {
                    "residuos_domiciliarios": MappingProxyType(
                        {
                            "dias": ("Lunes", "Miércoles", "Viernes"),
                            "horario": "19:30 a 21:30",
                            "modalidad": "Recolección puerta a esquina en bolsa cerrada",
                        }
                    ),
                    "reciclables": MappingProxyType(
                        {
                            "dias": ("Martes", "Viernes"),
                            "horario": "09:00 a 13:00",
                            "materiales": ("Papel y cartón", "Plásticos limpios", "Vidrio", "Metales"),
                        }
                    ),
                    "voluminosos_y_poda": MappingProxyType(
                        {
                            "dias": ("Segundo sábado del mes",),
                            "horario": "08:30 a 12:30",
                            "modalidad": "Retiro en esquina o punto verde del sector",
                        }
                    ),
                    "punto_verde_referencia": "Punto Verde Parque Norte (referencia sintética)",
                    "recomendaciones": (
                        "Disponer las bolsas cerradas a partir de las 19:00 los días lunes, miércoles y viernes.",
                        "Aplastar botellas plásticas y cajas de cartón para optimizar espacio.",
                        "Para ramas de poda, atar en fardos maniobrables de hasta 1 metro.",
                    ),
                }
            ),
            "Sector Sur": MappingProxyType(
                {
                    "residuos_domiciliarios": MappingProxyType(
                        {
                            "dias": ("Martes", "Jueves", "Sábado"),
                            "horario": "19:30 a 21:30",
                            "modalidad": "Recolección regular en contenedores barriales",
                        }
                    ),
                    "reciclables": MappingProxyType(
                        {
                            "dias": ("Miércoles", "Sábado"),
                            "horario": "09:00 a 13:00",
                            "materiales": ("Papel y cartón", "Plásticos limpios", "Vidrio", "Metales"),
                        }
                    ),
                    "voluminosos_y_poda": MappingProxyType(
                        {
                            "dias": ("Tercer sábado del mes",),
                            "horario": "09:00 a 13:00",
                            "modalidad": "Retiro programado en vía pública sin obstruir bocas de tormenta",
                        }
                    ),
                    "punto_verde_referencia": "Punto Verde Plaza Vecinal Sur (referencia sintética)",
                    "recomendaciones": (
                        "Evitar sacar residuos los días domingos o fuera de la franja horaria.",
                        "Mantener despejadas las bocas de tormenta y desagües cercanos.",
                        "Separar envases limpios y secos para el circuito de reciclables.",
                    ),
                }
            ),
            "Sector Este": MappingProxyType(
                {
                    "residuos_domiciliarios": MappingProxyType(
                        {
                            "dias": ("Lunes", "Miércoles", "Viernes"),
                            "horario": "20:00 a 22:00",
                            "modalidad": "Recolección nocturna en contenedor asignado",
                        }
                    ),
                    "reciclables": MappingProxyType(
                        {
                            "dias": ("Jueves",),
                            "horario": "08:30 a 12:30",
                            "materiales": ("Papel y cartón", "Plásticos limpios", "Vidrio", "Metales"),
                        }
                    ),
                    "voluminosos_y_poda": MappingProxyType(
                        {
                            "dias": ("Cuarto sábado del mes",),
                            "horario": "08:30 a 12:30",
                            "modalidad": "Retiro en puntos de acopio vecinales del Sector Este",
                        }
                    ),
                    "punto_verde_referencia": "Punto Verde Rotonda Este (referencia sintética)",
                    "recomendaciones": (
                        "Cerrar la tapa del contenedor luego de depositar las bolsas.",
                        "Entregar pilas y pequeños residuos electrónicos únicamente en el Punto Verde.",
                        "No obstruir rampas peatonales con voluminosos.",
                    ),
                }
            ),
            "Sector Oeste": MappingProxyType(
                {
                    "residuos_domiciliarios": MappingProxyType(
                        {
                            "dias": ("Martes", "Jueves", "Sábado"),
                            "horario": "20:00 a 22:00",
                            "modalidad": "Recolección nocturna en contenedor o esquina habilitada",
                        }
                    ),
                    "reciclables": MappingProxyType(
                        {
                            "dias": ("Miércoles",),
                            "horario": "08:30 a 12:30",
                            "materiales": ("Papel y cartón", "Plásticos limpios", "Vidrio", "Metales"),
                        }
                    ),
                    "voluminosos_y_poda": MappingProxyType(
                        {
                            "dias": ("Primer sábado del mes",),
                            "horario": "09:00 a 13:00",
                            "modalidad": "Retiro programado en vía pública",
                        }
                    ),
                    "punto_verde_referencia": "Punto Verde Paseo Oeste (referencia sintética)",
                    "recomendaciones": (
                        "Utilizar bolsas resistentes para evitar roturas en vía pública.",
                        "Separar vidrio envuelto de manera segura antes de entregarlo al circuito reciclable.",
                        "No arrojar restos de poda en desagües pluviales.",
                    ),
                }
            ),
        }
    )
)

_CATEGORIAS_ORDEN: tuple[str, ...] = (
    "alumbrado_publico",
    "bacheo_calzada",
    "poda_arbolado",
    "desagues_alcantarillado",
    "limpieza_contenedores",
)

CATEGORIAS_INCIDENCIA_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "alumbrado_publico": MappingProxyType(
                {
                    "nombre_oficial": "Alumbrado Público",
                    "prioridad": "Alta",
                    "plazo_sla_horas": 48,
                    "plazo_sla_descripcion": "Hasta 48 horas hábiles desde el registro",
                    "descripcion": (
                        "Luminarias apagadas, intermitentes o columnas de alumbrado "
                        "público con fallas no urgentes en plazas y avenidas."
                    ),
                    "ejemplos_reportables": (
                        "Farola apagada en esquina o plaza",
                        "Luminaria parpadeando en vía pública",
                        "Tablero de alumbrado público sin riesgo eléctrico visible",
                    ),
                    "requisitos_ubicacion_sin_pii": (
                        "Indicar únicamente intersección o referencia pública (por ejemplo, Esquina Plaza Central).",
                        "No proporcionar número de domicilio particular, teléfono ni correo electrónico.",
                        "Si hay cables caídos con chispas o riesgo eléctrico activo, llamar de inmediato al 911.",
                    ),
                }
            ),
            "bacheo_calzada": MappingProxyType(
                {
                    "nombre_oficial": "Bacheo y Calzada",
                    "prioridad": "Media",
                    "plazo_sla_horas": 120,
                    "plazo_sla_descripcion": "Hasta 5 días hábiles (120 horas) según evaluación de cuadrilla",
                    "descripcion": (
                        "Reparación de baches, hundimientos menores de asfalto, "
                        "cordones dañados y señalización horizontal en calzada."
                    ),
                    "ejemplos_reportables": (
                        "Bache en intersección de avenida",
                        "Desprendimiento de pavimento en paso peatonal",
                        "Hundimiento menor en calzada vehicular",
                    ),
                    "requisitos_ubicacion_sin_pii": (
                        "Indicar esquina, cruce de avenidas o plaza cercana sin domicilios particulares.",
                        "Especificar el sector municipal correspondiente (Centro, Norte, Sur, Este u Oeste).",
                    ),
                }
            ),
            "poda_arbolado": MappingProxyType(
                {
                    "nombre_oficial": "Poda y Arbolado",
                    "prioridad": "Normal",
                    "plazo_sla_horas": 168,
                    "plazo_sla_descripcion": "Hasta 7 días hábiles (168 horas) dentro del cronograma de arbolado",
                    "descripcion": (
                        "Poda preventiva de ramas que obstruyen luminarias o señales "
                        "viales, retiro de ramas secas caídas y mantenimiento de arbolado urbano."
                    ),
                    "ejemplos_reportables": (
                        "Rama seca obstruyendo luminaria pública",
                        "Árbol de vereda que tapa señal de tránsito",
                        "Restos de ramas en parque municipal",
                    ),
                    "requisitos_ubicacion_sin_pii": (
                        "Indicar intersección, parque o plazoleta de referencia sin datos domiciliarios.",
                        "Si un árbol caído bloquea totalmente una vía con peligro inminente o cables eléctricos, llamar al 911.",
                    ),
                }
            ),
            "desagues_alcantarillado": MappingProxyType(
                {
                    "nombre_oficial": "Desagües y Alcantarillado",
                    "prioridad": "Alta",
                    "plazo_sla_horas": 24,
                    "plazo_sla_descripcion": "Hasta 24 horas hábiles para desobstrucción preventiva",
                    "descripcion": (
                        "Limpieza y desobstrucción de bocas de tormenta, sumideros, "
                        "rejillas pluviales y alcantarillas tapadas en vía pública."
                    ),
                    "ejemplos_reportables": (
                        "Boca de tormenta obstruida con hojas",
                        "Sumidero pluvial con acumulación de agua en esquina",
                        "Rejilla de desagüe desplazada en calzada",
                    ),
                    "requisitos_ubicacion_sin_pii": (
                        "Indicar esquina o rotonda donde se ubica el sumidero sin datos personales.",
                        "Ante inundación severa con riesgo para personas, llamar de inmediato al 911.",
                    ),
                }
            ),
            "limpieza_contenedores": MappingProxyType(
                {
                    "nombre_oficial": "Limpieza y Contenedores",
                    "prioridad": "Media",
                    "plazo_sla_horas": 36,
                    "plazo_sla_descripcion": "Hasta 36 horas hábiles para higiene urbana y reposición",
                    "descripcion": (
                        "Vaciado extraordinario de contenedores desbordados, lavado "
                        "de contenedores urbanos y barrido de microbasurales en vía pública."
                    ),
                    "ejemplos_reportables": (
                        "Contenedor público desbordado en esquina",
                        "Tapa dañada en contenedor municipal",
                        "Microbasural en plaza o espacio verde",
                    ),
                    "requisitos_ubicacion_sin_pii": (
                        "Indicar esquina, plaza o punto verde de referencia sin domicilios privados.",
                        "No incluir nombres, teléfonos ni correos personales en el reporte.",
                    ),
                }
            ),
        }
    )
)

CATEGORIAS_INCIDENCIA_DISPONIBLES: tuple[str, ...] = tuple(
    CATEGORIAS_INCIDENCIA_CATALOGO[k]["nombre_oficial"] for k in _CATEGORIAS_ORDEN
)

_ALIAS_CATEGORIAS: MappingProxyType[str, str] = MappingProxyType(
    {
        "alumbrado publico": "alumbrado_publico",
        "alumbrado": "alumbrado_publico",
        "luminaria": "alumbrado_publico",
        "luminarias": "alumbrado_publico",
        "farola": "alumbrado_publico",
        "luz de calle": "alumbrado_publico",
        "bacheo y calzada": "bacheo_calzada",
        "bacheo": "bacheo_calzada",
        "bache": "bacheo_calzada",
        "baches": "bacheo_calzada",
        "calzada": "bacheo_calzada",
        "pavimento": "bacheo_calzada",
        "asfalto": "bacheo_calzada",
        "poda y arbolado": "poda_arbolado",
        "poda": "poda_arbolado",
        "arbolado": "poda_arbolado",
        "arboles": "poda_arbolado",
        "ramas": "poda_arbolado",
        "desagues y alcantarillado": "desagues_alcantarillado",
        "desagues": "desagues_alcantarillado",
        "desague": "desagues_alcantarillado",
        "alcantarillado": "desagues_alcantarillado",
        "alcantarilla": "desagues_alcantarillado",
        "sumidero": "desagues_alcantarillado",
        "boca de tormenta": "desagues_alcantarillado",
        "limpieza y contenedores": "limpieza_contenedores",
        "limpieza": "limpieza_contenedores",
        "contenedores": "limpieza_contenedores",
        "contenedor": "limpieza_contenedores",
        "basural": "limpieza_contenedores",
        "higiene urbana": "limpieza_contenedores",
    }
)

INCIDENCIAS_SINTETICAS: MappingProxyType[str, MappingProxyType[str, Any]] = MappingProxyType(
    {
        "URB-1001": MappingProxyType(
            {
                "categoria": "Alumbrado Público",
                "sector": "Sector Centro",
                "referencia_ubicacion": "Esquina Plaza Central",
                "estado_incidencia": "Cuadrilla asignada",
                "fecha_reporte": "2026-11-24",
                "fecha_estimada_resolucion": "2026-11-28",
                "cuadrilla_asignada": "Cuadrilla Eléctrica Municipal 02 (sintética)",
                "siguiente_paso": (
                    "La cuadrilla de alumbrado fue asignada a la incidencia URB-1001 "
                    "en Esquina Plaza Central y realizará el reemplazo de la luminaria "
                    "antes del 2026-11-28."
                ),
            }
        ),
        "URB-1002": MappingProxyType(
            {
                "categoria": "Bacheo y Calzada",
                "sector": "Sector Norte",
                "referencia_ubicacion": "Intersección Avenida Norte y Paseo del Parque",
                "estado_incidencia": "En reparación en terreno",
                "fecha_reporte": "2026-11-20",
                "fecha_estimada_resolucion": "2026-11-27",
                "cuadrilla_asignada": "Cuadrilla Vial Norte 01 (sintética)",
                "siguiente_paso": (
                    "El equipo vial se encuentra ejecutando el bacheo y sellado de "
                    "calzada correspondiente a URB-1002; la finalización estimada es "
                    "el 2026-11-27."
                ),
            }
        ),
        "URB-1003": MappingProxyType(
            {
                "categoria": "Poda y Arbolado",
                "sector": "Sector Sur",
                "referencia_ubicacion": "Plaza Vecinal Sur",
                "estado_incidencia": "Resuelto y verificado",
                "fecha_reporte": "2026-11-12",
                "fecha_estimada_resolucion": "2026-11-19",
                "cuadrilla_asignada": "Cuadrilla de Arbolado Sur 03 (sintética)",
                "siguiente_paso": (
                    "Los trabajos de poda preventiva y despeje de luminarias para "
                    "URB-1003 fueron completados y verificados en terreno el 2026-11-19. "
                    "Si detecta una nueva novedad, puede registrar un nuevo reporte."
                ),
            }
        ),
        "URB-1004": MappingProxyType(
            {
                "categoria": "Desagües y Alcantarillado",
                "sector": "Sector Este",
                "referencia_ubicacion": "Rotonda del Parque Este",
                "estado_incidencia": "Programado para próxima ronda",
                "fecha_reporte": "2026-11-25",
                "fecha_estimada_resolucion": "2026-11-30",
                "cuadrilla_asignada": "Cuadrilla Hidráulica Este 04 (sintética)",
                "siguiente_paso": (
                    "La limpieza preventiva de sumideros para URB-1004 fue incorporada "
                    "en la próxima ronda hidráulica programada para el 2026-11-30."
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
    """Detects real PII or credential patterns with an internal O(1) slice bound."""
    muestra = texto[:_PII_SCAN_MAX_CHARS]
    return any(patron.search(muestra) for patron in _PII_PATTERNS)


def _contiene_domicilio_personal(texto: str) -> bool:
    """Detects residential street-number or apartment PII with an internal O(1) slice bound."""
    muestra = texto[:_PII_SCAN_MAX_CHARS]
    return any(patron.search(muestra) for patron in _RESIDENTIAL_ADDRESS_PATTERNS)


def _resolver_sector(sector: str) -> str | None:
    """Resolves a Spanish city sector alias to its canonical synthetic sector name."""
    if not isinstance(sector, str):
        return None
    limpio = sector.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_SECTORES.get(_normalizar_clave(limpio))


def _resolver_categoria(categoria: str) -> str | None:
    """Resolves a Spanish 311 urban incident category alias to its canonical key."""
    if not isinstance(categoria, str):
        return None
    limpio = categoria.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_CATEGORIAS.get(_normalizar_clave(limpio))


def _error_sector_no_valido() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported city sectors."""
    return {
        "estado": "error",
        "codigo_error": "SECTOR_NO_VALIDO",
        "mensaje": (
            "El sector indicado no es válido. "
            "Seleccione uno de los sectores municipales disponibles."
        ),
        "sectores_disponibles": list(SECTORES_DISPONIBLES),
    }


def _error_categoria_no_reconocida() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported 311 incident categories."""
    return {
        "estado": "error",
        "codigo_error": "CATEGORIA_INCIDENCIA_NO_RECONOCIDA",
        "mensaje": (
            "No se reconoció la categoría de incidencia urbana solicitada. "
            "Indique una de las categorías 311 disponibles."
        ),
        "categorias_disponibles": list(CATEGORIAS_INCIDENCIA_DISPONIBLES),
    }


def consultar_calendario_recoleccion_residuos(sector: str) -> dict[str, Any]:
    """Consulta el calendario de recolección de residuos domiciliarios, reciclables y voluminosos.

    Invoca siempre esta herramienta cuando el ciudadano pregunte por la
    recolección de residuos en un sector, incluso si el sector mencionado no
    figura en la lista conocida (por ejemplo, "Sector Industrial"), para que la
    herramienta valide el sector de forma determinista y devuelva
    `SECTOR_NO_VALIDO` con `sectores_disponibles`.

    Args:
        sector: Nombre del sector municipal en español. Usa el nombre canónico
            si coincide ("Sector Centro", "Sector Norte", "Sector Sur",
            "Sector Este" o "Sector Oeste"), o exactamente el nombre indicado
            por el ciudadano si no figura en la lista (por ejemplo,
            "Sector Industrial") para su validación determinista.

    Returns:
        Diccionario en español con los días y horarios de recolección regular,
        reciclables y voluminosos del sector, o un error estructurado
        (`SECTOR_NO_VALIDO` con `sectores_disponibles`). Si `estado` es
        "error", responde directamente en español con las opciones válidas sin
        llamar a otra herramienta en el mismo turno.
    """
    sector_canonico = _resolver_sector(sector)
    if sector_canonico is None:
        return _error_sector_no_valido()

    ficha = CALENDARIO_RESIDUOS_CATALOGO[sector_canonico]
    return {
        "estado": "ok",
        "sector": sector_canonico,
        "residuos_domiciliarios": {
            "dias": list(ficha["residuos_domiciliarios"]["dias"]),
            "horario": ficha["residuos_domiciliarios"]["horario"],
            "modalidad": ficha["residuos_domiciliarios"]["modalidad"],
        },
        "reciclables": {
            "dias": list(ficha["reciclables"]["dias"]),
            "horario": ficha["reciclables"]["horario"],
            "materiales": list(ficha["reciclables"]["materiales"]),
        },
        "voluminosos_y_poda": {
            "dias": list(ficha["voluminosos_y_poda"]["dias"]),
            "horario": ficha["voluminosos_y_poda"]["horario"],
            "modalidad": ficha["voluminosos_y_poda"]["modalidad"],
        },
        "punto_verde_referencia": ficha["punto_verde_referencia"],
        "recomendaciones": list(ficha["recomendaciones"]),
        "sectores_disponibles": list(SECTORES_DISPONIBLES),
        "aviso_emergencias": _AVISO_EMERGENCIAS,
        "simulado": True,
    }


def consultar_tipos_incidencia_urbana(categoria: str = "") -> dict[str, Any]:
    """Consulta el catálogo de incidencias urbanas 311, plazos SLA, prioridades y requisitos sin PII.

    Invoca siempre esta herramienta cuando el ciudadano pregunte por categorías
    de incidencias urbanas 311 o sus plazos SLA, incluso si la categoría
    mencionada no figura en la lista conocida, para que la herramienta valide
    de forma determinista o devuelva el catálogo oficial.

    Args:
        categoria: Filtro opcional con el nombre canónico de la categoría
            ("Alumbrado Público", "Bacheo y Calzada", "Poda y Arbolado",
            "Desagües y Alcantarillado", "Limpieza y Contenedores"), el nombre
            indicado por el ciudadano si no figura en la lista para su
            validación determinista, o "" para listar las 5 categorías
            disponibles.

    Returns:
        Diccionario en español con las categorías, tiempos SLA, prioridades y
        requisitos de ubicación sin PII, o un error estructurado
        (`CATEGORIA_INCIDENCIA_NO_RECONOCIDA` con `categorias_disponibles`). Si
        `estado` es "error", responde directamente en español con las opciones
        válidas sin llamar a otra herramienta en el mismo turno.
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
        filtro_aplicado = CATEGORIAS_INCIDENCIA_CATALOGO[cat_key]["nombre_oficial"]
        claves = (cat_key,)

    categorias_resultado = [
        {
            "codigo_categoria": key,
            "categoria": CATEGORIAS_INCIDENCIA_CATALOGO[key]["nombre_oficial"],
            "prioridad": CATEGORIAS_INCIDENCIA_CATALOGO[key]["prioridad"],
            "plazo_sla_horas": CATEGORIAS_INCIDENCIA_CATALOGO[key]["plazo_sla_horas"],
            "plazo_sla_descripcion": CATEGORIAS_INCIDENCIA_CATALOGO[key][
                "plazo_sla_descripcion"
            ],
            "descripcion": CATEGORIAS_INCIDENCIA_CATALOGO[key]["descripcion"],
            "ejemplos_reportables": list(
                CATEGORIAS_INCIDENCIA_CATALOGO[key]["ejemplos_reportables"]
            ),
            "requisitos_ubicacion_sin_pii": list(
                CATEGORIAS_INCIDENCIA_CATALOGO[key]["requisitos_ubicacion_sin_pii"]
            ),
        }
        for key in claves
    ]

    return {
        "estado": "ok",
        "filtro_categoria": filtro_aplicado,
        "total_categorias": len(categorias_resultado),
        "categorias": categorias_resultado,
        "categorias_disponibles": list(CATEGORIAS_INCIDENCIA_DISPONIBLES),
        "sectores_disponibles": list(SECTORES_DISPONIBLES),
        "aviso_emergencias": _AVISO_EMERGENCIAS,
        "simulado": True,
    }


def registrar_incidencia_urbana(
    categoria: str,
    sector: str,
    referencia_ubicacion: str,
    referencia_ciudadano: str = "CIUDADANO-DEMO",
) -> dict[str, Any]:
    """Registra una incidencia urbana 311 simulada y genera un código determinista INC-20261201-XXXX.

    Valida categoría, sector y referencia pública o intersección libre de PII y
    rechaza activamente teléfonos, correos o domicilios particulares reales.

    Args:
        categoria: Nombre canónico de la categoría de incidencia:
            "Alumbrado Público", "Bacheo y Calzada", "Poda y Arbolado",
            "Desagües y Alcantarillado" o "Limpieza y Contenedores".
        sector: Nombre canónico del sector municipal:
            "Sector Centro", "Sector Norte", "Sector Sur", "Sector Este" o
            "Sector Oeste".
        referencia_ubicacion: Descripción de intersección o espacio público sin
            domicilio particular ni PII (por ejemplo, "Esquina Plaza Central").
        referencia_ciudadano: Identificador sintético corto sin datos personales
            reales (por defecto "CIUDADANO-DEMO").

    Returns:
        Diccionario en español con el ticket registrado INC-20261201-XXXX y el
        plazo SLA estimado, o un error estructurado.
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

    cat_key = _resolver_categoria(categoria)
    if cat_key is None:
        return _error_categoria_no_reconocida()

    sector_canonico = _resolver_sector(sector)
    if sector_canonico is None:
        return _error_sector_no_valido()

    if not isinstance(referencia_ubicacion, str) or not referencia_ubicacion.strip():
        return {
            "estado": "error",
            "codigo_error": "UBICACION_INVALIDA",
            "mensaje": (
                "Debe indicar una referencia pública o intersección breve sin datos "
                "domiciliarios personales (por ejemplo, Esquina Plaza Central)."
            ),
        }
    ubicacion_limpia = " ".join(referencia_ubicacion.strip().split())
    if _contiene_pii_real(ubicacion_limpia) or _contiene_domicilio_personal(ubicacion_limpia):
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad, no ingrese teléfonos, correos electrónicos, documentos "
                "ni domicilios residenciales particulares (calle con altura o departamento). "
                "Indique únicamente una intersección o referencia pública como Esquina Plaza Central."
            ),
        }
    if len(ubicacion_limpia) < _MIN_UBICACION_LEN or len(ubicacion_limpia) > MAX_INPUT_LEN:
        return {
            "estado": "error",
            "codigo_error": "UBICACION_INVALIDA",
            "mensaje": (
                "La referencia de ubicación debe tener entre 4 y 120 caracteres "
                "(por ejemplo, Esquina Plaza Central)."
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
    if _contiene_pii_real(ref_limpia) or _contiene_domicilio_personal(ref_limpia):
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad, no ingrese datos personales reales (como correo electrónico, "
                "teléfono, documento o domicilio). Utilice una referencia sintética como "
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

    ficha_cat = CATEGORIAS_INCIDENCIA_CATALOGO[cat_key]
    ubicacion_norm = _normalizar_clave(ubicacion_limpia)
    ref_normalizada = ref_limpia.upper()
    clave_hash = f"{cat_key}|{sector_canonico}|{ubicacion_norm}|{ref_normalizada}"
    sufijo = hashlib.sha256(clave_hash.encode("utf-8")).hexdigest()[:4].upper()
    codigo_incidencia = f"INC-{_FECHA_REFERENCIA_INCIDENCIA}-{sufijo}"

    return {
        "estado": "registrado",
        "codigo_incidencia": codigo_incidencia,
        "categoria": ficha_cat["nombre_oficial"],
        "sector": sector_canonico,
        "referencia_ubicacion": ubicacion_limpia,
        "referencia_ciudadano": ref_normalizada,
        "fecha_registro": _FECHA_REFERENCIA_ISO,
        "prioridad": ficha_cat["prioridad"],
        "plazo_sla_horas": ficha_cat["plazo_sla_horas"],
        "plazo_sla_descripcion": ficha_cat["plazo_sla_descripcion"],
        "instrucciones": (
            f"Conserve el código {codigo_incidencia} para seguimiento de su reporte en "
            f"{sector_canonico} ({ubicacion_limpia}). No se almacenan datos personales "
            "ni domicilios particulares reales."
        ),
        "aviso_emergencias": _AVISO_EMERGENCIAS,
        "simulado": True,
    }


def consultar_estado_incidencia_urbana(id_incidencia: str) -> dict[str, Any]:
    """Consulta el estado de una incidencia urbana sintética mediante su código URB-XXXX.

    Invoca siempre esta herramienta cuando el ciudadano consulte por el estado
    de un código de incidencia urbana, incluso si el código parece desconocido
    o no registrado, para que la herramienta valide el identificador de forma
    determinista.

    Args:
        id_incidencia: Código identificador de la incidencia en formato URB-XXXX
            (por ejemplo, "URB-1001", "URB-1003" o cualquier código consultado
            por el ciudadano para validación determinista).

    Returns:
        Diccionario en español con el estado, cuadrilla asignada y siguiente paso
        de la incidencia, o un error estructurado (`INCIDENCIA_NO_ENCONTRADA` o
        `FORMATO_INCIDENCIA_INVALIDO`). Si `estado` es "error", responde
        directamente en español sin llamar a otra herramienta en el mismo turno.
    """
    if not isinstance(id_incidencia, str):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_INCIDENCIA_INVALIDO",
            "mensaje": (
                "El formato del identificador de incidencia no es válido. "
                "Utilice el formato URB-XXXX (por ejemplo, URB-1001)."
            ),
        }

    if _contiene_pii_real(id_incidencia):
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad, no ingrese datos personales reales (como correo electrónico, "
                "teléfono o número real de documento). Utilice únicamente un identificador "
                "sintético válido como CIUDADANO-DEMO."
            ),
        }
    limpio = id_incidencia.strip().upper()
    if len(limpio) > MAX_INPUT_LEN or not _INCIDENCIA_ID_RE.match(limpio):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_INCIDENCIA_INVALIDO",
            "mensaje": (
                "El formato del identificador de incidencia no es válido. "
                "Utilice el formato URB-XXXX (por ejemplo, URB-1001)."
            ),
        }

    registro = INCIDENCIAS_SINTETICAS.get(limpio)
    if registro is None:
        return {
            "estado": "error",
            "codigo_error": "INCIDENCIA_NO_ENCONTRADA",
            "mensaje": (
                f"No se encontró una incidencia urbana registrada con el código {limpio}. "
                "Verifique el identificador e inténtelo nuevamente."
            ),
        }

    return {
        "estado": "ok",
        "id_incidencia": limpio,
        "categoria": registro["categoria"],
        "sector": registro["sector"],
        "referencia_ubicacion": registro["referencia_ubicacion"],
        "estado_incidencia": registro["estado_incidencia"],
        "fecha_reporte": registro["fecha_reporte"],
        "fecha_estimada_resolucion": registro["fecha_estimada_resolucion"],
        "cuadrilla_asignada": registro["cuadrilla_asignada"],
        "siguiente_paso": registro["siguiente_paso"],
        "aviso_emergencias": _AVISO_EMERGENCIAS,
        "simulado": True,
    }
