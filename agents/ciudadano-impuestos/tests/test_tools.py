"""Exhaustive deterministic unit tests for Spanish municipal-tax tools in `app.tools`."""
from __future__ import annotations

import math
import re
import time

import pytest

from app.tools import (
    CUOTAS_PERMITIDAS,
    MAX_BASE_IMPONIBLE_USD,
    MAX_INPUT_LEN,
    MIN_BASE_IMPONIBLE_USD,
    _contiene_pii_real,
    consultar_calendario_tributario,
    consultar_estado_expediente_fiscal,
    consultar_requisitos_exencion,
    simular_liquidacion_tributo,
)


@pytest.mark.parametrize(
    ("alias", "expected_code", "expected_name"),
    [
        ("Impuesto Predial / Inmobiliario", "impuesto_predial", "Impuesto Predial / Inmobiliario"),
        ("predial", "impuesto_predial", "Impuesto Predial / Inmobiliario"),
        ("impuesto inmobiliario", "impuesto_predial", "Impuesto Predial / Inmobiliario"),
        ("Patente Automotor", "patente_automotor", "Patente Automotor"),
        ("patente vehicular", "patente_automotor", "Patente Automotor"),
        ("rodado", "patente_automotor", "Patente Automotor"),
        ("Tasa Comercial Municipal", "tasa_comercial", "Tasa Comercial Municipal"),
        ("tasa comercial", "tasa_comercial", "Tasa Comercial Municipal"),
        ("habilitación comercial", "tasa_comercial", "Tasa Comercial Municipal"),
        (
            "Contribución de Servicios Generales",
            "contribucion_servicios",
            "Contribución de Servicios Generales",
        ),
        (
            "servicios generales",
            "contribucion_servicios",
            "Contribución de Servicios Generales",
        ),
        ("ABL", "contribucion_servicios", "Contribución de Servicios Generales"),
    ],
)
def test_consultar_calendario_tributario_aliases(
    alias: str,
    expected_code: str,
    expected_name: str,
) -> None:
    """Verifies all 4 municipal taxes and Spanish aliases resolve deterministically."""
    res = consultar_calendario_tributario(tipo_tributo=alias)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["filtro_tributo"] == expected_name
    assert res["total_tributos"] == 1
    assert len(res["calendario"]) == 1
    entry = res["calendario"][0]
    assert entry["codigo_tributo"] == expected_code
    assert entry["tipo_tributo"] == expected_name
    assert entry["fechas_vencimiento"]
    assert entry["canales_pago_habilitados"]
    assert entry["descuento_pago_anticipado_porcentaje"] > 0
    assert "orientativos" in res["aviso_orientativo"].lower()


def test_consultar_calendario_tributario_unfiltered_and_errors() -> None:
    """Verifies unfiltered tax calendar and structured Spanish error codes."""
    all_info = consultar_calendario_tributario()
    assert all_info["estado"] == "ok"
    assert all_info["simulado"] is True
    assert all_info["total_tributos"] == 4
    expected_names = [
        "Impuesto Predial / Inmobiliario",
        "Patente Automotor",
        "Tasa Comercial Municipal",
        "Contribución de Servicios Generales",
    ]
    assert all_info["tributos_disponibles"] == expected_names
    assert [c["tipo_tributo"] for c in all_info["calendario"]] == expected_names

    for bad_tributo in ("Impuesto a las Ganancias", "IVA", "x" * (MAX_INPUT_LEN + 1)):
        res = consultar_calendario_tributario(tipo_tributo=bad_tributo)
        assert res["estado"] == "error"
        assert res["codigo_error"] == "TRIBUTO_NO_RECONOCIDO"
        assert res["tributos_disponibles"] == expected_names


def test_advertised_labels_round_trip_through_aliases() -> None:
    """Kaizen REC-01: every advertised label in *_disponibles/*_soportadas round-trips cleanly."""
    cal_err = consultar_calendario_tributario(tipo_tributo="Desconocido")
    assert cal_err["estado"] == "error"
    for label in cal_err["tributos_disponibles"]:
        cal_ok = consultar_calendario_tributario(tipo_tributo=label)
        assert cal_ok["estado"] == "ok", f"Advertised tax label failed round-trip: {label!r}"
        assert cal_ok["filtro_tributo"] == label

        sim_ok = simular_liquidacion_tributo(
            tipo_tributo=label,
            base_imponible_usd=10000.0,
            cuotas=1,
            referencia_ciudadano="CIUDADANO-DEMO",
        )
        assert sim_ok["estado"] == "ok", f"Advertised tax label failed simulation: {label!r}"
        assert sim_ok["tipo_tributo"] == label

    ex_err = consultar_requisitos_exencion(categoria="Categoría Inexistente")
    assert ex_err["estado"] == "error"
    for cat_label in ex_err["categorias_exencion_soportadas"]:
        ex_ok = consultar_requisitos_exencion(categoria=cat_label)
        assert ex_ok["estado"] == "ok", f"Advertised exemption label failed round-trip: {cat_label!r}"
        assert ex_ok["categoria"] == cat_label


