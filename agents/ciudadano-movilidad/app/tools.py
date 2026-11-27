"""Deterministic, pure, stateless Spanish mocked tools for ciudadano-movilidad.

Covers public transit fares & subsidies, mandatory vehicle technical inspection
(RTV/VTV) checklists and deterministic SHA-256 booking (`RTV-YYYYMMDD-XXXX`) with
active Zero-PII & real-license-plate rejection, and synthetic traffic fine appeal
lookup (`MOV-XXXX`). Zero real PII, zero real plates, and zero mutable state.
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
MAX_PII_SCAN_LEN = 512

_FECHA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HORARIO_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
_EXPEDIENTE_ID_RE = re.compile(r"^MOV-[0-9]{4}$")

_PII_Y_PATENTES_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Email addresses
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    # Brazilian CPF (NNN.NNN.NNN-NN)
    re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"),
    # Spanish DNI / NIE
    re.compile(r"\b(?:\d{8}[A-Za-z]|[XYZxyz]\d{7}[A-Za-z])\b"),
    # Long digit sequences (phones, cards, real national IDs)
    re.compile(r"(?:\d[\s.-]?){8,}"),
    # Real vehicle license plates (Mercosur AR AB123CD, classic ABC123, ES 1234BCD,
    # Mercosur BR ABC1D23, MX ABC-12-34) — synthetic refs like CIUDADANO-DEMO remain valid.
    re.compile(r"\b[A-Za-z]{2}[\s-]?\d{3}[\s-]?[A-Za-z]{2}\b"),
    re.compile(r"\b[A-Za-z]{3}[\s-]?\d{3}\b"),
    re.compile(r"\b\d{4}[\s-]?[A-Za-z]{3}\b"),
    re.compile(r"\b[A-Za-z]{3}[\s-]?\d[A-Za-z]\d{2}\b"),
    re.compile(r"\b[A-Za-z]{3}[\s-]?\d{2}[\s-]\d{2}\b"),
    # Bearer tokens or Google API keys
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{12,}", re.IGNORECASE),
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
)

_AVISO_ALCANCE = (
    "Este asistente es exclusivamente informativo y administrativo para movilidad "
    "y tránsito (tarifas de transporte público, revisión técnica vehicular RTV/VTV y "
    "descargos MOV-XXXX). No gestiona emisión ni renovación de Licencias de Conducir "
    "(para ese trámite consulte al Asistente Ciudadano para Emisión de Documentos), "
    "ni consulta patentes reales ni tráfico GPS en tiempo real."
)

_CATEGORIAS_TARIFA_ORDEN: tuple[str, ...] = (
    "tarifa_general",
    "boleto_estudiantil",
    "adulto_mayor",
    "tarifa_social",
)

TARIFAS_TRANSPORTE_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "tarifa_general": MappingProxyType(
                {
                    "nombre_oficial": "Tarifa General",
                    "descripcion": (
                        "Tarifa estándar para personas usuarias de la red pública "
                        "integrada de buses urbanos y metro."
                    ),
                    "tarifa_bus_usd": 1.20,
                    "tarifa_metro_usd": 1.50,
                    "tarifa_integrada_usd": 2.10,
                    "descuento_sobre_tarifa_general": "0% (tarifa base)",
                    "descuento_transbordo": (
                        "50% de descuento en el segundo tramo y 75% en el tercero "
                        "dentro de una ventana de 90 minutos con tarjeta ciudadana."
                    ),
                    "requisitos_acreditacion": (
                        "Tarjeta de movilidad ciudadana activa con saldo disponible (sin trámite previo).",
                        "No se solicitan datos personales reales por este asistente.",
                    ),
                }
            ),
            "boleto_estudiantil": MappingProxyType(
                {
                    "nombre_oficial": "Boleto Estudiantil",
                    "descripcion": (
                        "Tarifa bonificada para estudiantes regulares de nivel "
                        "primario, secundario, terciario o universitario público."
                    ),
                    "tarifa_bus_usd": 0.60,
                    "tarifa_metro_usd": 0.75,
                    "tarifa_integrada_usd": 1.05,
                    "descuento_sobre_tarifa_general": "50% de subsidio sobre tarifa general",
                    "descuento_transbordo": (
                        "Transbordo integrado sin costo adicional dentro de 90 minutos "
                        "hasta 4 viajes diarios en días hábiles lectivos."
                    ),
                    "requisitos_acreditacion": (
                        "Constancia de alumno regular del ciclo lectivo vigente presentada en centro de atención.",
                        "Tarjeta ciudadana personalizada habilitada en perfil estudiantil (renovación anual).",
                    ),
                }
            ),
            "adulto_mayor": MappingProxyType(
                {
                    "nombre_oficial": "Adulto Mayor",
                    "descripcion": (
                        "Tarifa preferencial destinada a personas mayores de 65 años "
                        "y personas jubiladas o pensionadas habilitadas."
                    ),
                    "tarifa_bus_usd": 0.50,
                    "tarifa_metro_usd": 0.60,
                    "tarifa_integrada_usd": 0.85,
                    "descuento_sobre_tarifa_general": "58% de subsidio sobre tarifa general",
                    "descuento_transbordo": (
                        "Transbordo bonificado al 75% dentro de 120 minutos en toda la "
                        "red pública urbana."
                    ),
                    "requisitos_acreditacion": (
                        "Acreditación presencial única de edad (65+) o condición previsional en ventanilla de movilidad.",
                        "Tarjeta ciudadana con beneficio de adulto mayor activado (vigencia bienal).",
                    ),
                }
            ),
            "tarifa_social": MappingProxyType(
                {
                    "nombre_oficial": "Tarifa Social",
                    "descripcion": (
                        "Subsidio tarifario municipal orientado a hogares inscriptos "
                        "en programas sociales públicos o con ingresos bajos."
                    ),
                    "tarifa_bus_usd": 0.55,
                    "tarifa_metro_usd": 0.65,
                    "tarifa_integrada_usd": 0.95,
                    "descuento_sobre_tarifa_general": "55% de subsidio sobre tarifa general",
                    "descuento_transbordo": (
                        "55% de descuento acumulado en transbordos realizados dentro "
                        "de una ventana de 120 minutos."
                    ),
                    "requisitos_acreditacion": (
                        "Constancia de pertenencia a padrón de asistencia social presentada presencialmente.",
                        "Tarjeta ciudadana vinculada al beneficio social (revalidación anual).",
                    ),
                }
            ),
        }
    )
)

_CANALES_RECARGA: tuple[str, ...] = (
    "Terminales automáticas en estaciones de metro y centros de transbordo",
    "Puntos de recarga habilitados en comercios y kioscos adheridos",
    "Portal ciudadano de recarga electrónica (entorno simulado sin pagos reales)",
)

_ALIAS_CATEGORIAS_TARIFA: MappingProxyType[str, str] = MappingProxyType(
    {
        "tarifa general": "tarifa_general",
        "general": "tarifa_general",
        "comun": "tarifa_general",
        "tarifa comun": "tarifa_general",
        "regular": "tarifa_general",
        "pasaje general": "tarifa_general",
        "boleto estudiantil": "boleto_estudiantil",
        "estudiantil": "boleto_estudiantil",
        "estudiante": "boleto_estudiantil",
        "estudiantes": "boleto_estudiantil",
        "tarifa estudiantil": "boleto_estudiantil",
        "boleto escolar": "boleto_estudiantil",
        "universitario": "boleto_estudiantil",
        "adulto mayor": "adulto_mayor",
        "adultos mayores": "adulto_mayor",
        "tercera edad": "adulto_mayor",
        "jubilado": "adulto_mayor",
        "jubilados": "adulto_mayor",
        "mayores": "adulto_mayor",
        "tarifa adulto mayor": "adulto_mayor",
        "tarifa social": "tarifa_social",
        "social": "tarifa_social",
        "subsidio": "tarifa_social",
        "tarifa subsidiada": "tarifa_social",
        "subsidiada": "tarifa_social",
        "beneficiario social": "tarifa_social",
    }
)

_TIPOS_VEHICULO_ORDEN: tuple[str, ...] = (
    "automovil_particular",
    "motocicleta",
    "vehiculo_comercial",
    "transporte_escolar",
)

VEHICULOS_RTV_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = MappingProxyType(
    {
        "automovil_particular": MappingProxyType(
            {
                "nombre_oficial": "Automóvil Particular",
                "descripcion": (
                    "Vehículo liviano de uso particular destinado al traslado de "
                    "pasajeros sin fines comerciales."
                ),
                "periodicidad": "Anual (obligatoria a partir de los 3 años de antigüedad)",
                "vigencia_oblea_meses": 12,
                "tasa_simulada_usd": 35.0,
                "duracion_estimada_minutos": 25,
                "lista_verificacion": (
                    "Sistema de frenos de servicio y estacionamiento en rodillos.",
                    "Luces reglamentarias (bajas, altas, giro, freno y marcha atrás).",
                    "Estado y profundidad de dibujo de neumáticos (mínimo 1,6 mm).",
                    "Dirección, tren delantero, amortiguadores y suspensión.",
                    "Emisión de gases contaminantes y nivel de ruidos de escape.",
                    "Cinturones de seguridad, parabrisas, limpiaparabrisas, matafuego vigente y balizas triangulares.",
                ),
                "documentacion_presencial_no_pii": (
                    "Comprobante de turno RTV confirmado (RTV-YYYYMMDD-XXXX).",
                    "Cédula de identificación vehicular en formato físico al presentarse en planta (no la envíe por chat).",
                    "Comprobante de seguro automotor obligatorio vigente al acudir presencialmente.",
                ),
            }
        ),
        "motocicleta": MappingProxyType(
            {
                "nombre_oficial": "Motocicleta",
                "descripcion": (
                    "Motovehículo particular de dos o tres ruedas de circulación urbana "
                    "o interurbana."
                ),
                "periodicidad": "Anual (obligatoria a partir del primer año de antigüedad)",
                "vigencia_oblea_meses": 12,
                "tasa_simulada_usd": 20.0,
                "duracion_estimada_minutos": 20,
                "lista_verificacion": (
                    "Freno delantero y trasero con eficiencia reglamentaria.",
                    "Faro delantero, luz trasera de posición, freno y luces de giro.",
                    "Neumáticos sin deformaciones y profundidad de dibujo mínima de 1,0 mm.",
                    "Espejos retrovisores obligatorios, bocina y chasis sin fisuras.",
                    "Control de nivel sonoro del caño de escape y emisiones.",
                ),
                "documentacion_presencial_no_pii": (
                    "Comprobante de turno RTV confirmado (RTV-YYYYMMDD-XXXX).",
                    "Documentación física del motovehículo al presentarse en planta (no comparta patentes reales por chat).",
                    "Comprobante de cobertura de seguro obligatorio vigente al asistir.",
                ),
            }
        ),
        "vehiculo_comercial": MappingProxyType(
            {
                "nombre_oficial": "Vehículo Comercial",
                "descripcion": (
                    "Utilitario, furgón o vehículo de carga liviana afectado a "
                    "actividades comerciales o logística urbana."
                ),
                "periodicidad": "Semestral (cada 6 meses)",
                "vigencia_oblea_meses": 6,
                "tasa_simulada_usd": 55.0,
                "duracion_estimada_minutos": 35,
                "lista_verificacion": (
                    "Sistema de frenos completos, suspensión reforzada y dirección.",
                    "Luces reglamentarias, bandas retrorreflectivas y señalización de carga.",
                    "Neumáticos con índice de carga acorde y auxilio en condiciones.",
                    "Emisiones contaminantes (opacidad diésel o gases nafta).",
                    "Matafuego reglamentario de mayor capacidad, botiquín y balizas.",
                ),
                "documentacion_presencial_no_pii": (
                    "Comprobante de turno RTV confirmado (RTV-YYYYMMDD-XXXX).",
                    "Habilitación comercial del vehículo y documentación física en planta (nunca por chat).",
                    "Constancia de seguro comercial vigente al momento de la inspección.",
                ),
            }
        ),
        "transporte_escolar": MappingProxyType(
            {
                "nombre_oficial": "Transporte Escolar",
                "descripcion": (
                    "Unidad habilitada para el traslado regulado de estudiantes con "
                    "exigencias reforzadas de seguridad activa y pasiva."
                ),
                "periodicidad": "Cuatrimestral (antes de cada ciclo lectivo y control intermedio)",
                "vigencia_oblea_meses": 4,
                "tasa_simulada_usd": 45.0,
                "duracion_estimada_minutos": 40,
                "lista_verificacion": (
                    "Frenos, suspensión, dirección y neumáticos con estándar reforzado.",
                    "Cinturones de seguridad individuales en todas las plazas habilitadas.",
                    "Salidas de emergencia señalizadas, martillos de seguridad y puertas operativas.",
                    "Pintura y señalética escolar reglamentaria, luces perimetrales y espejos auxiliares.",
                    "Matafuego vigente, botiquín completo y control de gases contaminantes.",
                ),
                "documentacion_presencial_no_pii": (
                    "Comprobante de turno RTV confirmado (RTV-YYYYMMDD-XXXX).",
                    "Habilitación municipal de transporte escolar en formato físico al asistir a planta.",
                    "Constancia de seguro de pasajeros transportados vigente en ventanilla.",
                ),
            }
        ),
    }
)

_ALIAS_TIPOS_VEHICULO: MappingProxyType[str, str] = MappingProxyType(
    {
        "automovil particular": "automovil_particular",
        "automovil": "automovil_particular",
        "auto": "automovil_particular",
        "auto particular": "automovil_particular",
        "coche": "automovil_particular",
        "carro": "automovil_particular",
        "vehiculo particular": "automovil_particular",
        "particular": "automovil_particular",
        "motocicleta": "motocicleta",
        "moto": "motocicleta",
        "motovehiculo": "motocicleta",
        "ciclomotor": "motocicleta",
        "vehiculo comercial": "vehiculo_comercial",
        "comercial": "vehiculo_comercial",
        "utilitario": "vehiculo_comercial",
        "furgon": "vehiculo_comercial",
        "camioneta comercial": "vehiculo_comercial",
        "carga liviana": "vehiculo_comercial",
        "transporte escolar": "transporte_escolar",
        "escolar": "transporte_escolar",
        "micro escolar": "transporte_escolar",
        "bus escolar": "transporte_escolar",
        "autobus escolar": "transporte_escolar",
    }
)

PLANTAS_RTV_DISPONIBLES: tuple[str, ...] = (
    "Planta RTV Central",
    "Planta RTV Norte",
    "Planta RTV Sur",
)

_ALIAS_PLANTAS_RTV: MappingProxyType[str, str] = MappingProxyType(
    {
        "central": "Planta RTV Central",
        "planta central": "Planta RTV Central",
        "rtv central": "Planta RTV Central",
        "planta rtv central": "Planta RTV Central",
        "vtv central": "Planta RTV Central",
        "norte": "Planta RTV Norte",
        "planta norte": "Planta RTV Norte",
        "rtv norte": "Planta RTV Norte",
        "planta rtv norte": "Planta RTV Norte",
        "vtv norte": "Planta RTV Norte",
        "sur": "Planta RTV Sur",
        "planta sur": "Planta RTV Sur",
        "rtv sur": "Planta RTV Sur",
        "planta rtv sur": "Planta RTV Sur",
        "vtv sur": "Planta RTV Sur",
    }
)

PLANTAS_RTV_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = MappingProxyType(
    {
        "Planta RTV Central": MappingProxyType(
            {
                "zona": "Corredor Central (planta sintética demostrativa)",
                "horario_atencion": "Lunes a viernes de 08:00 a 18:00; sábados de 08:30 a 13:00",
                "lineas_inspeccion": 4,
            }
        ),
        "Planta RTV Norte": MappingProxyType(
            {
                "zona": "Parque Industrial Norte (planta sintética demostrativa)",
                "horario_atencion": "Lunes a viernes de 08:00 a 17:00",
                "lineas_inspeccion": 3,
            }
        ),
        "Planta RTV Sur": MappingProxyType(
            {
                "zona": "Acceso Sur (planta sintética demostrativa)",
                "horario_atencion": "Lunes a viernes de 07:30 a 17:30; sábados de 08:00 a 12:30",
                "lineas_inspeccion": 3,
            }
        ),
    }
)

AGENDA_TURNOS_RTV: MappingProxyType[
    str, MappingProxyType[str, MappingProxyType[str, tuple[str, ...]]]
] = MappingProxyType(
    {
        "automovil_particular": MappingProxyType(
            {
                "Planta RTV Central": MappingProxyType(
                    {
                        "2026-12-01": ("09:00", "11:00", "14:30"),
                        "2026-12-02": ("08:30", "15:00"),
                    }
                ),
                "Planta RTV Norte": MappingProxyType(
                    {
                        "2026-12-01": ("09:30", "13:00"),
                        "2026-12-03": ("10:00", "15:30"),
                    }
                ),
                "Planta RTV Sur": MappingProxyType(
                    {
                        "2026-12-02": ("08:00", "11:30"),
                        "2026-12-03": ("13:30", "16:00"),
                    }
                ),
            }
        ),
        "motocicleta": MappingProxyType(
            {
                "Planta RTV Central": MappingProxyType(
                    {
                        "2026-12-01": ("08:30", "10:30", "15:00"),
                        "2026-12-03": ("09:00", "14:00"),
                    }
                ),
                "Planta RTV Norte": MappingProxyType(
                    {
                        "2026-12-01": ("09:00", "11:30"),
                        "2026-12-02": ("10:30", "14:30"),
                    }
                ),
                "Planta RTV Sur": MappingProxyType(
                    {
                        "2026-12-01": ("10:00", "15:30"),
                        "2026-12-02": ("09:00", "13:00"),
                    }
                ),
            }
        ),
        "vehiculo_comercial": MappingProxyType(
            {
                "Planta RTV Central": MappingProxyType(
                    {
                        "2026-12-01": ("08:00", "12:00"),
                        "2026-12-02": ("09:30", "14:00"),
                    }
                ),
                "Planta RTV Norte": MappingProxyType(
                    {
                        "2026-12-01": ("10:00", "14:30"),
                        "2026-12-03": ("09:00", "15:00"),
                    }
                ),
                "Planta RTV Sur": MappingProxyType(
                    {
                        "2026-12-02": ("08:30", "12:30"),
                        "2026-12-03": ("10:30", "14:30"),
                    }
                ),
            }
        ),
        "transporte_escolar": MappingProxyType(
            {
                "Planta RTV Central": MappingProxyType(
                    {
                        "2026-12-01": ("09:30", "13:30"),
                        "2026-12-03": ("08:30", "14:30"),
                    }
                ),
                "Planta RTV Norte": MappingProxyType(
                    {
                        "2026-12-02": ("08:30", "12:00"),
                        "2026-12-03": ("14:00",),
                    }
                ),
                "Planta RTV Sur": MappingProxyType(
                    {
                        "2026-12-01": ("11:00", "15:00"),
                        "2026-12-02": ("10:00",),
                    }
                ),
            }
        ),
    }
)

EXPEDIENTES_TRANSITO_SINTETICOS: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "MOV-1001": MappingProxyType(
                {
                    "estado_descargo": "Descargo en evaluación",
                    "motivo_referencia": "Estacionamiento en zona restringida (expediente sintético)",
                    "dependencia": "Juzgado Administrativo de Faltas — Sede Central",
                    "fecha_presentacion": "2026-11-18",
                    "fecha_estimada_resolucion": "2026-12-04",
                    "siguiente_paso": (
                        "Su descargo MOV-1001 se encuentra bajo revisión documental del "
                        "área de faltas; vuelva a consultar a partir del 2026-12-04 para "
                        "conocer la resolución administrativa."
                    ),
                    "documentos_pendientes": (),
                }
            ),
            "MOV-1002": MappingProxyType(
                {
                    "estado_descargo": "Resuelto favorablemente — Anulado",
                    "motivo_referencia": "Cruce con señalización en mantenimiento (expediente sintético)",
                    "dependencia": "Juzgado Administrativo de Faltas — Sede Norte",
                    "fecha_presentacion": "2026-11-08",
                    "fecha_estimada_resolucion": "2026-11-20",
                    "siguiente_paso": (
                        "El descargo MOV-1002 fue resuelto favorablemente y el acta "
                        "sintética quedó anulada sin saldo a abonar. Puede conservar el "
                        "código MOV-1002 como comprobante de cierre."
                    ),
                    "documentos_pendientes": (),
                }
            ),
            "MOV-1003": MappingProxyType(
                {
                    "estado_descargo": "Audiencia programada",
                    "motivo_referencia": "Exceso de velocidad en corredor urbano (expediente sintético)",
                    "dependencia": "Juzgado Administrativo de Faltas — Sede Sur",
                    "fecha_presentacion": "2026-11-14",
                    "fecha_estimada_resolucion": "2026-12-02",
                    "siguiente_paso": (
                        "Tiene audiencia administrativa programada para el 2026-12-02 a "
                        "las 10:30 en Sede Sur indicando el expediente MOV-1003. Lleve "
                        "únicamente la documentación respaldatoria solicitada en formato físico."
                    ),
                    "documentos_pendientes": (
                        "Constancia física de prueba o descargo ampliatorio firmada (opcional para la audiencia)",
                    ),
                }
            ),
            "MOV-1004": MappingProxyType(
                {
                    "estado_descargo": "Resolución firme — Pago voluntario habilitado",
                    "motivo_referencia": "Circulación con oblea RTV vencida (expediente sintético)",
                    "dependencia": "Juzgado Administrativo de Faltas — Sede Central",
                    "fecha_presentacion": "2026-11-04",
                    "fecha_estimada_resolucion": "2026-11-19",
                    "siguiente_paso": (
                        "El expediente MOV-1004 cuenta con resolución firme y beneficio "
                        "de pago voluntario bonificado habilitado por 15 días hábiles "
                        "mediante los canales municipales oficiales (este asistente no "
                        "procesa pagos ni solicita tarjetas)."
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
    """Detects real PII, real license plates, or credentials inside bounded input (SEC-W2-01-01)."""
    acotado = texto[:MAX_PII_SCAN_LEN]
    return any(patron.search(acotado) for patron in _PII_Y_PATENTES_PATTERNS)


def _categorias_tarifa_lista() -> list[str]:
    """Returns a fresh list of official Spanish public transit fare categories."""
    return [
        TARIFAS_TRANSPORTE_CATALOGO[k]["nombre_oficial"]
        for k in _CATEGORIAS_TARIFA_ORDEN
    ]


def _tipos_vehiculo_lista() -> list[str]:
    """Returns a fresh list of official Spanish RTV vehicle types."""
    return [
        VEHICULOS_RTV_CATALOGO[k]["nombre_oficial"] for k in _TIPOS_VEHICULO_ORDEN
    ]


def _resolver_categoria_tarifa(categoria: str) -> str | None:
    """Resolves a Spanish transit fare category alias to its canonical key."""
    if not isinstance(categoria, str):
        return None
    limpio = categoria.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_CATEGORIAS_TARIFA.get(_normalizar_clave(limpio))


def _resolver_tipo_vehiculo(tipo_vehiculo: str) -> str | None:
    """Resolves a Spanish vehicle type alias to its canonical RTV catalog key."""
    if not isinstance(tipo_vehiculo, str):
        return None
    limpio = tipo_vehiculo.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_TIPOS_VEHICULO.get(_normalizar_clave(limpio))


def _resolver_planta_rtv(planta: str) -> str | None:
    """Resolves a Spanish RTV station alias to its canonical synthetic station name."""
    if not isinstance(planta, str):
        return None
    limpio = planta.strip()
    if not limpio or len(limpio) > MAX_INPUT_LEN:
        return None
    return _ALIAS_PLANTAS_RTV.get(_normalizar_clave(limpio))


def _error_tipo_vehiculo_no_reconocido() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported vehicle types."""
    return {
        "estado": "error",
        "codigo_error": "TIPO_VEHICULO_NO_RECONOCIDO",
        "mensaje": (
            "No se reconoció el tipo de vehículo solicitado para revisión técnica "
            "vehicular (RTV/VTV). Indique uno de los tipos de vehículo disponibles."
        ),
        "tipos_vehiculo_disponibles": _tipos_vehiculo_lista(),
    }


