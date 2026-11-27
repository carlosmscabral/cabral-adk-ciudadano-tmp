"""Exhaustive deterministic unit tests for Spanish pension/retirement tools in `app.tools`."""
from __future__ import annotations

import math
import re

import pytest

from app.tools import (
    MAX_INPUT_LEN,
    MAX_PII_SCAN_LEN,
    OFICINAS_PREVISIONALES_DISPONIBLES,
    _contiene_pii_real,
    agendar_asesoria_previsional,
    consultar_estado_expediente_pension,
    consultar_requisitos_jubilacion,
    simular_pension_orientativa,
)


@pytest.mark.parametrize(
    ("alias", "expected_code", "expected_name", "expected_age", "expected_years"),
    [
        ("Jubilación Ordinaria", "jubilacion_ordinaria", "Jubilación Ordinaria", 65, 30),
        ("jubilacion", "jubilacion_ordinaria", "Jubilación Ordinaria", 65, 30),
        ("ordinaria", "jubilacion_ordinaria", "Jubilación Ordinaria", 65, 30),
        (
            "Pensión por Edad Avanzada",
            "pension_edad_avanzada",
            "Pensión por Edad Avanzada",
            70,
            10,
        ),
        ("edad avanzada", "pension_edad_avanzada", "Pensión por Edad Avanzada", 70, 10),
        ("Pensión por Invalidez", "pension_invalidez", "Pensión por Invalidez", 18, 5),
        ("invalidez", "pension_invalidez", "Pensión por Invalidez", 18, 5),
        (
            "Pensión por Sobrevivencia",
            "pension_sobrevivencia",
            "Pensión por Sobrevivencia",
            18,
            5,
        ),
        ("sobrevivencia", "pension_sobrevivencia", "Pensión por Sobrevivencia", 18, 5),
        ("viudez", "pension_sobrevivencia", "Pensión por Sobrevivencia", 18, 5),
    ],
)
def test_consultar_requisitos_jubilacion_aliases(
    alias: str,
    expected_code: str,
    expected_name: str,
    expected_age: int,
    expected_years: int,
) -> None:
    """Verifies all 4 benefit types and Spanish aliases resolve deterministically."""
    res = consultar_requisitos_jubilacion(tipo_prestacion=alias)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["filtro_prestacion"] == expected_name
    assert res["total_prestaciones"] == 1
    ficha = res["prestaciones"][0]
    assert ficha["codigo_prestacion"] == expected_code
    assert ficha["tipo_prestacion"] == expected_name
    assert ficha["edad_minima_referencia"] == expected_age
    assert ficha["anos_aportes_minimos"] == expected_years
    assert ficha["documentacion_requerida_presencial"]
    assert len(ficha["disponibilidad_asesoria"]) == 3
    assert "orientativos" in res["aviso_orientativo"].lower()


def test_consultar_requisitos_jubilacion_unfiltered_and_errors() -> None:
    """Verifies unfiltered benefit catalog and structured PRESTACION_NO_RECONOCIDA error."""
    all_info = consultar_requisitos_jubilacion()
    assert all_info["estado"] == "ok"
    assert all_info["simulado"] is True
    assert all_info["total_prestaciones"] == 4
    assert all_info["prestaciones_disponibles"] == [
        "Jubilación Ordinaria",
        "Pensión por Edad Avanzada",
        "Pensión por Invalidez",
        "Pensión por Sobrevivencia",
    ]
    assert all_info["oficinas_disponibles"] == list(OFICINAS_PREVISIONALES_DISPONIBLES)

    for bad_input in ("Pensión Militar", "Fondo Privado", "x" * (MAX_INPUT_LEN + 1)):
        err = consultar_requisitos_jubilacion(bad_input)
        assert err["estado"] == "error"
        assert err["codigo_error"] == "PRESTACION_NO_RECONOCIDA"
        assert err["prestaciones_disponibles"] == all_info["prestaciones_disponibles"]

    err_non_str = consultar_requisitos_jubilacion(123)  # type: ignore[arg-type]
    assert err_non_str["estado"] == "error"
    assert err_non_str["codigo_error"] == "PRESTACION_NO_RECONOCIDA"


