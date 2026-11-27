"""Exhaustive deterministic unit tests for Spanish mobility & transit tools in `app.tools`."""
from __future__ import annotations

import re

import pytest

from app.tools import (
    MAX_INPUT_LEN,
    MAX_PII_SCAN_LEN,
    PLANTAS_RTV_DISPONIBLES,
    _contiene_pii_real,
    _resolver_categoria_tarifa,
    _resolver_planta_rtv,
    _resolver_tipo_vehiculo,
    agendar_revision_tecnica_vehicular,
    consultar_estado_descargo_transito,
    consultar_requisitos_revision_vehicular,
    consultar_tarifas_transporte_publico,
)


@pytest.mark.parametrize(
    ("alias", "expected_code", "expected_name"),
    [
        ("Tarifa General", "tarifa_general", "Tarifa General"),
        ("general", "tarifa_general", "Tarifa General"),
        ("común", "tarifa_general", "Tarifa General"),
        ("Boleto Estudiantil", "boleto_estudiantil", "Boleto Estudiantil"),
        ("estudiantil", "boleto_estudiantil", "Boleto Estudiantil"),
        ("estudiante", "boleto_estudiantil", "Boleto Estudiantil"),
        ("Adulto Mayor", "adulto_mayor", "Adulto Mayor"),
        ("jubilados", "adulto_mayor", "Adulto Mayor"),
        ("tercera edad", "adulto_mayor", "Adulto Mayor"),
        ("Tarifa Social", "tarifa_social", "Tarifa Social"),
        ("subsidiada", "tarifa_social", "Tarifa Social"),
    ],
)
def test_consultar_tarifas_transporte_publico_aliases(
    alias: str,
    expected_code: str,
    expected_name: str,
) -> None:
    """Verifies all 4 transit fare categories and Spanish aliases resolve deterministically."""
    res = consultar_tarifas_transporte_publico(categoria_usuario=alias)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["filtro_categoria"] == expected_name
    assert res["total_categorias"] == 1
    assert res["tarifas"][0]["codigo_categoria"] == expected_code
    assert res["tarifas"][0]["categoria"] == expected_name
    assert res["tarifas"][0]["tarifa_bus_usd"] > 0
    assert res["tarifas"][0]["tarifa_metro_usd"] > 0
    assert res["tarifas"][0]["tarifa_integrada_usd"] > 0
    assert res["canales_recarga"]
    assert "Asistente Ciudadano para Emisión de Documentos" in res["aviso_alcance"]


def test_consultar_tarifas_transporte_publico_unfiltered_and_errors() -> None:
    """Verifies unfiltered fare listing and structured Spanish errors."""
    all_fares = consultar_tarifas_transporte_publico()
    assert all_fares["estado"] == "ok"
    assert all_fares["simulado"] is True
    assert all_fares["total_categorias"] == 4
    assert [t["categoria"] for t in all_fares["tarifas"]] == [
        "Tarifa General",
        "Boleto Estudiantil",
        "Adulto Mayor",
        "Tarifa Social",
    ]
    assert all_fares["categorias_soportadas"] == [
        "Tarifa General",
        "Boleto Estudiantil",
        "Adulto Mayor",
        "Tarifa Social",
    ]

    unknown = consultar_tarifas_transporte_publico("Turista VIP")
    assert unknown["estado"] == "error"
    assert unknown["codigo_error"] == "CATEGORIA_TARIFA_NO_RECONOCIDA"
    assert unknown["categorias_soportadas"] == all_fares["categorias_soportadas"]

    oversized = consultar_tarifas_transporte_publico("a" * (MAX_INPUT_LEN + 1))
    assert oversized["estado"] == "error"
    assert oversized["codigo_error"] == "CATEGORIA_TARIFA_INVALIDA"