def _error_planta_rtv_no_valida() -> dict[str, Any]:
    """Builds the standard Spanish error payload for unsupported RTV stations."""
    return {
        "estado": "error",
        "codigo_error": "PLANTA_RTV_NO_VALIDA",
        "mensaje": (
            "La planta de revisión técnica vehicular indicada no es válida. "
            "Seleccione una de las plantas RTV disponibles."
        ),
        "plantas_disponibles": list(PLANTAS_RTV_DISPONIBLES),
    }


def _formatear_fechas_planta(
    fechas_map: MappingProxyType[str, tuple[str, ...]],
) -> list[dict[str, Any]]:
    """Converts immutable RTV schedule mappings into freshly allocated JSON-ready dicts."""
    return [
        {"fecha": fecha, "horarios": list(horarios)}
        for fecha, horarios in fechas_map.items()
    ]


def consultar_tarifas_transporte_publico(
    categoria_usuario: str = "",
) -> dict[str, Any]:
    """Consulta tarifas y subsidios simulados de transporte público urbano.

    Args:
        categoria_usuario: Filtro opcional de categoría de tarifa en español
            ("Tarifa General", "Boleto Estudiantil", "Adulto Mayor" o
            "Tarifa Social"). Si se omite, devuelve todas las categorías.

    Returns:
        Diccionario en español con tarifas de bus, metro, integrada, descuentos
        de transbordo y canales de recarga, o un error estructurado.
    """
    if not isinstance(categoria_usuario, str):
        return {
            "estado": "error",
            "codigo_error": "CATEGORIA_TARIFA_INVALIDA",
            "mensaje": (
                "La categoría de usuario debe ser un texto breve en español "
                "(por ejemplo: Tarifa General, Boleto Estudiantil, Adulto Mayor o Tarifa Social)."
            ),
            "categorias_soportadas": _categorias_tarifa_lista(),
        }

    limpio = categoria_usuario.strip()
    if len(limpio) > MAX_INPUT_LEN:
        return {
            "estado": "error",
            "codigo_error": "CATEGORIA_TARIFA_INVALIDA",
            "mensaje": (
                "La categoría de usuario supera la longitud máxima permitida "
                "(120 caracteres)."
            ),
            "categorias_soportadas": _categorias_tarifa_lista(),
        }

    filtro_aplicado = ""
    if not limpio:
        claves = _CATEGORIAS_TARIFA_ORDEN
    else:
        cat_key = _resolver_categoria_tarifa(limpio)
        if cat_key is None:
            return {
                "estado": "error",
                "codigo_error": "CATEGORIA_TARIFA_NO_RECONOCIDA",
                "mensaje": (
                    "No se reconoció la categoría de tarifa de transporte público "
                    "solicitada. Consulte una de las categorías soportadas o deje "
                    "el filtro vacío para listar todas las tarifas."
                ),
                "categorias_soportadas": _categorias_tarifa_lista(),
            }
        filtro_aplicado = TARIFAS_TRANSPORTE_CATALOGO[cat_key]["nombre_oficial"]
        claves = (cat_key,)

    tarifas = [
        {
            "codigo_categoria": key,
            "categoria": TARIFAS_TRANSPORTE_CATALOGO[key]["nombre_oficial"],
            "descripcion": TARIFAS_TRANSPORTE_CATALOGO[key]["descripcion"],
            "tarifa_bus_usd": TARIFAS_TRANSPORTE_CATALOGO[key]["tarifa_bus_usd"],
            "tarifa_metro_usd": TARIFAS_TRANSPORTE_CATALOGO[key]["tarifa_metro_usd"],
            "tarifa_integrada_usd": TARIFAS_TRANSPORTE_CATALOGO[key][
                "tarifa_integrada_usd"
            ],
            "descuento_sobre_tarifa_general": TARIFAS_TRANSPORTE_CATALOGO[key][
                "descuento_sobre_tarifa_general"
            ],
            "descuento_transbordo": TARIFAS_TRANSPORTE_CATALOGO[key][
                "descuento_transbordo"
            ],
            "requisitos_acreditacion": list(
                TARIFAS_TRANSPORTE_CATALOGO[key]["requisitos_acreditacion"]
            ),
        }
        for key in claves
    ]

    return {
        "estado": "ok",
        "filtro_categoria": filtro_aplicado,
        "total_categorias": len(tarifas),
        "tarifas": tarifas,
        "canales_recarga": list(_CANALES_RECARGA),
        "categorias_soportadas": _categorias_tarifa_lista(),
        "aviso_alcance": _AVISO_ALCANCE,
        "simulado": True,
    }


