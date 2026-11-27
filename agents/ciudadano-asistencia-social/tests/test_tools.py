"""Exhaustive deterministic unit tests for Spanish social-assistance tools in `app.tools`."""
from __future__ import annotations

import re

import pytest

from app.tools import (
    CENTROS_COMUNITARIOS_DISPONIBLES,
    GRUPOS_PRIORITARIOS_SOPORTADOS,
    MAX_INPUT_LEN,
    PROGRAMAS_DISPONIBLES,
    TRAMOS_INGRESO_SOPORTADOS,
    _PII_SCAN_MAX_CHARS,
    _contiene_pii_real,
    agendar_entrevista_social,
    consultar_estado_beneficio_social,
    consultar_programas_asistencia_social,
    verificar_elegibilidad_orientativa,
)


@pytest.mark.parametrize(
    ("alias", "expected_code", "expected_name"),
    [
        (
            "Asignación Familiar Solidaria",
            "asignacion_familiar_solidaria",
            "Asignación Familiar Solidaria",
        ),
        (
            "asignacion familiar",
            "asignacion_familiar_solidaria",
            "Asignación Familiar Solidaria",
        ),
        ("familiar", "asignacion_familiar_solidaria", "Asignación Familiar Solidaria"),
        (
            "Apoyo Integral al Adulto Mayor",
            "apoyo_adulto_mayor",
            "Apoyo Integral al Adulto Mayor",
        ),
        ("adulto mayor", "apoyo_adulto_mayor", "Apoyo Integral al Adulto Mayor"),
        ("tercera edad", "apoyo_adulto_mayor", "Apoyo Integral al Adulto Mayor"),
        (
            "Certificado y Apoyo por Discapacidad",
            "certificado_apoyo_discapacidad",
            "Certificado y Apoyo por Discapacidad",
        ),
        ("discapacidad", "certificado_apoyo_discapacidad", "Certificado y Apoyo por Discapacidad"),
        (
            "Asistencia Habitacional de Emergencia",
            "asistencia_habitacional_emergencia",
            "Asistencia Habitacional de Emergencia",
        ),
        (
            "emergencia habitacional",
            "asistencia_habitacional_emergencia",
            "Asistencia Habitacional de Emergencia",
        ),
    ],
)
def test_consultar_programas_asistencia_social_aliases(
    alias: str,
    expected_code: str,
    expected_name: str,
) -> None:
    """Verifies all 4 social assistance programs and Spanish aliases resolve deterministically."""
    res = consultar_programas_asistencia_social(programa=alias)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["filtro_programa"] == expected_name
    assert res["total_programas"] == 1
    item = res["programas"][0]
    assert item["codigo_programa"] == expected_code
    assert item["programa"] == expected_name
    assert item["monto_orientativo_simulado"]
    assert item["renovacion"]
    assert item["poblacion_objetivo"]
    assert item["documentacion_presencial_sin_pii"]
    assert len(item["disponibilidad_entrevistas"]) == 3
    for centro_disp in item["disponibilidad_entrevistas"]:
        assert centro_disp["centro_comunitario"] in CENTROS_COMUNITARIOS_DISPONIBLES
        assert centro_disp["fechas"]
    assert "no vinculantes" in res["aviso_orientativo"].lower()