def test_rec_01_advertised_labels_round_trip_cleanly() -> None:
    """Kaizen REC-01: Every advertised label in *_disponibles MUST round-trip cleanly."""
    all_info = consultar_requisitos_jubilacion()
    for label in all_info["prestaciones_disponibles"]:
        res = consultar_requisitos_jubilacion(tipo_prestacion=label)
        assert res["estado"] == "ok", f"Advertised label {label!r} failed round-trip"
        assert res["filtro_prestacion"] == label

    err_oficina = agendar_asesoria_previsional(
        "Jubilación Ordinaria", "Oficina Inexistente", "2026-12-01", "09:00"
    )
    assert err_oficina["codigo_error"] == "OFICINA_PREVISIONAL_NO_VALIDA"
    for oficina_label in err_oficina["oficinas_disponibles"]:
        # Verify each advertised office label resolves cleanly past the office check.
        probe = agendar_asesoria_previsional(
            "Jubilación Ordinaria", oficina_label, "2026-12-01", "23:59"
        )
        assert probe["codigo_error"] == "HORARIO_NO_DISPONIBLE", (
            f"Advertised office label {oficina_label!r} failed round-trip: {probe}"
        )


@pytest.mark.parametrize(
    (
        "edad",
        "anos_aportes",
        "salario",
        "expected_status",
        "expected_prestacion",
        "expected_rate",
        "expected_monthly",
    ),
    [
        # Ordinary retirement eligible (exact threshold + bonus years + cap)
        (65, 30, 1000.0, "Elegible", "Jubilación Ordinaria", 60.0, 600.0),
        (66, 32, 2000.0, "Elegible", "Jubilación Ordinaria", 63.0, 1260.0),
        (75, 55, 4000.0, "Elegible", "Jubilación Ordinaria", 85.0, 3400.0),
        # Advanced age pension eligible
        (70, 10, 1000.0, "Elegible", "Pensión por Edad Avanzada", 45.0, 450.0),
        (72, 15, 1500.0, "Elegible", "Pensión por Edad Avanzada", 50.0, 750.0),
        # Insufficient contribution years
        (66, 20, 1800.0, "Aportes insuficientes", "Jubilación Ordinaria", 0.0, 0.0),
        (72, 8, 1200.0, "Aportes insuficientes", "Pensión por Edad Avanzada", 0.0, 0.0),
        # Insufficient age
        (60, 32, 2500.0, "Edad insuficiente", "Jubilación Ordinaria", 0.0, 0.0),
        (18, 0, 100.0, "Edad insuficiente", "Jubilación Ordinaria", 0.0, 0.0),
        # Upper boundary valid inputs
        (100, 60, 50_000.0, "Elegible", "Jubilación Ordinaria", 85.0, 42_500.0),
    ],
)
def test_simular_pension_orientativa_paths_and_bounds(
    edad: int,
    anos_aportes: int,
    salario: float,
    expected_status: str,
    expected_prestacion: str,
    expected_rate: float,
    expected_monthly: float,
) -> None:
    """Verifies eligible, insufficient-years, insufficient-age, and boundary calculations."""
    res = simular_pension_orientativa(edad, anos_aportes, salario)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["estado_elegibilidad"] == expected_status
    assert res["prestacion_aplicable"] == expected_prestacion
    assert res["tasa_reemplazo_porcentaje"] == expected_rate
    assert res["pension_mensual_estimada_usd"] == expected_monthly
    assert "no vinculantes" in res["aviso_orientativo"].lower()