def consultar_requisitos_revision_vehicular(
    tipo_vehiculo: str,
) -> dict[str, Any]:
    """Consulta requisitos, lista de verificación, tasa simulada y agenda de RTV/VTV.

    Args:
        tipo_vehiculo: Tipo de vehículo en español ("Automóvil Particular",
            "Motocicleta", "Vehículo Comercial" o "Transporte Escolar").

    Returns:
        Diccionario en español con lista de verificación, periodicidad, tasa
        simulada, documentación presencial sin PII y disponibilidad de plantas,
        o un error estructurado.
    """
    veh_key = _resolver_tipo_vehiculo(tipo_vehiculo)
    if veh_key is None:
        return _error_tipo_vehiculo_no_reconocido()

    ficha = VEHICULOS_RTV_CATALOGO[veh_key]
    disponibilidad_plantas = [
        {
            "planta": nombre_planta,
            "zona": PLANTAS_RTV_CATALOGO[nombre_planta]["zona"],
            "horario_atencion": PLANTAS_RTV_CATALOGO[nombre_planta][
                "horario_atencion"
            ],
            "lineas_inspeccion": PLANTAS_RTV_CATALOGO[nombre_planta][
                "lineas_inspeccion"
            ],
            "fechas": _formatear_fechas_planta(
                AGENDA_TURNOS_RTV[veh_key][nombre_planta]
            ),
        }
        for nombre_planta in PLANTAS_RTV_DISPONIBLES
    ]

    return {
        "estado": "ok",
        "codigo_tipo_vehiculo": veh_key,
        "tipo_vehiculo": ficha["nombre_oficial"],
        "descripcion": ficha["descripcion"],
        "periodicidad": ficha["periodicidad"],
        "vigencia_oblea_meses": ficha["vigencia_oblea_meses"],
        "tasa_simulada_usd": ficha["tasa_simulada_usd"],
        "duracion_estimada_minutos": ficha["duracion_estimada_minutos"],
        "lista_verificacion": list(ficha["lista_verificacion"]),
        "documentacion_presencial_no_pii": list(
            ficha["documentacion_presencial_no_pii"]
        ),
        "plantas_disponibles": list(PLANTAS_RTV_DISPONIBLES),
        "disponibilidad_plantas": disponibilidad_plantas,
        "tipos_vehiculo_disponibles": _tipos_vehiculo_lista(),
        "aviso_alcance": _AVISO_ALCANCE,
        "simulado": True,
    }


