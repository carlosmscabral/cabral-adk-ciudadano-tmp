"""Exhaustive deterministic unit tests for Spanish public-health tools in `app.tools`."""
from __future__ import annotations

import re

import pytest

from app.tools import (
    CENTROS_SALUD_DISPONIBLES,
    MAX_INPUT_LEN,
    agendar_turno_medico,
    consultar_campanas_vacunacion,
    consultar_especialidades_centros_salud,
    consultar_estado_derivacion,
)


@pytest.mark.parametrize(
    ("alias", "expected_code", "expected_name"),
    [
        ("Medicina General", "medicina_general", "Medicina General"),
        ("clínica médica", "medicina_general", "Medicina General"),
        ("medico general", "medicina_general", "Medicina General"),
        ("medicina familiar", "medicina_general", "Medicina General"),
        ("Pediatría", "pediatria", "Pediatría"),
        ("pediatra", "pediatria", "Pediatría"),
        ("salud infantil", "pediatria", "Pediatría"),
        ("Odontología", "odontologia", "Odontología"),
        ("dentista", "odontologia", "Odontología"),
        ("salud bucal", "odontologia", "Odontología"),
        ("Cardiología", "cardiologia", "Cardiología"),
        ("cardiólogo", "cardiologia", "Cardiología"),
        ("cardiovascular", "cardiologia", "Cardiología"),
    ],
)
def test_consultar_especialidades_centros_salud_aliases(
    alias: str,
    expected_code: str,
    expected_name: str,
) -> None:
    """Verifies all 4 medical specialties and Spanish aliases resolve deterministically."""
    res = consultar_especialidades_centros_salud(especialidad=alias)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["filtro_especialidad"] == expected_name
    assert res["filtro_centro"] == ""
    assert len(res["especialidades"]) == 1
    assert res["especialidades"][0]["codigo_especialidad"] == expected_code
    assert res["especialidades"][0]["especialidad"] == expected_name
    assert len(res["centros"]) == 3
    for centro in res["centros"]:
        assert centro["especialidades_disponibles"] == [expected_name]
        assert len(centro["disponibilidad_turnos"]) == 1
        assert centro["disponibilidad_turnos"][0]["fechas"]
    assert "911" in res["aviso_emergencias"] and "107" in res["aviso_emergencias"]


def test_consultar_especialidades_centros_salud_unfiltered_and_filtered_centros() -> None:
    """Verifies unfiltered directory and clinic alias filters."""
    all_info = consultar_especialidades_centros_salud()
    assert all_info["estado"] == "ok"
    assert all_info["simulado"] is True
    assert [c["centro_salud"] for c in all_info["centros"]] == list(
        CENTROS_SALUD_DISPONIBLES
    )
    assert all_info["especialidades_disponibles"] == [
        "Medicina General",
        "Pediatría",
        "Odontología",
        "Cardiología",
    ]
    assert len(all_info["especialidades"]) == 4

    for alias, canonical in [
        ("central", "Centro de Salud Central"),
        ("Clínica Municipal Norte", "Clínica Municipal Norte"),
        ("norte", "Clínica Municipal Norte"),
        ("hospital sur", "Hospital Vecinal Sur"),
        ("Hospital Vecinal Sur", "Hospital Vecinal Sur"),
    ]:
        filtered = consultar_especialidades_centros_salud(
            especialidad="Cardiología", centro=alias
        )
        assert filtered["estado"] == "ok"
        assert filtered["filtro_centro"] == canonical
        assert len(filtered["centros"]) == 1
        assert filtered["centros"][0]["centro_salud"] == canonical
        assert filtered["centros"][0]["horario_atencion"]
        assert filtered["centros"][0]["requisitos_admision"]