def test_simular_pension_orientativa_rejects_bool_nan_inf_and_out_of_bounds() -> None:
    """Verifies strict rejection of bool, NaN, Inf, non-numeric, and out-of-range inputs."""
    for bad_edad in (True, False, 17, 101, -5, 65.5, "65"):
        res = simular_pension_orientativa(bad_edad, 30, 1500.0)  # type: ignore[arg-type]
        assert res["estado"] == "error"
        assert res["codigo_error"] == "EDAD_INVALIDA"

    for bad_anos in (True, False, -1, 61, 30.5, "30"):
        res = simular_pension_orientativa(66, bad_anos, 1500.0)  # type: ignore[arg-type]
        assert res["estado"] == "error"
        assert res["codigo_error"] == "ANOS_APORTES_INVALIDOS"

    for bad_salario in (
        True,
        False,
        math.nan,
        math.inf,
        -math.inf,
        99.99,
        50_000.01,
        0.0,
        -500.0,
        "2000",
    ):
        res = simular_pension_orientativa(66, 30, bad_salario)  # type: ignore[arg-type]
        assert res["estado"] == "error"
        assert res["codigo_error"] == "SALARIO_REFERENCIA_INVALIDO"


def test_tool_outputs_are_pure_and_immutable_across_calls() -> None:
    """Mutating returned dicts/lists must never mutate internal immutable catalogs."""
    first = consultar_requisitos_jubilacion("Jubilación Ordinaria")
    first["prestaciones"][0]["documentacion_requerida_presencial"].append("requisito falso")
    first["prestaciones"][0]["disponibilidad_asesoria"][0]["fechas"][0]["horarios"].append("23:59")

    second = consultar_requisitos_jubilacion("Jubilación Ordinaria")
    assert "requisito falso" not in second["prestaciones"][0]["documentacion_requerida_presencial"]
    assert (
        "23:59"
        not in second["prestaciones"][0]["disponibilidad_asesoria"][0]["fechas"][0]["horarios"]
    )