def agendar_revision_tecnica_vehicular(
    tipo_vehiculo: str,
    planta: str,
    fecha: str,
    horario: str,
    referencia_ciudadano: str = "CIUDADANO-DEMO",
) -> dict[str, Any]:
    """Agenda una revisión técnica vehicular (RTV/VTV) simulada con código RTV-YYYYMMDD-XXXX.

    Valida disponibilidad sobre la ventana fija 2026-12-01..2026-12-03 en 3 plantas
    sintéticas y rechaza activamente patentes reales y datos personales (Zero-PII).

    Args:
        tipo_vehiculo: Tipo de vehículo en español ("Automóvil Particular",
            "Motocicleta", "Vehículo Comercial" o "Transporte Escolar").
        planta: Planta RTV sintética ("Planta RTV Central", "Planta RTV Norte"
            o "Planta RTV Sur").
        fecha: Fecha del turno en formato ISO YYYY-MM-DD.
        horario: Horario del turno en formato 24 horas HH:MM.
        referencia_ciudadano: Identificador sintético corto sin patentes reales
            ni datos personales (por defecto "CIUDADANO-DEMO").

    Returns:
        Diccionario en español con la confirmación del turno RTV o un error estructurado.
    """
    if isinstance(referencia_ciudadano, str) and _contiene_pii_real(referencia_ciudadano):
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad, no ingrese patentes o matrículas reales ni datos "
                "personales reales (correo electrónico, teléfono o documento real). "
                "Utilice una referencia sintética como CIUDADANO-DEMO."
            ),
        }

    veh_key = _resolver_tipo_vehiculo(tipo_vehiculo)
    if veh_key is None:
        return _error_tipo_vehiculo_no_reconocido()

    planta_canonica = _resolver_planta_rtv(planta)
    if planta_canonica is None:
        return _error_planta_rtv_no_valida()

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
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad, no ingrese patentes o matrículas reales ni datos "
                "personales reales (correo electrónico, teléfono o documento real). "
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

    agenda_planta = AGENDA_TURNOS_RTV[veh_key][planta_canonica]
    horarios_fecha = agenda_planta.get(fecha_limpia, ())
    if horario_limpio not in horarios_fecha:
        return {
            "estado": "error",
            "codigo_error": "HORARIO_NO_DISPONIBLE",
            "mensaje": (
                f"El horario {horario_limpio} del {fecha_limpia} no está disponible "
                f"para {VEHICULOS_RTV_CATALOGO[veh_key]['nombre_oficial']} en {planta_canonica}."
            ),
            "horarios_disponibles_en_planta": _formatear_fechas_planta(agenda_planta),
        }

    ref_normalizada = ref_limpia.upper()
    clave_hash = (
        f"{veh_key}|{planta_canonica}|{fecha_limpia}|{horario_limpio}|{ref_normalizada}"
    )
    sufijo = hashlib.sha256(clave_hash.encode("utf-8")).hexdigest()[:4].upper()
    codigo_confirmacion = f"RTV-{fecha_limpia.replace('-', '')}-{sufijo}"

    return {
        "estado": "confirmado",
        "codigo_confirmacion": codigo_confirmacion,
        "tipo_vehiculo": VEHICULOS_RTV_CATALOGO[veh_key]["nombre_oficial"],
        "planta": planta_canonica,
        "fecha": fecha_limpia,
        "horario": horario_limpio,
        "referencia_ciudadano": ref_normalizada,
        "tasa_simulada_usd": VEHICULOS_RTV_CATALOGO[veh_key]["tasa_simulada_usd"],
        "instrucciones": (
            f"Preséntese 15 minutos antes en {planta_canonica} con su código de "
            "confirmación y la documentación física vehicular requerida. No se "
            "almacenan patentes reales ni datos personales."
        ),
        "aviso_alcance": _AVISO_ALCANCE,
        "simulado": True,
    }