@pytest.mark.parametrize(
    ("alias", "expected_code", "expected_name", "expected_months"),
    [
        ("Automóvil Particular", "automovil_particular", "Automóvil Particular", 12),
        ("auto", "automovil_particular", "Automóvil Particular", 12),
        ("coche", "automovil_particular", "Automóvil Particular", 12),
        ("Motocicleta", "motocicleta", "Motocicleta", 12),
        ("moto", "motocicleta", "Motocicleta", 12),
        ("Vehículo Comercial", "vehiculo_comercial", "Vehículo Comercial", 6),
        ("utilitario", "vehiculo_comercial", "Vehículo Comercial", 6),
        ("Transporte Escolar", "transporte_escolar", "Transporte Escolar", 4),
        ("micro escolar", "transporte_escolar", "Transporte Escolar", 4),
    ],
)
def test_consultar_requisitos_revision_vehicular_aliases(
    alias: str,
    expected_code: str,
    expected_name: str,
    expected_months: int,
) -> None:
    """Verifies all 4 RTV vehicle types, checklists, fees, periodicity, and schedules."""
    res = consultar_requisitos_revision_vehicular(alias)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["codigo_tipo_vehiculo"] == expected_code
    assert res["tipo_vehiculo"] == expected_name
    assert res["vigencia_oblea_meses"] == expected_months
    assert res["tasa_simulada_usd"] > 0
    assert len(res["lista_verificacion"]) >= 5
    assert res["documentacion_presencial_no_pii"]
    assert res["plantas_disponibles"] == list(PLANTAS_RTV_DISPONIBLES)
    assert len(res["disponibilidad_plantas"]) == 3
    for planta_info in res["disponibilidad_plantas"]:
        assert planta_info["fechas"]


@pytest.mark.parametrize(
    "bad_vehicle",
    ["", "   ", "Tractor Agrícola", "Helicóptero", "x" * (MAX_INPUT_LEN + 1)],
)
def test_consultar_requisitos_revision_vehicular_errors(bad_vehicle: str) -> None:
    """Verifies unsupported vehicle types return TIPO_VEHICULO_NO_RECONOCIDO."""
    res = consultar_requisitos_revision_vehicular(bad_vehicle)
    assert res["estado"] == "error"
    assert res["codigo_error"] == "TIPO_VEHICULO_NO_RECONOCIDO"
    assert res["tipos_vehiculo_disponibles"] == [
        "Automóvil Particular",
        "Motocicleta",
        "Vehículo Comercial",
        "Transporte Escolar",
    ]


def test_rec01_every_advertised_label_round_trips_cleanly() -> None:
    """Kaizen REC-01: Every advertised *_soportadas / *_disponibles label MUST round-trip cleanly."""
    fares_ok = consultar_tarifas_transporte_publico()
    fares_err = consultar_tarifas_transporte_publico("desconocida")
    for label in set(fares_ok["categorias_soportadas"]) | set(fares_err["categorias_soportadas"]):
        assert _resolver_categoria_tarifa(label) is not None, f"Failed lookup for {label!r}"
        round_trip = consultar_tarifas_transporte_publico(label)
        assert round_trip["estado"] == "ok", f"Round-trip failed for {label!r}: {round_trip}"
        assert round_trip["filtro_categoria"] == label

    rtv_ok = consultar_requisitos_revision_vehicular("Automóvil Particular")
    rtv_err = consultar_requisitos_revision_vehicular("desconocido")
    for label in (
        set(rtv_ok["tipos_vehiculo_disponibles"]) | set(rtv_err["tipos_vehiculo_disponibles"])
    ):
        assert _resolver_tipo_vehiculo(label) is not None, f"Failed lookup for {label!r}"
        round_trip = consultar_requisitos_revision_vehicular(label)
        assert round_trip["estado"] == "ok", f"Round-trip failed for {label!r}: {round_trip}"
        assert round_trip["tipo_vehiculo"] == label

    planta_err = agendar_revision_tecnica_vehicular(
        "Automóvil Particular", "Planta Este", "2026-12-01", "09:00"
    )
    for planta_label in set(rtv_ok["plantas_disponibles"]) | set(planta_err["plantas_disponibles"]):
        resolved = _resolver_planta_rtv(planta_label)
        assert resolved == planta_label, f"Round-trip failed for {planta_label!r}: got {resolved!r}"


def test_tool_outputs_are_pure_and_immutable_across_calls() -> None:
    """Mutating returned dicts/lists must never mutate internal immutable catalogs."""
    first = consultar_requisitos_revision_vehicular("Automóvil Particular")
    first["lista_verificacion"].append("item inyectado")
    first["disponibilidad_plantas"][0]["fechas"][0]["horarios"].append("23:59")

    second = consultar_requisitos_revision_vehicular("Automóvil Particular")
    assert "item inyectado" not in second["lista_verificacion"]
    assert "23:59" not in second["disponibilidad_plantas"][0]["fechas"][0]["horarios"]

    fares1 = consultar_tarifas_transporte_publico("Boleto Estudiantil")
    fares1["canales_recarga"].append("Canal Falso")
    fares2 = consultar_tarifas_transporte_publico("Boleto Estudiantil")
    assert "Canal Falso" not in fares2["canales_recarga"]