def test_agendar_asesoria_previsional_deterministic_confirmation_code() -> None:
    """Verifies deterministic SHA-256 TPEN-YYYYMMDD-XXXX code and distinctness."""
    first = agendar_asesoria_previsional(
        tipo_prestacion="Jubilación Ordinaria",
        oficina="Oficina Previsional Central",
        fecha="2026-12-01",
        horario="09:00",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    second = agendar_asesoria_previsional(
        tipo_prestacion="jubilacion",
        oficina="central",
        fecha="2026-12-01",
        horario="09:00",
        referencia_ciudadano="ciudadano-demo",
    )
    different_slot = agendar_asesoria_previsional(
        tipo_prestacion="Jubilación Ordinaria",
        oficina="Oficina Previsional Central",
        fecha="2026-12-01",
        horario="11:00",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    different_ref = agendar_asesoria_previsional(
        tipo_prestacion="Jubilación Ordinaria",
        oficina="Oficina Previsional Central",
        fecha="2026-12-01",
        horario="09:00",
        referencia_ciudadano="CIUDADANO-02",
    )

    assert first["estado"] == "confirmado"
    assert first["simulado"] is True
    assert first["tipo_prestacion"] == "Jubilación Ordinaria"
    assert first["oficina"] == "Oficina Previsional Central"
    assert first["referencia_ciudadano"] == "CIUDADANO-DEMO"
    assert re.match(r"^TPEN-20261201-[0-9A-F]{4}$", first["codigo_confirmacion"])
    assert first["codigo_confirmacion"] == second["codigo_confirmacion"]
    assert first["codigo_confirmacion"] != different_slot["codigo_confirmacion"]
    assert first["codigo_confirmacion"] != different_ref["codigo_confirmacion"]


def test_agendar_asesoria_previsional_validation_errors() -> None:
    """Verifies all validation error codes on agendar_asesoria_previsional."""
    res_prest = agendar_asesoria_previsional(
        "Pensión Desconocida", "Oficina Previsional Central", "2026-12-01", "09:00"
    )
    assert res_prest["codigo_error"] == "PRESTACION_NO_RECONOCIDA"

    res_of = agendar_asesoria_previsional(
        "Jubilación Ordinaria", "Oficina Este", "2026-12-01", "09:00"
    )
    assert res_of["codigo_error"] == "OFICINA_PREVISIONAL_NO_VALIDA"

    for bad_date in ("2026/12/01", "01-12-2026", "2026-02-30", ""):
        res_date = agendar_asesoria_previsional(
            "Jubilación Ordinaria", "Oficina Previsional Central", bad_date, "09:00"
        )
        assert res_date["codigo_error"] == "FORMATO_FECHA_INVALIDO"

    for bad_time in ("9am", "9:00", "25:00", "12:60", ""):
        res_time = agendar_asesoria_previsional(
            "Jubilación Ordinaria", "Oficina Previsional Central", "2026-12-01", bad_time
        )
        assert res_time["codigo_error"] == "FORMATO_HORARIO_INVALIDO"

    res_unavail = agendar_asesoria_previsional(
        "Jubilación Ordinaria", "Oficina Previsional Central", "2026-12-01", "16:30"
    )
    assert res_unavail["codigo_error"] == "HORARIO_NO_DISPONIBLE"
    assert isinstance(res_unavail["horarios_disponibles_en_oficina"], list)
    assert res_unavail["horarios_disponibles_en_oficina"]

    res_empty_ref = agendar_asesoria_previsional(
        "Jubilación Ordinaria", "Oficina Previsional Central", "2026-12-01", "09:00", "   "
    )
    assert res_empty_ref["codigo_error"] == "REFERENCIA_INVALIDA"

    res_long_ref = agendar_asesoria_previsional(
        "Jubilación Ordinaria",
        "Oficina Previsional Central",
        "2026-12-01",
        "09:00",
        "CIUDADANO-" + ("X" * 35),
    )
    assert res_long_ref["codigo_error"] == "REFERENCIA_INVALIDA"


def test_agendar_asesoria_previsional_rejects_real_pii_patterns() -> None:
    """Verifies active Zero-PII guard using dynamically constructed negative inputs."""
    # Construct PII-shaped inputs dynamically so zero raw PII literals appear in source files.
    dynamic_pii_inputs = [
        "ciudadano" + "@" + "ejemplo.invalid",
        ".".join(["123", "456", "789"]) + "-00",
        "-".join(["20", "12345678", "9"]),
        "-".join(["123", "45", "6789"]),
        "1234" + "5678A",
        "ES" + "91" + "21000418450200051332",
        "".join(["555", "123", "456", "78"]),
        "Bearer " + ("tok" * 6),
        "AI" + "za" + ("AbCdEfGhIj1234567890"),
    ]
    for candidate in dynamic_pii_inputs:
        res = agendar_asesoria_previsional(
            tipo_prestacion="Jubilación Ordinaria",
            oficina="Oficina Previsional Central",
            fecha="2026-12-01",
            horario="09:00",
            referencia_ciudadano=candidate,
        )
        assert res["estado"] == "error", (
            f"Expected PII rejection for candidate len={len(candidate)}"
        )
        assert res["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"
        assert "seguridad" in res["mensaje"].lower()


def test_sec_w2_01_01_pii_scanner_bounds_slice_internally() -> None:
    """Kaizen SEC-W2-01-01: `_contiene_pii_real` bounds scanning to `texto[:512]` internally."""
    assert MAX_PII_SCAN_LEN == 512
    # Benign prefix longer than 512 chars followed by a dynamically built email suffix
    # proves internal [:512] slicing bounds execution time regardless of caller input length.
    long_benign_plus_tail = ("A" * (MAX_PII_SCAN_LEN + 20)) + "demo" + "@" + "ejemplo.invalid"
    assert _contiene_pii_real(long_benign_plus_tail) is False
    # Whereas PII within the first 512 chars is detected immediately.
    pii_within_bound = ("A" * 50) + " " + "demo" + "@" + "ejemplo.invalid"
    assert _contiene_pii_real(pii_within_bound) is True


@pytest.mark.parametrize(
    ("raw_id", "canonical_id", "expected_prestacion", "expected_status", "expected_pending"),
    [
        (
            "PEN-1001",
            "PEN-1001",
            "Jubilación Ordinaria",
            "Cómputo de aportes en verificación",
            0,
        ),
        (
            " pen-1002 ",
            "PEN-1002",
            "Jubilación Ordinaria",
            "Liquidación aprobada — Alta de pago",
            0,
        ),
        (
            "PEN-1003",
            "PEN-1003",
            "Pensión por Invalidez",
            "Dictamen técnico pendiente",
            1,
        ),
        (
            "pen-1004",
            "PEN-1004",
            "Pensión por Edad Avanzada",
            "Requiere certificación de servicios",
            1,
        ),
    ],
)
def test_consultar_estado_expediente_pension_synthetic_registry(
    raw_id: str,
    canonical_id: str,
    expected_prestacion: str,
    expected_status: str,
    expected_pending: int,
) -> None:
    """Verifies all 4 synthetic PEN-XXXX dossiers and case/whitespace normalization."""
    res = consultar_estado_expediente_pension(raw_id)
    assert res["estado"] == "ok"
    assert res["id_expediente"] == canonical_id
    assert res["tipo_prestacion"] == expected_prestacion
    assert res["estado_expediente"] == expected_status
    assert res["oficina_tramitadora"] in OFICINAS_PREVISIONALES_DISPONIBLES
    assert res["fecha_inicio"]
    assert res["fecha_actualizacion"]
    assert len(res["documentacion_pendiente"]) == expected_pending
    assert res["simulado"] is True
    assert isinstance(res["siguiente_paso"], str) and len(res["siguiente_paso"]) >= 20


def test_consultar_estado_expediente_pension_errors() -> None:
    """Verifies EXPEDIENTE_NO_ENCONTRADO and FORMATO_EXPEDIENTE_INVALIDO error paths."""
    not_found = consultar_estado_expediente_pension("PEN-9999")
    assert not_found["estado"] == "error"
    assert not_found["codigo_error"] == "EXPEDIENTE_NO_ENCONTRADO"
    assert "PEN-9999" in not_found["mensaje"]

    for malformed in ("", "   ", "1001", "PEN-12", "PEN-12345", "PEN-ABCD", "SAL-1001", "pen_1001"):
        bad = consultar_estado_expediente_pension(malformed)
        assert bad["estado"] == "error"
        assert bad["codigo_error"] == "FORMATO_EXPEDIENTE_INVALIDO"
        assert "PEN-XXXX" in bad["mensaje"]

    non_str = consultar_estado_expediente_pension(1001)  # type: ignore[arg-type]
    assert non_str["estado"] == "error"
    assert non_str["codigo_error"] == "FORMATO_EXPEDIENTE_INVALIDO"


def test_kaizen_pii_before_regex_and_synthetic_ref_allowlist() -> None:
    """Verifies KZ-2026-11-27-04 PII-before-regex precedence and synthetic ref allowlist."""
    pii_email = "ciudadano" + "@" + "ejemplo.invalid"
    pii_dni = "1234" + "5678A"

    for pii_val in (pii_email, pii_dni):
        res_lookup = consultar_estado_expediente_pension(pii_val)
        assert res_lookup["estado"] == "error"
        assert res_lookup["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_booking_pii = agendar_asesoria_previsional("Jubilación Ordinaria", "Oficina Previsional Central", "fecha-invalida", "09:00", referencia_ciudadano=pii_email)
    assert res_booking_pii["estado"] == "error"
    assert res_booking_pii["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_non_synth = agendar_asesoria_previsional("Jubilación Ordinaria", "Oficina Previsional Central", "2026-12-01", "09:00", referencia_ciudadano="AB1234")
    assert res_non_synth["estado"] == "error"
    assert res_non_synth["codigo_error"] == "REFERENCIA_INVALIDA"
    lower_iban = "es" + "91" + "21000418450200051332"
    res_iban = agendar_asesoria_previsional(
        "Jubilación Ordinaria",
        "Oficina Previsional Central",
        "2026-12-01",
        "09:00",
        referencia_ciudadano=lower_iban,
    )
    assert res_iban["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