def test_consultar_programas_asistencia_social_unfiltered_and_errors() -> None:
    """Verifies unfiltered catalog and structured Spanish error codes."""
    all_info = consultar_programas_asistencia_social()
    assert all_info["estado"] == "ok"
    assert all_info["simulado"] is True
    assert all_info["filtro_programa"] == ""
    assert all_info["total_programas"] == 4
    assert [p["programa"] for p in all_info["programas"]] == list(PROGRAMAS_DISPONIBLES)
    assert [c["centro_comunitario"] for c in all_info["centros_comunitarios"]] == list(
        CENTROS_COMUNITARIOS_DISPONIBLES
    )

    for bad_prog in ("Subsidio Empresarial", "Beca Universitaria", "x" * (MAX_INPUT_LEN + 1)):
        err = consultar_programas_asistencia_social(bad_prog)
        assert err["estado"] == "error"
        assert err["codigo_error"] == "PROGRAMA_NO_RECONOCIDO"
        assert err["programas_disponibles"] == list(PROGRAMAS_DISPONIBLES)

    pii_err = consultar_programas_asistencia_social("ciudadano" + "@" + "ejemplo.invalid")
    assert pii_err["estado"] == "error"
    assert pii_err["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"


@pytest.mark.parametrize(
    ("tramo", "integrantes", "grupo", "expected_eligible", "expected_programs"),
    [
        ("bajo", 4, "familia_monoparental", True, ["Asignación Familiar Solidaria"]),
        (
            "bajo",
            2,
            "adulto_mayor",
            True,
            ["Asignación Familiar Solidaria", "Apoyo Integral al Adulto Mayor"],
        ),
        (
            "medio_bajo",
            3,
            "discapacidad",
            True,
            ["Asignación Familiar Solidaria", "Certificado y Apoyo por Discapacidad"],
        ),
        ("medio_bajo", 1, "ninguno", False, []),
        ("medio", 2, "emergencia", True, ["Asistencia Habitacional de Emergencia"]),
        ("medio", 2, "discapacidad", True, ["Certificado y Apoyo por Discapacidad"]),
        ("medio", 4, "ninguno", False, []),
        ("alto", 15, "emergencia", False, []),
        ("Ingresos Bajos", 1, "sin grupo prioritario", True, ["Asignación Familiar Solidaria"]),
    ],
)
def test_verificar_elegibilidad_orientativa_matrix(
    tramo: str,
    integrantes: int,
    grupo: str,
    expected_eligible: bool,
    expected_programs: list[str],
) -> None:
    """Verifies deterministic anonymous eligibility rules across brackets, sizes, and groups."""
    res = verificar_elegibilidad_orientativa(
        tramo_ingreso=tramo,
        integrantes_hogar=integrantes,
        grupo_prioritario=grupo,
    )
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["es_vinculante"] is False
    assert res["integrantes_hogar"] == integrantes
    assert res["elegible_orientativo"] is expected_eligible
    assert res["programas_sugeridos"] == expected_programs
    assert res["tramos_soportados"] == list(TRAMOS_INGRESO_SOPORTADOS)
    assert res["grupos_prioritarios_soportados"] == list(GRUPOS_PRIORITARIOS_SOPORTADOS)
    assert "no vinculante" in res["aviso_orientativo"].lower()


def test_verificar_elegibilidad_orientativa_validation_errors() -> None:
    """Verifies invalid brackets, out-of-range/bool household sizes, priority groups, and PII."""
    for bad_tramo in ("premium", "muy_alto", "", "   ", "a" * (MAX_INPUT_LEN + 1)):
        err = verificar_elegibilidad_orientativa(bad_tramo, 3)
        assert err["estado"] == "error"
        assert err["codigo_error"] == "TRAMO_INGRESO_INVALIDO"
        assert err["tramos_soportados"] == list(TRAMOS_INGRESO_SOPORTADOS)

    for bad_size in (0, -2, 16, True, False, "3", 2.5):
        err = verificar_elegibilidad_orientativa("bajo", bad_size)  # type: ignore[arg-type]
        assert err["estado"] == "error"
        assert err["codigo_error"] == "INTEGRANTES_HOGAR_INVALIDO"
        assert err["rango_permitido"] == {"minimo": 1, "maximo": 15}

    for bad_group in ("estudiante", "jubilado_privado", "", "b" * (MAX_INPUT_LEN + 1)):
        err = verificar_elegibilidad_orientativa("bajo", 2, bad_group)
        assert err["estado"] == "error"
        assert err["codigo_error"] == "GRUPO_PRIORITARIO_INVALIDO"
        assert err["grupos_prioritarios_soportados"] == list(GRUPOS_PRIORITARIOS_SOPORTADOS)

    pii_tramo = verificar_elegibilidad_orientativa("1234" + "5678A", 2)
    assert pii_tramo["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    pii_group = verificar_elegibilidad_orientativa(
        "bajo", 2, "ciudadano" + "@" + "ejemplo.invalid"
    )
    assert pii_group["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"


def test_rec_01_advertised_labels_round_trip_cleanly() -> None:
    """Kaizen REC-01: every advertised label in *_disponibles / *_soportados round-trips cleanly."""
    all_progs = consultar_programas_asistencia_social()
    for prog_label in all_progs["programas_disponibles"]:
        res_prog = consultar_programas_asistencia_social(prog_label)
        assert res_prog["estado"] == "ok", f"Program failed round-trip: {prog_label!r}"
        assert res_prog["filtro_programa"] == prog_label

        first_center = res_prog["programas"][0]["disponibilidad_entrevistas"][0]
        first_slot = first_center["fechas"][0]
        res_book = agendar_entrevista_social(
            programa=prog_label,
            centro=first_center["centro_comunitario"],
            fecha=first_slot["fecha"],
            horario=first_slot["horarios"][0],
            referencia_ciudadano="CIUDADANO-DEMO",
        )
        assert res_book["estado"] == "confirmado", f"Booking failed round-trip: {prog_label!r}"
        assert res_book["programa"] == prog_label

    for center_label in all_progs["centros_disponibles"]:
        prog_detail = consultar_programas_asistencia_social("Asignación Familiar Solidaria")
        center_entry = next(
            c
            for c in prog_detail["programas"][0]["disponibilidad_entrevistas"]
            if c["centro_comunitario"] == center_label
        )
        res_book = agendar_entrevista_social(
            programa="Asignación Familiar Solidaria",
            centro=center_label,
            fecha=center_entry["fechas"][0]["fecha"],
            horario=center_entry["fechas"][0]["horarios"][0],
            referencia_ciudadano="CIUDADANO-DEMO",
        )
        assert res_book["estado"] == "confirmado", f"Center failed round-trip: {center_label!r}"
        assert res_book["centro_comunitario"] == center_label

    elig_base = verificar_elegibilidad_orientativa("bajo", 2, "ninguno")
    for tramo_label in elig_base["tramos_soportados"]:
        res_tramo = verificar_elegibilidad_orientativa(tramo_label, 2, "ninguno")
        assert res_tramo["estado"] == "ok", f"Bracket failed round-trip: {tramo_label!r}"
        assert res_tramo["tramo_ingreso"] == tramo_label

    for group_label in elig_base["grupos_prioritarios_soportados"]:
        res_group = verificar_elegibilidad_orientativa("bajo", 2, group_label)
        assert res_group["estado"] == "ok", f"Group failed round-trip: {group_label!r}"
        assert res_group["grupo_prioritario"] == group_label


def test_tool_outputs_are_pure_and_immutable_across_calls() -> None:
    """Mutating returned dicts/lists must never mutate internal immutable catalogs."""
    first = consultar_programas_asistencia_social("Apoyo Integral al Adulto Mayor")
    first["programas"][0]["documentacion_presencial_sin_pii"].append("requisito inyectado")
    first["programas"][0]["disponibilidad_entrevistas"][0]["fechas"][0]["horarios"].append("23:59")

    second = consultar_programas_asistencia_social("Apoyo Integral al Adulto Mayor")
    assert "requisito inyectado" not in second["programas"][0]["documentacion_presencial_sin_pii"]
    assert (
        "23:59"
        not in second["programas"][0]["disponibilidad_entrevistas"][0]["fechas"][0]["horarios"]
    )

    ben1 = consultar_estado_beneficio_social("SOC-1003")
    ben1["documentacion_pendiente"].append("doc falso")
    ben2 = consultar_estado_beneficio_social("SOC-1003")
    assert "doc falso" not in ben2["documentacion_pendiente"]


def test_agendar_entrevista_social_deterministic_confirmation_code() -> None:
    """Verifies deterministic SHA-256 TSOC-YYYYMMDD-XXXX code and distinctness."""
    first = agendar_entrevista_social(
        programa="Apoyo Integral al Adulto Mayor",
        centro="Centro Comunitario Norte",
        fecha="2026-12-01",
        horario="09:00",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    second = agendar_entrevista_social(
        programa="adulto mayor",
        centro="norte",
        fecha="2026-12-01",
        horario="09:00",
        referencia_ciudadano="ciudadano-demo",
    )
    different_slot = agendar_entrevista_social(
        programa="Apoyo Integral al Adulto Mayor",
        centro="Centro Comunitario Norte",
        fecha="2026-12-01",
        horario="11:00",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    different_ref = agendar_entrevista_social(
        programa="Apoyo Integral al Adulto Mayor",
        centro="Centro Comunitario Norte",
        fecha="2026-12-01",
        horario="09:00",
        referencia_ciudadano="CIUDADANO-02",
    )

    assert first["estado"] == "confirmado"
    assert first["simulado"] is True
    assert first["programa"] == "Apoyo Integral al Adulto Mayor"
    assert first["centro_comunitario"] == "Centro Comunitario Norte"
    assert first["referencia_ciudadano"] == "CIUDADANO-DEMO"
    assert re.match(r"^TSOC-20261201-[0-9A-F]{4}$", first["codigo_confirmacion"])
    assert first["codigo_confirmacion"] == second["codigo_confirmacion"]
    assert first["codigo_confirmacion"] != different_slot["codigo_confirmacion"]
    assert first["codigo_confirmacion"] != different_ref["codigo_confirmacion"]


def test_agendar_entrevista_social_validation_errors() -> None:
    """Verifies all validation error codes on agendar_entrevista_social."""
    res_prog = agendar_entrevista_social(
        "Programa Inexistente", "Centro Comunitario Central", "2026-12-01", "08:30"
    )
    assert res_prog["codigo_error"] == "PROGRAMA_NO_RECONOCIDO"

    res_centro = agendar_entrevista_social(
        "Asignación Familiar Solidaria", "Centro Oeste", "2026-12-01", "08:30"
    )
    assert res_centro["codigo_error"] == "CENTRO_COMUNITARIO_NO_VALIDO"

    for bad_date in ("2026/12/01", "01-12-2026", "2026-02-30", ""):
        res_date = agendar_entrevista_social(
            "Asignación Familiar Solidaria", "Centro Comunitario Central", bad_date, "08:30"
        )
        assert res_date["codigo_error"] == "FORMATO_FECHA_INVALIDO"

    for bad_time in ("9am", "9:00", "25:00", "12:60", ""):
        res_time = agendar_entrevista_social(
            "Asignación Familiar Solidaria", "Centro Comunitario Central", "2026-12-01", bad_time
        )
        assert res_time["codigo_error"] == "FORMATO_HORARIO_INVALIDO"

    res_unavail = agendar_entrevista_social(
        "Asignación Familiar Solidaria", "Centro Comunitario Central", "2026-12-01", "16:30"
    )
    assert res_unavail["codigo_error"] == "HORARIO_NO_DISPONIBLE"
    assert isinstance(res_unavail["horarios_disponibles_en_centro"], list)
    assert res_unavail["horarios_disponibles_en_centro"]

    res_empty_ref = agendar_entrevista_social(
        "Asignación Familiar Solidaria", "Centro Comunitario Central", "2026-12-01", "08:30", "   "
    )
    assert res_empty_ref["codigo_error"] == "REFERENCIA_INVALIDA"

    res_long_ref = agendar_entrevista_social(
        "Asignación Familiar Solidaria",
        "Centro Comunitario Central",
        "2026-12-01",
        "08:30",
        "CIUDADANO-" + ("X" * 35),
    )
    assert res_long_ref["codigo_error"] == "REFERENCIA_INVALIDA"


def test_agendar_entrevista_social_rejects_real_pii_patterns() -> None:
    """Verifies active Zero-PII guard using dynamically constructed negative inputs."""
    # Construct PII-shaped inputs dynamically so zero raw PII literals appear in source files.
    dynamic_pii_inputs = [
        "ciudadano" + "@" + "ejemplo.invalid",
        ".".join(["123", "456", "789"]) + "-00",
        "1234" + "5678A",
        "X" + "1234" + "567B",
        "ES" + "91" + "2100" + "0418" + "4502",
        "".join(["555", "123", "456", "78"]),
        "Bearer " + ("tok" * 6),
        "AI" + "za" + ("AbCdEfGhIj1234567890"),
    ]
    for candidate in dynamic_pii_inputs:
        res = agendar_entrevista_social(
            programa="Asignación Familiar Solidaria",
            centro="Centro Comunitario Central",
            fecha="2026-12-01",
            horario="08:30",
            referencia_ciudadano=candidate,
        )
        assert res["estado"] == "error", f"Expected PII rejection for candidate len={len(candidate)}"
        assert res["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"
        assert "datos personales" in res["mensaje"].lower()


def test_sec_w2_01_01_pii_scanner_bounds_slice_internally() -> None:
    """Kaizen SEC-W2-01-01: _contiene_pii_real bounds input internally to 512 chars."""
    assert _PII_SCAN_MAX_CHARS == 512
    tail_email = "ciudadano" + "@" + "ejemplo.invalid"
    # Pattern placed strictly beyond the internal 512-char ReDoS guard slice is ignored.
    assert _contiene_pii_real(("a" * _PII_SCAN_MAX_CHARS) + " " + tail_email) is False
    assert _contiene_pii_real(("a" * 10) + " " + tail_email) is True


@pytest.mark.parametrize(
    ("raw_id", "canonical_id", "expected_prog", "expected_status", "expected_pending"),
    [
        ("SOC-1001", "SOC-1001", "Asignación Familiar Solidaria", "En evaluación social", 0),
        (" soc-1002 ", "SOC-1002", "Apoyo Integral al Adulto Mayor", "Beneficio activo", 0),
        (
            "SOC-1003",
            "SOC-1003",
            "Certificado y Apoyo por Discapacidad",
            "Pendiente renovación semestral",
            1,
        ),
        (
            "soc-1004",
            "SOC-1004",
            "Asistencia Habitacional de Emergencia",
            "Entrevista presencial requerida",
            1,
        ),
    ],
)
def test_consultar_estado_beneficio_social_synthetic_registry(
    raw_id: str,
    canonical_id: str,
    expected_prog: str,
    expected_status: str,
    expected_pending: int,
) -> None:
    """Verifies all 4 synthetic SOC-XXXX benefits and case/whitespace normalization."""
    res = consultar_estado_beneficio_social(raw_id)
    assert res["estado"] == "ok"
    assert res["id_beneficio"] == canonical_id
    assert res["programa"] == expected_prog
    assert res["estado_beneficio"] == expected_status
    assert res["centro_asignado"] in CENTROS_COMUNITARIOS_DISPONIBLES
    assert res["fecha_solicitud"]
    assert res["fecha_estimada_resolucion"]
    assert len(res["documentacion_pendiente"]) == expected_pending
    assert res["simulado"] is True
    assert isinstance(res["siguiente_paso"], str) and len(res["siguiente_paso"]) >= 20


def test_consultar_estado_beneficio_social_errors() -> None:
    """Verifies BENEFICIO_NO_ENCONTRADO and FORMATO_BENEFICIO_INVALIDO error paths."""
    not_found = consultar_estado_beneficio_social("SOC-9999")
    assert not_found["estado"] == "error"
    assert not_found["codigo_error"] == "BENEFICIO_NO_ENCONTRADO"
    assert "SOC-9999" in not_found["mensaje"]

    for malformed in ("", "   ", "1001", "SOC-12", "SOC-12345", "SOC-ABCD", "SAL-1001", "soc_1001"):
        bad = consultar_estado_beneficio_social(malformed)
        assert bad["estado"] == "error"
        assert bad["codigo_error"] == "FORMATO_BENEFICIO_INVALIDO"
        assert "SOC-XXXX" in bad["mensaje"]

    non_str = consultar_estado_beneficio_social(1001)  # type: ignore[arg-type]
    assert non_str["codigo_error"] == "FORMATO_BENEFICIO_INVALIDO"


def test_kaizen_pii_before_regex_and_synthetic_ref_allowlist() -> None:
    """Verifies KZ-2026-11-27-04 PII-before-regex precedence and synthetic ref allowlist."""
    pii_email = "ciudadano" + "@" + "ejemplo.invalid"
    pii_dni = "1234" + "5678A"

    for pii_val in (pii_email, pii_dni):
        res_lookup = consultar_estado_beneficio_social(pii_val)
        assert res_lookup["estado"] == "error"
        assert res_lookup["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_booking_pii = agendar_entrevista_social("Asignación Familiar Solidaria", "Centro Comunitario Central", "fecha-invalida", "08:30", referencia_ciudadano=pii_email)
    assert res_booking_pii["estado"] == "error"
    assert res_booking_pii["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_non_synth = agendar_entrevista_social("Asignación Familiar Solidaria", "Centro Comunitario Central", "2026-12-01", "08:30", referencia_ciudadano="AB1234")
    assert res_non_synth["estado"] == "error"
    assert res_non_synth["codigo_error"] == "REFERENCIA_INVALIDA"
