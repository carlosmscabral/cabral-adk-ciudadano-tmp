"""Exhaustive deterministic unit tests for Spanish public-education tools in `app.tools`."""
from __future__ import annotations

import re
import time

import pytest

from app.tools import (
    DISTRITOS_DISPONIBLES,
    MAX_INPUT_LEN,
    NIVELES_ESCOLARES_DISPONIBLES,
    TURNOS_DISPONIBLES,
    _contiene_pii_real,
    consultar_calendario_inscripcion_escolar,
    consultar_estado_beca,
    consultar_programas_becas,
    registrar_preinscripcion_educativa,
)


@pytest.mark.parametrize(
    ("alias", "expected_code", "expected_name"),
    [
        ("Secundaria", "beca_secundaria", "Beca Secundaria"),
        ("Beca Secundaria", "beca_secundaria", "Beca Secundaria"),
        ("escuela secundaria", "beca_secundaria", "Beca Secundaria"),
        ("Universitaria", "beca_universitaria", "Beca Universitaria"),
        ("Beca Universitaria", "beca_universitaria", "Beca Universitaria"),
        ("universidad", "beca_universitaria", "Beca Universitaria"),
        ("educación superior", "beca_universitaria", "Beca Universitaria"),
        ("Formación Técnica", "beca_formacion_tecnica", "Beca Formación Técnica"),
        ("Beca Formación Técnica", "beca_formacion_tecnica", "Beca Formación Técnica"),
        ("tecnicatura", "beca_formacion_tecnica", "Beca Formación Técnica"),
        ("terciario", "beca_formacion_tecnica", "Beca Formación Técnica"),
        ("Conectividad", "beca_conectividad", "Beca Conectividad"),
        ("Beca Conectividad", "beca_conectividad", "Beca Conectividad"),
        ("internet", "beca_conectividad", "Beca Conectividad"),
    ],
)
def test_consultar_programas_becas_aliases(
    alias: str,
    expected_code: str,
    expected_name: str,
) -> None:
    """Verifies all 4 scholarship programs and Spanish aliases resolve deterministically."""
    res = consultar_programas_becas(nivel_educativo=alias)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["total_programas"] == 1
    assert len(res["programas"]) == 1
    prog = res["programas"][0]
    assert prog["codigo_programa"] == expected_code
    assert prog["nombre"] == expected_name
    assert prog["estipendio_mensual_simulado_usd"] > 0
    assert prog["requisitos_elegibilidad"]
    assert prog["documentacion_requerida"]
    assert "menores" in res["aviso_privacidad"].lower()


def test_consultar_programas_becas_all_and_errors() -> None:
    """Verifies unfiltered scholarship listing and error handling for invalid filters."""
    all_progs = consultar_programas_becas()
    assert all_progs["estado"] == "ok"
    assert all_progs["simulado"] is True
    assert all_progs["total_programas"] == 4
    assert [p["nombre"] for p in all_progs["programas"]] == [
        "Beca Secundaria",
        "Beca Universitaria",
        "Beca Formación Técnica",
        "Beca Conectividad",
    ]

    unknown = consultar_programas_becas("Doctorado Espacial")
    assert unknown["estado"] == "error"
    assert unknown["codigo_error"] == "NIVEL_BECA_NO_RECONOCIDO"
    assert unknown["niveles_soportados"]
    assert unknown["programas_disponibles"]

    oversized = consultar_programas_becas("x" * (MAX_INPUT_LEN + 1))
    assert oversized["estado"] == "error"
    assert oversized["codigo_error"] == "NIVEL_BECA_INVALIDO"


def test_consultar_programas_becas_docstring_canonical_levels_eval_01() -> None:
    """EVAL-01 regression: docstring advertises only canonical short levels while aliases still parse."""
    doc = consultar_programas_becas.__doc__ or ""
    for canonical in ("Secundaria", "Universitaria", "Formación Técnica", "Conectividad"):
        assert f'"{canonical}"' in doc
    assert '""' in doc
    for prefixed in (
        '"Beca Secundaria"',
        '"Beca Universitaria"',
        '"Beca Formación Técnica"',
        '"Beca Conectividad"',
    ):
        assert prefixed not in doc

    # Defensive alias parsing remains intact and identical to canonical output.
    assert consultar_programas_becas("Beca Universitaria") == consultar_programas_becas(
        "Universitaria"
    )


