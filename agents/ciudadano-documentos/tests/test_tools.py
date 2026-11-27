"""Exhaustive deterministic unit tests for Spanish tools in `app.tools`."""
from __future__ import annotations

import re

import pytest

from app.tools import (
    MAX_INPUT_LEN,
    SEDES_DISPONIBLES,
    agendar_cita_documento,
    consultar_disponibilidad_citas,
    consultar_estado_tramite,
    consultar_requisitos_documento,
)


@pytest.mark.parametrize(
    ("alias", "expected_code", "expected_name", "expected_fee", "expected_days"),
    [
        ("dni", "dni_cedula", "DNI / Cédula de Identidad", 15.0, 5),
        ("Cédula", "dni_cedula", "DNI / Cédula de Identidad", 15.0, 5),
        ("DNI/Cédula", "dni_cedula", "DNI / Cédula de Identidad", 15.0, 5),
        ("DNI / Cédula de Identidad", "dni_cedula", "DNI / Cédula de Identidad", 15.0, 5),
        ("Documento Nacional de Identidad", "dni_cedula", "DNI / Cédula de Identidad", 15.0, 5),
        ("carnet de identidad", "dni_cedula", "DNI / Cédula de Identidad", 15.0, 5),
        ("Pasaporte", "pasaporte", "Pasaporte", 85.0, 7),
        ("pasaporte electrónico", "pasaporte", "Pasaporte", 85.0, 7),
        ("pasaporte ordinario", "pasaporte", "Pasaporte", 85.0, 7),
        ("acta", "acta_nacimiento", "Acta de Nacimiento", 8.0, 2),
        ("Acta de Nacimiento", "acta_nacimiento", "Acta de Nacimiento", 8.0, 2),
        ("Partida de nacimiento", "acta_nacimiento", "Acta de Nacimiento", 8.0, 2),
        ("certificado de nacimiento", "acta_nacimiento", "Acta de Nacimiento", 8.0, 2),
        ("licencia", "licencia_conducir", "Licencia de Conducir", 45.0, 3),
        ("Licencia de Conducir", "licencia_conducir", "Licencia de Conducir", 45.0, 3),
        ("licencia de manejo", "licencia_conducir", "Licencia de Conducir", 45.0, 3),
        ("carnet de conducir", "licencia_conducir", "Licencia de Conducir", 45.0, 3),
        ("brevete", "licencia_conducir", "Licencia de Conducir", 45.0, 3),
    ],
)
def test_consultar_requisitos_documento_aliases_and_fields(
    alias: str,
    expected_code: str,
    expected_name: str,
    expected_fee: float,
    expected_days: int,
) -> None:
    """Verifies all 4 document types and Spanish aliases return complete deterministic info."""
    res = consultar_requisitos_documento(alias)
    assert res["estado"] == "ok"
    assert res["codigo_documento"] == expected_code
    assert res["documento"] == expected_name
    assert res["tasa_usd"] == expected_fee
    assert "USD" in res["tasa_formateada"]
    assert res["plazo_dias_habiles"] == expected_days
    assert "días hábiles" in res["plazo_entrega"]
    assert isinstance(res["vigencia"], str) and res["vigencia"]
    assert isinstance(res["requisitos"], list) and len(res["requisitos"]) >= 4
    assert all(isinstance(item, str) and item for item in res["requisitos"])
    assert "Retiro presencial" in res["canal_entrega"]
    assert "deterministas" in res["aviso"]


@pytest.mark.parametrize(
    "bad_doc",
    ["", "   ", "visa", "certificado medico", "x" * (MAX_INPUT_LEN + 1)],
)
def test_consultar_requisitos_documento_rejects_unknown_or_oversized(bad_doc: str) -> None:
    """Verifies unknown, empty, and oversized document types return Spanish error listing all 4."""
    res = consultar_requisitos_documento(bad_doc)
    assert res["estado"] == "error"
    assert res["codigo_error"] == "DOCUMENTO_NO_RECONOCIDO"
    assert "documentos soportados" in res["mensaje"].lower()
    assert res["documentos_soportados"] == [
        "DNI / Cédula de Identidad",
        "Pasaporte",
        "Acta de Nacimiento",
        "Licencia de Conducir",
    ]


def test_tool_outputs_are_pure_and_immutable_across_calls() -> None:
    """Mutating returned dicts/lists must never mutate internal catalogs."""
    first = consultar_requisitos_documento("DNI")
    first["requisitos"].append("requisito inyectado")
    first["documento"] = "MODIFICADO"

    second = consultar_requisitos_documento("DNI")
    assert second["documento"] == "DNI / Cédula de Identidad"
    assert "requisito inyectado" not in second["requisitos"]

    disp1 = consultar_disponibilidad_citas("Pasaporte", "Sede Central")
    disp1["disponibilidad"][0]["fechas"][0]["horarios"].append("23:59")
    disp2 = consultar_disponibilidad_citas("Pasaporte", "Sede Central")
    assert "23:59" not in disp2["disponibilidad"][0]["fechas"][0]["horarios"]