def test_simular_liquidacion_tributo_deterministic_math_and_codes() -> None:
    """Verifies pure deterministic math across installments and SHA-256 PLAN-20261201-XXXX codes."""
    single = simular_liquidacion_tributo(
        tipo_tributo="Impuesto Predial / Inmobiliario",
        base_imponible_usd=100000,
        cuotas=1,
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    alias_same = simular_liquidacion_tributo(
        tipo_tributo="predial",
        base_imponible_usd=100000.0,
        cuotas=1,
        referencia_ciudadano=" ciudadano-demo ",
    )
    three_inst = simular_liquidacion_tributo(
        tipo_tributo="Impuesto Predial / Inmobiliario",
        base_imponible_usd=100000,
        cuotas=3,
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    six_inst = simular_liquidacion_tributo(
        tipo_tributo="Impuesto Predial / Inmobiliario",
        base_imponible_usd=100000,
        cuotas=6,
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    twelve_inst = simular_liquidacion_tributo(
        tipo_tributo="Impuesto Predial / Inmobiliario",
        base_imponible_usd=100000,
        cuotas=12,
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    different_ref = simular_liquidacion_tributo(
        tipo_tributo="Impuesto Predial / Inmobiliario",
        base_imponible_usd=100000,
        cuotas=1,
        referencia_ciudadano="CIUDADANO-02",
    )

    assert single["estado"] == "ok"
    assert single["simulado"] is True
    assert single["fecha_referencia"] == "2026-12-01"
    assert single["alicuota_anual_porcentaje"] == 0.8
    assert single["monto_base_tributo_usd"] == 800.0
    assert single["descuento_pago_anticipado_porcentaje"] == 10
    assert single["descuento_aplicado_usd"] == 80.0
    assert single["recargo_financiacion_usd"] == 0.0
    assert single["total_estimado_usd"] == 720.0
    assert single["monto_por_cuota_usd"] == 720.0
    assert single["referencia_ciudadano"] == "CIUDADANO-DEMO"
    assert re.match(r"^PLAN-20261201-[0-9A-F]{4}$", single["codigo_plan"])

    assert single["codigo_plan"] == alias_same["codigo_plan"]
    assert single["codigo_plan"] != three_inst["codigo_plan"]
    assert single["codigo_plan"] != different_ref["codigo_plan"]

    assert three_inst["descuento_aplicado_usd"] == 0.0
    assert three_inst["recargo_financiacion_porcentaje"] == 0.0
    assert three_inst["total_estimado_usd"] == 800.0
    assert three_inst["monto_por_cuota_usd"] == 266.67

    assert six_inst["recargo_financiacion_porcentaje"] == 3.0
    assert six_inst["total_estimado_usd"] == 824.0
    assert six_inst["monto_por_cuota_usd"] == 137.33

    assert twelve_inst["recargo_financiacion_porcentaje"] == 6.0
    assert twelve_inst["total_estimado_usd"] == 848.0
    assert twelve_inst["monto_por_cuota_usd"] == 70.67


def test_simular_liquidacion_tributo_validation_errors() -> None:
    """Verifies bounds, cuotas allowlist, NaN/Inf/bool guards, and reference length errors."""
    res_trib = simular_liquidacion_tributo("IVA", 10000, 1)
    assert res_trib["codigo_error"] == "TRIBUTO_NO_RECONOCIDO"

    for bad_base in (
        0,
        -500,
        MIN_BASE_IMPONIBLE_USD - 0.01,
        MAX_BASE_IMPONIBLE_USD + 1,
        math.nan,
        math.inf,
        -math.inf,
        True,
    ):
        res_base = simular_liquidacion_tributo("Patente Automotor", bad_base, 1)  # type: ignore[arg-type]
        assert res_base["estado"] == "error"
        assert res_base["codigo_error"] == "BASE_IMPONIBLE_INVALIDA"

    for bad_cuotas in (0, 2, 4, 9, 24, -1, True):
        res_cuotas = simular_liquidacion_tributo(
            "Patente Automotor", 15000, bad_cuotas  # type: ignore[arg-type]
        )
        assert res_cuotas["estado"] == "error"
        assert res_cuotas["codigo_error"] == "CUOTAS_NO_VALIDAS"
        assert res_cuotas["cuotas_permitidas"] == list(CUOTAS_PERMITIDAS)

    res_empty_ref = simular_liquidacion_tributo("Patente Automotor", 15000, 1, "   ")
    assert res_empty_ref["codigo_error"] == "REFERENCIA_INVALIDA"

    res_long_ref = simular_liquidacion_tributo(
        "Patente Automotor",
        15000,
        1,
        "CIUDADANO-" + ("X" * 35),
    )
    assert res_long_ref["codigo_error"] == "REFERENCIA_INVALIDA"


def test_simular_liquidacion_tributo_rejects_real_pii_and_tax_ids() -> None:
    """Verifies active Zero-PII guard using dynamically constructed negative inputs."""
    # Construct PII-shaped inputs dynamically so zero raw PII literals appear in source files.
    dynamic_pii_inputs = [
        "contribuyente" + "@" + "ejemplo.invalid",
        ".".join(["123", "456", "789"]) + "-00",
        "-".join(["20", "12345678", "9"]),
        ".".join(["12", "345", "678"]) + "-K",
        "ABCD" + "800101" + "XYZ",
        "1234" + "5678A",
        "X" + "1234" + "567B",
        "-".join(["4111", "1111", "1111", "1111"]),
        "".join(["555", "123", "456", "78"]),
        "Bearer " + ("tok" * 6),
        "AI" + "za" + ("AbCdEfGhIj1234567890"),
    ]
    for candidate in dynamic_pii_inputs:
        res = simular_liquidacion_tributo(
            tipo_tributo="Impuesto Predial / Inmobiliario",
            base_imponible_usd=50000,
            cuotas=1,
            referencia_ciudadano=candidate,
        )
        assert res["estado"] == "error", f"Expected PII rejection for candidate len={len(candidate)}"
        assert res["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"
        assert "datos personales" in res["mensaje"].lower()


def test_contiene_pii_real_bounds_long_inputs_internally() -> None:
    """Kaizen SEC-W2-01-01: _contiene_pii_real bounds scan length internally against ReDoS."""
    long_non_pii = ("a" * 20_000) + "@"
    start = time.perf_counter()
    assert _contiene_pii_real(long_non_pii) is False
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    assert elapsed_ms < 50.0, f"_contiene_pii_real took {elapsed_ms:.2f}ms on long input"

    # PII positioned within the first 512 chars is still caught even on an oversized string.
    long_with_prefix_pii = ("user" + "@" + "ejemplo.invalid") + (" " + ("z" * 5_000))
    assert _contiene_pii_real(long_with_prefix_pii) is True


@pytest.mark.parametrize(
    ("alias", "expected_code", "expected_name", "expected_pct"),
    [
        ("Adulto Mayor", "adulto_mayor", "Adulto Mayor", 100),
        ("jubilado", "adulto_mayor", "Adulto Mayor", 100),
        ("tercera edad", "adulto_mayor", "Adulto Mayor", 100),
        ("Persona con Discapacidad", "persona_con_discapacidad", "Persona con Discapacidad", 100),
        ("discapacidad", "persona_con_discapacidad", "Persona con Discapacidad", 100),
        ("Vivienda Única", "vivienda_unica", "Vivienda Única", 50),
        ("vivienda familiar", "vivienda_unica", "Vivienda Única", 50),
        ("Microemprendimiento", "microemprendimiento", "Microemprendimiento", 40),
        ("pyme", "microemprendimiento", "Microemprendimiento", 40),
    ],
)
def test_consultar_requisitos_exencion_categories_and_aliases(
    alias: str,
    expected_code: str,
    expected_name: str,
    expected_pct: int,
) -> None:
    """Verifies all 4 exemption categories and Spanish aliases."""
    res = consultar_requisitos_exencion(alias)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["codigo_categoria"] == expected_code
    assert res["categoria"] == expected_name
    assert res["porcentaje_exencion_simulado"] == expected_pct
    assert res["tributos_alcanzados"]
    assert res["criterios_elegibilidad"]
    assert res["documentacion_requerida_presencial"]
    assert res["categorias_exencion_soportadas"] == [
        "Adulto Mayor",
        "Persona con Discapacidad",
        "Vivienda Única",
        "Microemprendimiento",
    ]

    bad = consultar_requisitos_exencion("Turismo Internacional")
    assert bad["estado"] == "error"
    assert bad["codigo_error"] == "CATEGORIA_EXENCION_NO_RECONOCIDA"


def test_tool_outputs_are_pure_and_immutable_across_calls() -> None:
    """Mutating returned dicts/lists must never mutate internal immutable catalogs."""
    first = consultar_calendario_tributario("Impuesto Predial / Inmobiliario")
    first["calendario"][0]["fechas_vencimiento"].append("2099-01-01")
    first["calendario"][0]["canales_pago_habilitados"].append("Canal Falso")

    second = consultar_calendario_tributario("Impuesto Predial / Inmobiliario")
    assert "2099-01-01" not in second["calendario"][0]["fechas_vencimiento"]
    assert "Canal Falso" not in second["calendario"][0]["canales_pago_habilitados"]

    ex1 = consultar_requisitos_exencion("Adulto Mayor")
    ex1["criterios_elegibilidad"].append("Criterio inyectado")
    ex2 = consultar_requisitos_exencion("Adulto Mayor")
    assert "Criterio inyectado" not in ex2["criterios_elegibilidad"]


@pytest.mark.parametrize(
    ("raw_id", "canonical_id", "expected_status", "expected_pending"),
    [
        ("IMP-1001", "IMP-1001", "Al día — Libre de deuda disponible", 0),
        (" imp-1002 ", "IMP-1002", "Plan de pagos vigente", 0),
        ("IMP-1003", "IMP-1003", "Exención en revisión", 1),
        ("imp-1004", "IMP-1004", "Saldo pendiente simulado", 0),
    ],
)
def test_consultar_estado_expediente_fiscal_synthetic_registry(
    raw_id: str,
    canonical_id: str,
    expected_status: str,
    expected_pending: int,
) -> None:
    """Verifies all 4 synthetic IMP-XXXX fiscal dossiers and case/whitespace normalization."""
    res = consultar_estado_expediente_fiscal(raw_id)
    assert res["estado"] == "ok"
    assert res["id_expediente"] == canonical_id
    assert res["estado_expediente"] == expected_status
    assert res["tipo_tributo"]
    assert res["periodo_fiscal"] == "2026"
    assert res["fecha_actualizacion"]
    assert isinstance(res["saldo_simulado_usd"], float)
    assert len(res["documentacion_pendiente"]) == expected_pending
    assert res["simulado"] is True
    assert isinstance(res["siguiente_paso"], str) and len(res["siguiente_paso"]) >= 20


def test_consultar_estado_expediente_fiscal_errors() -> None:
    """Verifies EXPEDIENTE_NO_ENCONTRADO and FORMATO_EXPEDIENTE_INVALIDO error paths."""
    not_found = consultar_estado_expediente_fiscal("IMP-9999")
    assert not_found["estado"] == "error"
    assert not_found["codigo_error"] == "EXPEDIENTE_NO_ENCONTRADO"
    assert "IMP-9999" in not_found["mensaje"]

    for malformed in ("", "   ", "1001", "IMP-12", "IMP-12345", "IMP-ABCD", "SAL-1001", "imp_1001"):
        bad = consultar_estado_expediente_fiscal(malformed)
        assert bad["estado"] == "error"
        assert bad["codigo_error"] == "FORMATO_EXPEDIENTE_INVALIDO"
        assert "IMP-XXXX" in bad["mensaje"]


def test_kaizen_pii_before_regex_and_synthetic_ref_allowlist() -> None:
    """Verifies KZ-2026-11-27-04 PII-before-regex precedence and synthetic ref allowlist."""
    pii_email = "ciudadano" + "@" + "ejemplo.invalid"
    pii_dni = "1234" + "5678A"

    for pii_val in (pii_email, pii_dni):
        res_lookup = consultar_estado_expediente_fiscal(pii_val)
        assert res_lookup["estado"] == "error"
        assert res_lookup["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_booking_pii = simular_liquidacion_tributo("TributoInvalido", -1, 1, referencia_ciudadano=pii_email)
    assert res_booking_pii["estado"] == "error"
    assert res_booking_pii["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_non_synth = simular_liquidacion_tributo("Impuesto Predial / Inmobiliario", 100000.0, 1, referencia_ciudadano="AB1234")
    assert res_non_synth["estado"] == "error"
    assert res_non_synth["codigo_error"] == "REFERENCIA_INVALIDA"