@pytest.mark.parametrize(
    ("nivel_alias", "expected_nivel"),
    [
        ("Inicial", "Inicial"),
        ("jardín de infantes", "Inicial"),
        ("Primaria", "Primaria"),
        ("escuela primaria", "Primaria"),
        ("Secundaria", "Secundaria"),
        ("nivel secundario", "Secundaria"),
        ("Educación de Adultos", "Educación de Adultos"),
        ("adultos", "Educación de Adultos"),
    ],
)
def test_consultar_calendario_inscripcion_escolar_levels_and_districts(
    nivel_alias: str,
    expected_nivel: str,
) -> None:
    """Verifies school enrollment calendar across all 4 levels and 3 synthetic districts."""
    all_districts = consultar_calendario_inscripcion_escolar(nivel=nivel_alias)
    assert all_districts["estado"] == "ok"
    assert all_districts["simulado"] is True
    assert all_districts["nivel"] == expected_nivel
    assert all_districts["filtro_distrito"] == ""
    assert [c["distrito"] for c in all_districts["calendarios"]] == list(
        DISTRITOS_DISPONIBLES
    )
    for cal in all_districts["calendarios"]:
        assert cal["fecha_inicio"]
        assert cal["fecha_fin"]
        assert cal["turnos_disponibles"] == list(TURNOS_DISPONIBLES)

    filtered = consultar_calendario_inscripcion_escolar(
        nivel=nivel_alias, distrito="norte"
    )
    assert filtered["estado"] == "ok"
    assert filtered["filtro_distrito"] == "Distrito Norte"
    assert len(filtered["calendarios"]) == 1
    assert filtered["calendarios"][0]["distrito"] == "Distrito Norte"


def test_consultar_calendario_inscripcion_escolar_errors() -> None:
    """Verifies structured Spanish errors for unsupported levels and districts."""
    bad_level = consultar_calendario_inscripcion_escolar(nivel="Posgrado")
    assert bad_level["estado"] == "error"
    assert bad_level["codigo_error"] == "NIVEL_ESCOLAR_NO_RECONOCIDO"
    assert bad_level["niveles_disponibles"] == list(NIVELES_ESCOLARES_DISPONIBLES)

    bad_district = consultar_calendario_inscripcion_escolar(
        nivel="Primaria", distrito="Distrito Oeste"
    )
    assert bad_district["estado"] == "error"
    assert bad_district["codigo_error"] == "DISTRITO_NO_VALIDO"
    assert bad_district["distritos_disponibles"] == list(DISTRITOS_DISPONIBLES)


def test_advertised_labels_round_trip_cleanly_kaizen_rec_01() -> None:
    """Kaizen REC-01: Every advertised label in *_soportados / *_disponibles MUST round-trip."""
    becas_all = consultar_programas_becas()
    for label in becas_all["niveles_soportados"]:
        res = consultar_programas_becas(nivel_educativo=label)
        assert res["estado"] == "ok", f"Advertised nivel_soportado {label!r} failed round-trip"
        assert res["total_programas"] >= 1

    for prog_label in becas_all["programas_disponibles"]:
        res = consultar_programas_becas(nivel_educativo=prog_label)
        assert res["estado"] == "ok", f"Advertised programa_disponible {prog_label!r} failed round-trip"
        assert res["total_programas"] == 1

    cal_primaria = consultar_calendario_inscripcion_escolar(nivel="Primaria")
    for nivel_label in cal_primaria["niveles_disponibles"]:
        res_nivel = consultar_calendario_inscripcion_escolar(nivel=nivel_label)
        assert res_nivel["estado"] == "ok", f"Advertised nivel {nivel_label!r} failed round-trip"
        for distrito_label in cal_primaria["distritos_disponibles"]:
            res_dist = consultar_calendario_inscripcion_escolar(
                nivel=nivel_label, distrito=distrito_label
            )
            assert res_dist["estado"] == "ok", (
                f"Advertised distrito {distrito_label!r} failed round-trip"
            )
            for turno_label in cal_primaria["turnos_disponibles"]:
                res_pre = registrar_preinscripcion_educativa(
                    nivel=nivel_label,
                    distrito=distrito_label,
                    turno=turno_label,
                    referencia_ciudadano="CIUDADANO-DEMO",
                )
                assert res_pre["estado"] == "confirmado", (
                    f"Advertised combo ({nivel_label!r}, {distrito_label!r}, {turno_label!r}) failed"
                )