@pytest.mark.parametrize(
    "bad_esp",
    ["Neurocirugía", "Dermatología", "x" * (MAX_INPUT_LEN + 1)],
)
def test_consultar_especialidades_centros_salud_errors(bad_esp: str) -> None:
    """Verifies unknown specialty and unknown clinic return structured Spanish errors."""
    res_esp = consultar_especialidades_centros_salud(especialidad=bad_esp)
    assert res_esp["estado"] == "error"
    assert res_esp["codigo_error"] == "ESPECIALIDAD_NO_RECONOCIDA"
    assert res_esp["especialidades_disponibles"] == [
        "Medicina General",
        "Pediatría",
        "Odontología",
        "Cardiología",
    ]

    res_centro = consultar_especialidades_centros_salud(centro="Hospital Este")
    assert res_centro["estado"] == "error"
    assert res_centro["codigo_error"] == "CENTRO_SALUD_NO_VALIDO"
    assert res_centro["centros_disponibles"] == list(CENTROS_SALUD_DISPONIBLES)


def test_consultar_campanas_vacunacion_all_filtered_and_errors() -> None:
    """Verifies all 4 vaccination campaigns, group filters, and invalid filter errors."""
    all_campaigns = consultar_campanas_vacunacion()
    assert all_campaigns["estado"] == "ok"
    assert all_campaigns["simulado"] is True
    assert all_campaigns["total_campanas"] == 4
    names = [c["nombre"] for c in all_campaigns["campanas"]]
    assert names == [
        "Influenza Estacional",
        "Tétanos y Difteria",
        "Vacunación Infantil",
        "COVID-19 Refuerzo",
    ]

    seniors = consultar_campanas_vacunacion("Adultos Mayores")
    assert seniors["estado"] == "ok"
    assert seniors["filtro_grupo_objetivo"] == "adultos mayores"
    assert [c["nombre"] for c in seniors["campanas"]] == [
        "Influenza Estacional",
        "COVID-19 Refuerzo",
    ]

    kids = consultar_campanas_vacunacion("niños")
    assert kids["estado"] == "ok"
    assert "Vacunación Infantil" in [c["nombre"] for c in kids["campanas"]]

    covid = consultar_campanas_vacunacion("COVID-19")
    assert covid["estado"] == "ok"
    assert [c["nombre"] for c in covid["campanas"]] == ["COVID-19 Refuerzo"]

    tetanos = consultar_campanas_vacunacion("tétanos")
    assert tetanos["estado"] == "ok"
    assert [c["nombre"] for c in tetanos["campanas"]] == ["Tétanos y Difteria"]

    not_found = consultar_campanas_vacunacion("mascotas")
    assert not_found["estado"] == "error"
    assert not_found["codigo_error"] == "GRUPO_OBJETIVO_NO_ENCONTRADO"
    assert not_found["campanas_activas"] == names

    oversized = consultar_campanas_vacunacion("a" * (MAX_INPUT_LEN + 1))
    assert oversized["estado"] == "error"
    assert oversized["codigo_error"] == "GRUPO_OBJETIVO_INVALIDO"


def test_tool_outputs_are_pure_and_immutable_across_calls() -> None:
    """Mutating returned dicts/lists must never mutate internal immutable catalogs."""
    first = consultar_especialidades_centros_salud("Pediatría", "Clínica Municipal Norte")
    first["centros"][0]["requisitos_admision"].append("requisito inyectado")
    first["centros"][0]["disponibilidad_turnos"][0]["fechas"][0]["horarios"].append("23:59")

    second = consultar_especialidades_centros_salud("Pediatría", "Clínica Municipal Norte")
    assert "requisito inyectado" not in second["centros"][0]["requisitos_admision"]
    assert "23:59" not in second["centros"][0]["disponibilidad_turnos"][0]["fechas"][0]["horarios"]

    camp1 = consultar_campanas_vacunacion("adultos mayores")
    camp1["campanas"][0]["puntos_atencion"].append("Centro Falso")
    camp2 = consultar_campanas_vacunacion("adultos mayores")
    assert "Centro Falso" not in camp2["campanas"][0]["puntos_atencion"]