def test_consultar_disponibilidad_citas_all_and_filtered_sedes() -> None:
    """Verifies availability queries with and without sede filter and alias normalization."""
    all_sedes = consultar_disponibilidad_citas("DNI")
    assert all_sedes["estado"] == "ok"
    assert all_sedes["filtro_sede"] == ""
    assert all_sedes["sedes_disponibles"] == list(SEDES_DISPONIBLES)
    assert [entry["sede"] for entry in all_sedes["disponibilidad"]] == list(SEDES_DISPONIBLES)

    for alias, canonical in [
        ("central", "Sede Central"),
        ("Sede Norte", "Sede Norte"),
        ("sur", "Sede Sur"),
    ]:
        filtered = consultar_disponibilidad_citas("pasaporte", sede=alias)
        assert filtered["estado"] == "ok"
        assert filtered["filtro_sede"] == canonical
        assert len(filtered["disponibilidad"]) == 1
        assert filtered["disponibilidad"][0]["sede"] == canonical
        assert filtered["disponibilidad"][0]["fechas"]


def test_consultar_disponibilidad_citas_error_paths() -> None:
    """Verifies invalid document and invalid sede return structured Spanish errors."""
    bad_doc = consultar_disponibilidad_citas("desconocido")
    assert bad_doc["estado"] == "error"
    assert bad_doc["codigo_error"] == "DOCUMENTO_NO_RECONOCIDO"

    bad_sede = consultar_disponibilidad_citas("DNI", sede="Sede Este")
    assert bad_sede["estado"] == "error"
    assert bad_sede["codigo_error"] == "SEDE_NO_VALIDA"
    assert bad_sede["sedes_disponibles"] == list(SEDES_DISPONIBLES)