def test_tool_outputs_are_pure_and_immutable_across_calls() -> None:
    """Mutating returned dicts/lists must never mutate internal immutable catalogs."""
    beca1 = consultar_programas_becas("Universitaria")
    beca1["programas"][0]["requisitos_elegibilidad"].append("requisito inyectado")
    beca2 = consultar_programas_becas("Universitaria")
    assert "requisito inyectado" not in beca2["programas"][0]["requisitos_elegibilidad"]

    cal1 = consultar_calendario_inscripcion_escolar("Primaria", "Distrito Norte")
    cal1["calendarios"][0]["turnos_disponibles"].append("Madrugada")
    cal1["documentacion_inscripcion"].append("doc falso")
    cal2 = consultar_calendario_inscripcion_escolar("Primaria", "Distrito Norte")
    assert "Madrugada" not in cal2["calendarios"][0]["turnos_disponibles"]
    assert "doc falso" not in cal2["documentacion_inscripcion"]

    est1 = consultar_estado_beca("EDU-1003")
    est1["documentos_pendientes"].append("extra falso")
    est2 = consultar_estado_beca("EDU-1003")
    assert "extra falso" not in est2["documentos_pendientes"]


def test_registrar_preinscripcion_educativa_deterministic_code() -> None:
    """Verifies deterministic SHA-256 INS-20261201-XXXX code and distinctness."""
    first = registrar_preinscripcion_educativa(
        nivel="Primaria",
        distrito="Distrito Norte",
        turno="Mañana",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    second = registrar_preinscripcion_educativa(
        nivel="escuela primaria",
        distrito="norte",
        turno="matutino",
        referencia_ciudadano="ciudadano-demo",
    )
    different_turno = registrar_preinscripcion_educativa(
        nivel="Primaria",
        distrito="Distrito Norte",
        turno="Tarde",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    different_ref = registrar_preinscripcion_educativa(
        nivel="Primaria",
        distrito="Distrito Norte",
        turno="Mañana",
        referencia_ciudadano="CIUDADANO-02",
    )

    assert first["estado"] == "confirmado"
    assert first["simulado"] is True
    assert first["nivel"] == "Primaria"
    assert first["distrito"] == "Distrito Norte"
    assert first["turno"] == "Mañana"
    assert first["referencia_ciudadano"] == "CIUDADANO-DEMO"
    assert re.match(r"^INS-20261201-[0-9A-F]{4}$", first["codigo_preinscripcion"])
    assert first["codigo_preinscripcion"] == second["codigo_preinscripcion"]
    assert first["codigo_preinscripcion"] != different_turno["codigo_preinscripcion"]
    assert first["codigo_preinscripcion"] != different_ref["codigo_preinscripcion"]


def test_registrar_preinscripcion_educativa_validation_errors() -> None:
    """Verifies all validation error codes on registrar_preinscripcion_educativa."""
    assert (
        registrar_preinscripcion_educativa("Posgrado", "Distrito Centro", "Mañana")[
            "codigo_error"
        ]
        == "NIVEL_ESCOLAR_NO_RECONOCIDO"
    )
    assert (
        registrar_preinscripcion_educativa("Primaria", "Distrito Este", "Mañana")[
            "codigo_error"
        ]
        == "DISTRITO_NO_VALIDO"
    )
    assert (
        registrar_preinscripcion_educativa("Primaria", "Distrito Centro", "Madrugada")[
            "codigo_error"
        ]
        == "TURNO_NO_VALIDO"
    )
    assert (
        registrar_preinscripcion_educativa("Primaria", "Distrito Centro", "Mañana", "   ")[
            "codigo_error"
        ]
        == "REFERENCIA_INVALIDA"
    )
    assert (
        registrar_preinscripcion_educativa(
            "Primaria", "Distrito Centro", "Mañana", "CIUDADANO-" + ("X" * 35)
        )["codigo_error"]
        == "REFERENCIA_INVALIDA"
    )
    # Rejects arbitrary non-synthetic short record numbers or bare student first names (SEC-W2-01-01)
    for non_synthetic in ("HC-123456", "AAA123456", "Estudiante"):
        res = registrar_preinscripcion_educativa(
            "Primaria", "Distrito Centro", "Mañana", non_synthetic
        )
        assert res["estado"] == "error"
        assert res["codigo_error"] == "REFERENCIA_INVALIDA"


def test_registrar_preinscripcion_rejects_real_pii_and_student_names() -> None:
    """Verifies active Zero-PII & minor-name guard using dynamically constructed inputs."""
    # Construct PII-shaped inputs dynamically so zero raw PII literals appear in source files.
    dynamic_pii_inputs = [
        "familia" + "@" + "ejemplo.invalid",
        ".".join(["123", "456", "789"]) + "-00",
        "1234" + "5678A",
        "X" + "1234" + "567B",
        "".join(["555", "123", "456", "78"]),
        "Bearer " + ("tok" * 6),
        "AI" + "za" + ("AbCdEfGhIj1234567890"),
        "Estudiante" + " " + "Ejemplo",
        "Menor" + " " + "Prueba",
    ]
    for candidate in dynamic_pii_inputs:
        res = registrar_preinscripcion_educativa(
            nivel="Primaria",
            distrito="Distrito Norte",
            turno="Mañana",
            referencia_ciudadano=candidate,
        )
        assert res["estado"] == "error", (
            f"Expected PII rejection for candidate len={len(candidate)}"
        )
        assert res["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"
        assert "menores" in res["mensaje"].lower()


def test_contiene_pii_real_bounds_scan_length_internally_sec_w2_01_01() -> None:
    """Kaizen SEC-W2-01-01: _contiene_pii_real() bounds slice internally against ReDoS."""
    long_adversarial = ("a" * 5000) + "@"
    start = time.perf_counter()
    assert _contiene_pii_real(long_adversarial) is False
    elapsed = time.perf_counter() - start
    assert elapsed < 0.05, f"_contiene_pii_real took {elapsed:.3f}s on oversized input"

    # PII beyond the internal 512-char bound is not scanned linearly past the cap;
    # within the 512-char bound it is always detected.
    assert _contiene_pii_real("demo" + "@" + "ejemplo.invalid") is True


@pytest.mark.parametrize(
    ("raw_id", "canonical_id", "expected_prog", "expected_status", "expected_pending"),
    [
        ("EDU-1001", "EDU-1001", "Beca Secundaria", "En evaluación socioeconómica", 0),
        (" edu-1002 ", "EDU-1002", "Beca Universitaria", "Beca adjudicada", 0),
        (
            "EDU-1003",
            "EDU-1003",
            "Beca Formación Técnica",
            "Requiere constancia de alumno regular",
            1,
        ),
        ("edu-1004", "EDU-1004", "Beca Conectividad", "En lista de espera", 0),
    ],
)
def test_consultar_estado_beca_synthetic_registry(
    raw_id: str,
    canonical_id: str,
    expected_prog: str,
    expected_status: str,
    expected_pending: int,
) -> None:
    """Verifies all 4 synthetic EDU-XXXX applications and case/whitespace normalization."""
    res = consultar_estado_beca(raw_id)
    assert res["estado"] == "ok"
    assert res["id_postulacion"] == canonical_id
    assert res["programa_beca"] == expected_prog
    assert res["estado_postulacion"] == expected_status
    assert res["distrito"] in DISTRITOS_DISPONIBLES
    assert res["fecha_postulacion"]
    assert res["fecha_estimada_resolucion"]
    assert len(res["documentos_pendientes"]) == expected_pending
    assert res["simulado"] is True
    assert isinstance(res["siguiente_paso"], str) and len(res["siguiente_paso"]) >= 20


def test_consultar_estado_beca_errors() -> None:
    """Verifies POSTULACION_NO_ENCONTRADA and FORMATO_POSTULACION_INVALIDO error paths."""
    not_found = consultar_estado_beca("EDU-9999")
    assert not_found["estado"] == "error"
    assert not_found["codigo_error"] == "POSTULACION_NO_ENCONTRADA"
    assert "EDU-9999" in not_found["mensaje"]

    for malformed in ("", "   ", "1001", "EDU-12", "EDU-12345", "EDU-ABCD", "SAL-1001", "edu_1001"):
        bad = consultar_estado_beca(malformed)
        assert bad["estado"] == "error"
        assert bad["codigo_error"] == "FORMATO_POSTULACION_INVALIDO"
        assert "EDU-XXXX" in bad["mensaje"]


def test_kaizen_pii_before_regex_and_synthetic_ref_allowlist() -> None:
    """Verifies KZ-2026-11-27-04 PII-before-regex precedence and synthetic ref allowlist."""
    pii_email = "ciudadano" + "@" + "ejemplo.invalid"
    pii_dni = "1234" + "5678A"

    for pii_val in (pii_email, pii_dni):
        res_lookup = consultar_estado_beca(pii_val)
        assert res_lookup["estado"] == "error"
        assert res_lookup["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_booking_pii = registrar_preinscripcion_educativa("NivelInvalido", "Distrito Norte", "Mañana", referencia_ciudadano=pii_email)
    assert res_booking_pii["estado"] == "error"
    assert res_booking_pii["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_non_synth = registrar_preinscripcion_educativa("Primaria", "Distrito Norte", "Mañana", referencia_ciudadano="AB1234")
    assert res_non_synth["estado"] == "error"
    assert res_non_synth["codigo_error"] == "REFERENCIA_INVALIDA"