def test_agendar_turno_medico_deterministic_confirmation_code() -> None:
    """Verifies deterministic SHA-256 TSAL-YYYYMMDD-XXXX code and distinctness."""
    first = agendar_turno_medico(
        especialidad="Pediatría",
        centro="Clínica Municipal Norte",
        fecha="2026-12-01",
        horario="09:00",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    second = agendar_turno_medico(
        especialidad="pediatra",
        centro="norte",
        fecha="2026-12-01",
        horario="09:00",
        referencia_ciudadano="ciudadano-demo",
    )
    different_slot = agendar_turno_medico(
        especialidad="Pediatría",
        centro="Clínica Municipal Norte",
        fecha="2026-12-01",
        horario="11:00",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    different_ref = agendar_turno_medico(
        especialidad="Pediatría",
        centro="Clínica Municipal Norte",
        fecha="2026-12-01",
        horario="09:00",
        referencia_ciudadano="CIUDADANO-02",
    )

    assert first["estado"] == "confirmado"
    assert first["simulado"] is True
    assert first["especialidad"] == "Pediatría"
    assert first["centro_salud"] == "Clínica Municipal Norte"
    assert first["referencia_ciudadano"] == "CIUDADANO-DEMO"
    assert re.match(r"^TSAL-20261201-[0-9A-F]{4}$", first["codigo_confirmacion"])
    assert first["codigo_confirmacion"] == second["codigo_confirmacion"]
    assert first["codigo_confirmacion"] != different_slot["codigo_confirmacion"]
    assert first["codigo_confirmacion"] != different_ref["codigo_confirmacion"]


def test_agendar_turno_medico_validation_errors() -> None:
    """Verifies all validation error codes on agendar_turno_medico."""
    res_esp = agendar_turno_medico("Neurocirugía", "Centro de Salud Central", "2026-12-01", "09:00")
    assert res_esp["codigo_error"] == "ESPECIALIDAD_NO_RECONOCIDA"

    res_centro = agendar_turno_medico("Cardiología", "Clínica Oeste", "2026-12-01", "09:00")
    assert res_centro["codigo_error"] == "CENTRO_SALUD_NO_VALIDO"

    for bad_date in ("2026/12/01", "01-12-2026", "2026-02-30", ""):
        res_date = agendar_turno_medico(
            "Cardiología", "Centro de Salud Central", bad_date, "09:00"
        )
        assert res_date["codigo_error"] == "FORMATO_FECHA_INVALIDO"

    for bad_time in ("9am", "9:00", "25:00", "12:60", ""):
        res_time = agendar_turno_medico(
            "Cardiología", "Centro de Salud Central", "2026-12-01", bad_time
        )
        assert res_time["codigo_error"] == "FORMATO_HORARIO_INVALIDO"

    res_unavail = agendar_turno_medico(
        "Cardiología", "Centro de Salud Central", "2026-12-01", "16:30"
    )
    assert res_unavail["codigo_error"] == "HORARIO_NO_DISPONIBLE"
    assert isinstance(res_unavail["horarios_disponibles_en_centro"], list)
    assert res_unavail["horarios_disponibles_en_centro"]

    res_empty_ref = agendar_turno_medico(
        "Cardiología", "Centro de Salud Central", "2026-12-01", "09:00", "   "
    )
    assert res_empty_ref["codigo_error"] == "REFERENCIA_INVALIDA"

    res_long_ref = agendar_turno_medico(
        "Cardiología",
        "Centro de Salud Central",
        "2026-12-01",
        "09:00",
        "CIUDADANO-" + ("X" * 35),
    )
    assert res_long_ref["codigo_error"] == "REFERENCIA_INVALIDA"


def test_agendar_turno_medico_rejects_real_pii_patterns() -> None:
    """Verifies active Zero-PII guard using dynamically constructed negative inputs."""
    # Construct PII-shaped inputs dynamically so zero raw PII literals appear in source files.
    dynamic_pii_inputs = [
        "ciudadano" + "@" + "ejemplo.invalid",
        ".".join(["123", "456", "789"]) + "-00",
        "1234" + "5678A",
        "X" + "1234" + "567B",
        "".join(["555", "123", "456", "78"]),
        "Bearer " + ("tok" * 6),
        "AI" + "za" + ("AbCdEfGhIj1234567890"),
    ]
    for candidate in dynamic_pii_inputs:
        res = agendar_turno_medico(
            especialidad="Cardiología",
            centro="Centro de Salud Central",
            fecha="2026-12-01",
            horario="09:00",
            referencia_ciudadano=candidate,
        )
        assert res["estado"] == "error", f"Expected PII rejection for candidate len={len(candidate)}"
        assert res["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"
        assert "datos personales" in res["mensaje"].lower()


@pytest.mark.parametrize(
    ("raw_id", "canonical_id", "expected_esp", "expected_status", "expected_pending"),
    [
        ("SAL-1001", "SAL-1001", "Cardiología", "En evaluación médica", 0),
        (" sal-1002 ", "SAL-1002", "Pediatría", "Turno asignado", 0),
        ("SAL-1003", "SAL-1003", "Odontología", "Requiere estudio complementario", 1),
        ("sal-1004", "SAL-1004", "Medicina General", "Completada", 0),
    ],
)
def test_consultar_estado_derivacion_synthetic_registry(
    raw_id: str,
    canonical_id: str,
    expected_esp: str,
    expected_status: str,
    expected_pending: int,
) -> None:
    """Verifies all 4 synthetic SAL-XXXX referrals and case/whitespace normalization."""
    res = consultar_estado_derivacion(raw_id)
    assert res["estado"] == "ok"
    assert res["id_derivacion"] == canonical_id
    assert res["especialidad_destino"] == expected_esp
    assert res["estado_derivacion"] == expected_status
    assert res["centro_origen"] in CENTROS_SALUD_DISPONIBLES
    assert res["centro_destino"] in CENTROS_SALUD_DISPONIBLES
    assert res["fecha_emision"]
    assert res["fecha_estimada_resolucion"]
    assert len(res["estudios_pendientes"]) == expected_pending
    assert res["simulado"] is True
    assert isinstance(res["siguiente_paso"], str) and len(res["siguiente_paso"]) >= 20


def test_consultar_estado_derivacion_errors() -> None:
    """Verifies DERIVACION_NO_ENCONTRADA and FORMATO_DERIVACION_INVALIDO error paths."""
    not_found = consultar_estado_derivacion("SAL-9999")
    assert not_found["estado"] == "error"
    assert not_found["codigo_error"] == "DERIVACION_NO_ENCONTRADA"
    assert "SAL-9999" in not_found["mensaje"]

    for malformed in ("", "   ", "1001", "SAL-12", "SAL-12345", "SAL-ABCD", "TRM-1001", "sal_1001"):
        bad = consultar_estado_derivacion(malformed)
        assert bad["estado"] == "error"
        assert bad["codigo_error"] == "FORMATO_DERIVACION_INVALIDO"
        assert "SAL-XXXX" in bad["mensaje"]


def test_kaizen_pii_before_regex_and_synthetic_ref_allowlist() -> None:
    """Verifies KZ-2026-11-27-04 PII-before-regex precedence and synthetic ref allowlist."""
    pii_email = "ciudadano" + "@" + "ejemplo.invalid"
    pii_dni = "1234" + "5678A"

    for pii_val in (pii_email, pii_dni):
        res_lookup = consultar_estado_derivacion(pii_val)
        assert res_lookup["estado"] == "error"
        assert res_lookup["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_booking_pii = agendar_turno_medico("Medicina General", "Centro de Salud Central", "fecha-invalida", "08:30", referencia_ciudadano=pii_email)
    assert res_booking_pii["estado"] == "error"
    assert res_booking_pii["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_non_synth = agendar_turno_medico("Medicina General", "Centro de Salud Central", "2026-12-01", "08:30", referencia_ciudadano="AB1234")
    assert res_non_synth["estado"] == "error"
    assert res_non_synth["codigo_error"] == "REFERENCIA_INVALIDA"