def consultar_estado_descargo_transito(id_expediente: str) -> dict[str, Any]:
    """Consulta el estado de un descargo de infracción de tránsito sintético (MOV-XXXX).

    Args:
        id_expediente: Código identificador del expediente en formato MOV-XXXX
            (por ejemplo, "MOV-1001" o "MOV-1002").

    Returns:
        Diccionario en español con el estado y siguiente paso del descargo o
        un error estructurado.
    """
    if not isinstance(id_expediente, str):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_EXPEDIENTE_INVALIDO",
            "mensaje": (
                "El formato del identificador de expediente no es válido. "
                "Utilice el formato MOV-XXXX (por ejemplo, MOV-1001)."
            ),
        }

    limpio = id_expediente.strip().upper()
    if not _EXPEDIENTE_ID_RE.match(limpio) and _contiene_pii_real(id_expediente):
        return {
            "estado": "error",
            "codigo_error": "DATO_PERSONAL_NO_PERMITIDO",
            "mensaje": (
                "Por seguridad, no ingrese patentes o matrículas reales ni datos "
                "personales reales (correo electrónico, teléfono o documento real). "
                "Utilice únicamente un identificador sintético válido en formato MOV-XXXX."
            ),
        }
    if len(limpio) > MAX_INPUT_LEN or not _EXPEDIENTE_ID_RE.match(limpio):
        return {
            "estado": "error",
            "codigo_error": "FORMATO_EXPEDIENTE_INVALIDO",
            "mensaje": (
                "El formato del identificador de expediente no es válido. "
                "Utilice el formato MOV-XXXX (por ejemplo, MOV-1001)."
            ),
        }

    registro = EXPEDIENTES_TRANSITO_SINTETICOS.get(limpio)
    if registro is None:
        return {
            "estado": "error",
            "codigo_error": "EXPEDIENTE_NO_ENCONTRADO",
            "mensaje": (
                f"No se encontró un descargo de tránsito registrado con el expediente {limpio}. "
                "Verifique el identificador e inténtelo nuevamente."
            ),
        }

    return {
        "estado": "ok",
        "id_expediente": limpio,
        "estado_descargo": registro["estado_descargo"],
        "motivo_referencia": registro["motivo_referencia"],
        "dependencia": registro["dependencia"],
        "fecha_presentacion": registro["fecha_presentacion"],
        "fecha_estimada_resolucion": registro["fecha_estimada_resolucion"],
        "siguiente_paso": registro["siguiente_paso"],
        "documentos_pendientes": list(registro["documentos_pendientes"]),
        "aviso_alcance": _AVISO_ALCANCE,
        "simulado": True,
    }