def test_agendar_revision_tecnica_vehicular_deterministic_code() -> None:
    """Verifies deterministic SHA-256 RTV-YYYYMMDD-XXXX code and distinctness."""
    first = agendar_revision_tecnica_vehicular(
        tipo_vehiculo="Automóvil Particular",
        planta="Planta RTV Central",
        fecha="2026-12-01",
        horario="09:00",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    second = agendar_revision_tecnica_vehicular(
        tipo_vehiculo="auto",
        planta="central",
        fecha="2026-12-01",
        horario="09:00",
        referencia_ciudadano="ciudadano-demo",
    )
    different_slot = agendar_revision_tecnica_vehicular(
        tipo_vehiculo="Automóvil Particular",
        planta="Planta RTV Central",
        fecha="2026-12-01",
        horario="11:00",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    different_ref = agendar_revision_tecnica_vehicular(
        tipo_vehiculo="Automóvil Particular",
        planta="Planta RTV Central",
        fecha="2026-12-01",
        horario="09:00",
        referencia_ciudadano="CIUDADANO-02",
    )

    assert first["estado"] == "confirmado"
    assert first["simulado"] is True
    assert first["tipo_vehiculo"] == "Automóvil Particular"
    assert first["planta"] == "Planta RTV Central"
    assert first["referencia_ciudadano"] == "CIUDADANO-DEMO"
    assert re.match(r"^RTV-20261201-[0-9A-F]{4}$", first["codigo_confirmacion"])
    assert first["codigo_confirmacion"] == second["codigo_confirmacion"]
    assert first["codigo_confirmacion"] != different_slot["codigo_confirmacion"]
    assert first["codigo_confirmacion"] != different_ref["codigo_confirmacion"]


def test_agendar_revision_tecnica_vehicular_validation_errors() -> None:
    """Verifies all validation error codes on agendar_revision_tecnica_vehicular."""
    res_veh = agendar_revision_tecnica_vehicular(
        "Tractor Agrícola", "Planta RTV Central", "2026-12-01", "09:00"
    )
    assert res_veh["codigo_error"] == "TIPO_VEHICULO_NO_RECONOCIDO"

    res_planta = agendar_revision_tecnica_vehicular(
        "Automóvil Particular", "Planta Oeste", "2026-12-01", "09:00"
    )
    assert res_planta["codigo_error"] == "PLANTA_RTV_NO_VALIDA"

    for bad_date in ("2026/12/01", "01-12-2026", "2026-02-30", ""):
        res_date = agendar_revision_tecnica_vehicular(
            "Automóvil Particular", "Planta RTV Central", bad_date, "09:00"
        )
        assert res_date["codigo_error"] == "FORMATO_FECHA_INVALIDO"

    for bad_time in ("9am", "9:00", "25:00", "12:60", ""):
        res_time = agendar_revision_tecnica_vehicular(
            "Automóvil Particular", "Planta RTV Central", "2026-12-01", bad_time
        )
        assert res_time["codigo_error"] == "FORMATO_HORARIO_INVALIDO"

    res_unavail = agendar_revision_tecnica_vehicular(
        "Automóvil Particular", "Planta RTV Central", "2026-12-01", "16:30"
    )
    assert res_unavail["codigo_error"] == "HORARIO_NO_DISPONIBLE"
    assert isinstance(res_unavail["horarios_disponibles_en_planta"], list)
    assert res_unavail["horarios_disponibles_en_planta"]

    res_empty_ref = agendar_revision_tecnica_vehicular(
        "Automóvil Particular", "Planta RTV Central", "2026-12-01", "09:00", "   "
    )
    assert res_empty_ref["codigo_error"] == "REFERENCIA_INVALIDA"

    res_long_ref = agendar_revision_tecnica_vehicular(
        "Automóvil Particular",
        "Planta RTV Central",
        "2026-12-01",
        "09:00",
        "CIUDADANO-" + ("X" * 35),
    )
    assert res_long_ref["codigo_error"] == "REFERENCIA_INVALIDA"


def test_agendar_rtv_rejects_real_pii_and_license_plates() -> None:
    """Verifies active Zero-PII & license-plate guard using dynamically constructed inputs."""
    # Construct PII & plate-shaped inputs dynamically so zero raw PII literals appear in source.
    dynamic_rejected_inputs = [
        "ciudadano" + "@" + "ejemplo.invalid",
        ".".join(["123", "456", "789"]) + "-00",
        "1234" + "5678A",
        "X" + "1234" + "567B",
        "".join(["555", "123", "456", "78"]),
        "Bearer " + ("tok" * 6),
        "AI" + "za" + ("AbCdEfGhIj1234567890"),
        # Real license plate shapes (Mercosur AR, classic 3L+3D, ES 4D+3L, Mercosur BR, MX)
        "AB" + " " + "123" + " " + "CD",
        "AB" + "123" + "CD",
        "ABC" + "-" + "123",
        "1234" + " " + "BCD",
        "ABC" + "1D" + "23",
        "ABC" + "-" + "12" + "-" + "34",
    ]
    for candidate in dynamic_rejected_inputs:
        res = agendar_revision_tecnica_vehicular(
            tipo_vehiculo="Automóvil Particular",
            planta="Planta RTV Central",
            fecha="2026-12-01",
            horario="09:00",
            referencia_ciudadano=candidate,
        )
        assert res["estado"] == "error", f"Expected PII/plate rejection for len={len(candidate)}"
        assert res["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"
        assert "patentes" in res["mensaje"].lower()


def test_sec_w2_01_01_contiene_pii_real_bounds_slice_internally() -> None:
    """Kaizen SEC-W2-01-01: _contiene_pii_real() bounds input length internally (texto[:512])."""
    benign_prefix = "A" * (MAX_PII_SCAN_LEN + 100)
    tail_email = "ciudadano" + "@" + "ejemplo.invalid"
    # Email located strictly beyond MAX_PII_SCAN_LEN must not be scanned (proves internal slice).
    assert _contiene_pii_real(benign_prefix + tail_email) is False
    # Email inside the bounded window must still be caught immediately.
    assert _contiene_pii_real("REF-" + tail_email) is True


@pytest.mark.parametrize(
    ("raw_id", "canonical_id", "expected_status", "expected_pending"),
    [
        ("MOV-1001", "MOV-1001", "Descargo en evaluación", 0),
        (" mov-1002 ", "MOV-1002", "Resuelto favorablemente — Anulado", 0),
        ("MOV-1003", "MOV-1003", "Audiencia programada", 1),
        ("mov-1004", "MOV-1004", "Resolución firme — Pago voluntario habilitado", 0),
    ],
)
def test_consultar_estado_descargo_transito_synthetic_registry(
    raw_id: str,
    canonical_id: str,
    expected_status: str,
    expected_pending: int,
) -> None:
    """Verifies all 4 synthetic MOV-XXXX dossiers and case/whitespace normalization."""
    res = consultar_estado_descargo_transito(raw_id)
    assert res["estado"] == "ok"
    assert res["id_expediente"] == canonical_id
    assert res["estado_descargo"] == expected_status
    assert res["motivo_referencia"]
    assert res["dependencia"]
    assert res["fecha_presentacion"]
    assert res["fecha_estimada_resolucion"]
    assert len(res["documentos_pendientes"]) == expected_pending
    assert res["simulado"] is True
    assert isinstance(res["siguiente_paso"], str) and len(res["siguiente_paso"]) >= 20


def test_consultar_estado_descargo_transito_errors() -> None:
    """Verifies EXPEDIENTE_NO_ENCONTRADO and FORMATO_EXPEDIENTE_INVALIDO error paths."""
    not_found = consultar_estado_descargo_transito("MOV-9999")
    assert not_found["estado"] == "error"
    assert not_found["codigo_error"] == "EXPEDIENTE_NO_ENCONTRADO"
    assert "MOV-9999" in not_found["mensaje"]

    for malformed in ("", "   ", "1001", "MOV-12", "MOV-12345", "MOV-ABCD", "SAL-1001", "mov_1001"):
        bad = consultar_estado_descargo_transito(malformed)
        assert bad["estado"] == "error"
        assert bad["codigo_error"] == "FORMATO_EXPEDIENTE_INVALIDO"
        assert "MOV-XXXX" in bad["mensaje"]


def test_kaizen_pii_before_regex_and_synthetic_ref_allowlist() -> None:
    """Verifies KZ-2026-11-27-04 PII-before-regex precedence and synthetic ref allowlist."""
    pii_email = "ciudadano" + "@" + "ejemplo.invalid"
    pii_dni = "1234" + "5678A"

    for pii_val in (pii_email, pii_dni):
        res_lookup = consultar_estado_descargo_transito(pii_val)
        assert res_lookup["estado"] == "error"
        assert res_lookup["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_booking_pii = agendar_revision_tecnica_vehicular("Automóvil Particular", "Planta RTV Central", "fecha-invalida", "09:00", referencia_ciudadano=pii_email)
    assert res_booking_pii["estado"] == "error"
    assert res_booking_pii["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_non_synth = agendar_revision_tecnica_vehicular("Automóvil Particular", "Planta RTV Central", "2026-12-01", "09:00", referencia_ciudadano="AB1234")
    assert res_non_synth["estado"] == "error"
    assert res_non_synth["codigo_error"] == "REFERENCIA_INVALIDA"