def test_agendar_cita_documento_deterministic_confirmation_code() -> None:
    """Verifies deterministic SHA-256 CITA-YYYYMMDD-XXXX code and distinctness across inputs."""
    first = agendar_cita_documento(
        tipo_documento="DNI",
        sede="Sede Central",
        fecha="2026-12-01",
        horario="09:00",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    second = agendar_cita_documento(
        tipo_documento="cédula",
        sede="central",
        fecha="2026-12-01",
        horario="09:00",
        referencia_ciudadano="ciudadano-demo",
    )
    different_slot = agendar_cita_documento(
        tipo_documento="DNI",
        sede="Sede Central",
        fecha="2026-12-01",
        horario="11:00",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    different_ref = agendar_cita_documento(
        tipo_documento="DNI",
        sede="Sede Central",
        fecha="2026-12-01",
        horario="09:00",
        referencia_ciudadano="CIUDADANO-02",
    )

    assert first["estado"] == "confirmada"
    assert first["simulado"] is True
    assert first["documento"] == "DNI / Cédula de Identidad"
    assert first["sede"] == "Sede Central"
    assert first["referencia_ciudadano"] == "CIUDADANO-DEMO"
    assert re.match(r"^CITA-20261201-[0-9A-F]{4}$", first["codigo_confirmacion"])
    assert first["codigo_confirmacion"] == second["codigo_confirmacion"]
    assert first["codigo_confirmacion"] != different_slot["codigo_confirmacion"]
    assert first["codigo_confirmacion"] != different_ref["codigo_confirmacion"]


def test_agendar_cita_documento_validation_errors() -> None:
    """Verifies all validation error codes on agendar_cita_documento."""
    res_doc = agendar_cita_documento("desconocido", "Sede Central", "2026-12-01", "09:00")
    assert res_doc["codigo_error"] == "DOCUMENTO_NO_RECONOCIDO"

    res_sede = agendar_cita_documento("DNI", "Sede Oeste", "2026-12-01", "09:00")
    assert res_sede["codigo_error"] == "SEDE_NO_VALIDA"

    for bad_date in ("2026/12/01", "01-12-2026", "2026-02-30", ""):
        res_date = agendar_cita_documento("DNI", "Sede Central", bad_date, "09:00")
        assert res_date["codigo_error"] == "FORMATO_FECHA_INVALIDO"

    for bad_time in ("9am", "9:00", "25:00", "12:60", ""):
        res_time = agendar_cita_documento("DNI", "Sede Central", "2026-12-01", bad_time)
        assert res_time["codigo_error"] == "FORMATO_HORARIO_INVALIDO"

    res_unavail = agendar_cita_documento("DNI", "Sede Central", "2026-12-01", "16:30")
    assert res_unavail["codigo_error"] == "HORARIO_NO_DISPONIBLE"
    assert isinstance(res_unavail["horarios_disponibles_en_sede"], list)
    assert res_unavail["horarios_disponibles_en_sede"]

    res_empty_ref = agendar_cita_documento("DNI", "Sede Central", "2026-12-01", "09:00", "   ")
    assert res_empty_ref["codigo_error"] == "REFERENCIA_INVALIDA"

    res_long_ref = agendar_cita_documento(
        "DNI", "Sede Central", "2026-12-01", "09:00", "CIUDADANO-" + ("X" * 35)
    )
    assert res_long_ref["codigo_error"] == "REFERENCIA_INVALIDA"


def test_agendar_cita_documento_rejects_real_pii_patterns() -> None:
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
        res = agendar_cita_documento(
            tipo_documento="DNI",
            sede="Sede Central",
            fecha="2026-12-01",
            horario="09:00",
            referencia_ciudadano=candidate,
        )
        assert res["estado"] == "error", f"Expected PII rejection for candidate len={len(candidate)}"
        assert res["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"
        assert "datos personales reales" in res["mensaje"].lower()


@pytest.mark.parametrize(
    ("raw_id", "canonical_id", "expected_doc", "expected_status", "expected_sede", "expected_pending"),
    [
        ("TRM-1001", "TRM-1001", "DNI / Cédula de Identidad", "En revisión", "Sede Central", 0),
        (" trm-1002 ", "TRM-1002", "Pasaporte", "Listo para retiro", "Sede Norte", 0),
        ("TRM-1003", "TRM-1003", "Acta de Nacimiento", "Aprobado", "Sede Sur", 0),
        ("trm-1004", "TRM-1004", "Licencia de Conducir", "Requiere documentación adicional", "Sede Central", 1),
    ],
)
def test_consultar_estado_tramite_synthetic_registry(
    raw_id: str,
    canonical_id: str,
    expected_doc: str,
    expected_status: str,
    expected_sede: str,
    expected_pending: int,
) -> None:
    """Verifies all 4 synthetic TRM-XXXX procedures and case/whitespace normalization."""
    res = consultar_estado_tramite(raw_id)
    assert res["estado"] == "ok"
    assert res["id_tramite"] == canonical_id
    assert res["documento"] == expected_doc
    assert res["estado_tramite"] == expected_status
    assert res["sede"] == expected_sede
    assert res["fecha_solicitud"]
    assert res["fecha_estimada_entrega"]
    assert len(res["documentos_pendientes"]) == expected_pending
    assert res["simulado"] is True
    assert isinstance(res["siguiente_paso"], str) and len(res["siguiente_paso"]) >= 20


def test_consultar_estado_tramite_errors() -> None:
    """Verifies TRAMITE_NO_ENCONTRADO and FORMATO_TRAMITE_INVALIDO error paths."""
    not_found = consultar_estado_tramite("TRM-9999")
    assert not_found["estado"] == "error"
    assert not_found["codigo_error"] == "TRAMITE_NO_ENCONTRADO"
    assert "TRM-9999" in not_found["mensaje"]

    for malformed in ("", "   ", "1001", "TRM-12", "TRM-12345", "TRM-ABCD", "trm_1001"):
        bad = consultar_estado_tramite(malformed)
        assert bad["estado"] == "error"
        assert bad["codigo_error"] == "FORMATO_TRAMITE_INVALIDO"
        assert "TRM-XXXX" in bad["mensaje"]


def test_kaizen_pii_before_regex_and_synthetic_ref_allowlist() -> None:
    """Verifies KZ-2026-11-27-04 PII-before-regex precedence and synthetic ref allowlist."""
    pii_email = "ciudadano" + "@" + "ejemplo.invalid"
    pii_dni = "1234" + "5678A"

    for pii_val in (pii_email, pii_dni):
        res_lookup = consultar_estado_tramite(pii_val)
        assert res_lookup["estado"] == "error"
        assert res_lookup["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_booking_pii = agendar_cita_documento("DNI", "Sede Central", "fecha-invalida", "09:00", referencia_ciudadano=pii_email)
    assert res_booking_pii["estado"] == "error"
    assert res_booking_pii["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_non_synth = agendar_cita_documento("DNI", "Sede Central", "2026-12-01", "09:00", referencia_ciudadano="AB1234")
    assert res_non_synth["estado"] == "error"
    assert res_non_synth["codigo_error"] == "REFERENCIA_INVALIDA"
