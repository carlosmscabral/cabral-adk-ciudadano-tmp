"""Exhaustive deterministic unit tests for Spanish employment & training tools in `app.tools`."""
from __future__ import annotations

import re
import time

import pytest

from app.tools import (
    AREAS_SOPORTADAS,
    CODIGOS_CURSO_DISPONIBLES,
    MAX_INPUT_LEN,
    MODALIDADES_DISPONIBLES,
    MODALIDADES_LABORALES_SOPORTADAS,
    _contiene_pii_real,
    consultar_cursos_capacitacion,
    consultar_estado_postulacion_laboral,
    consultar_requisitos_seguro_desempleo,
    inscribir_curso_capacitacion,
)


@pytest.mark.parametrize(
    ("area_alias", "expected_code", "expected_name"),
    [
        ("Tecnología", "CUR-WEB-01", "Desarrollo Web Inicial"),
        ("programación", "CUR-WEB-01", "Desarrollo Web Inicial"),
        ("Oficios Técnicos", "CUR-ELE-02", "Instalaciones Eléctricas Domiciliarias"),
        ("electricidad", "CUR-ELE-02", "Instalaciones Eléctricas Domiciliarias"),
        ("Servicios Digitales", "CUR-DIG-03", "Atención al Cliente Digital"),
        ("atención al cliente", "CUR-DIG-03", "Atención al Cliente Digital"),
        ("Administración", "CUR-ADM-04", "Administración Contable Básica"),
        ("contabilidad", "CUR-ADM-04", "Administración Contable Básica"),
    ],
)
def test_consultar_cursos_capacitacion_areas_and_aliases(
    area_alias: str,
    expected_code: str,
    expected_name: str,
) -> None:
    """Verifies all 4 vocational courses and Spanish area aliases resolve deterministically."""
    res = consultar_cursos_capacitacion(area=area_alias)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["total_cursos"] == 1
    curso = res["cursos"][0]
    assert curso["codigo_curso"] == expected_code
    assert curso["nombre"] == expected_name
    assert curso["carga_horaria_horas"] > 0
    assert curso["cupos_disponibles_simulados"] > 0
    assert "gratuito" in curso["arancel"].lower()
    assert "cbu" in res["aviso_privacidad"].lower()


def test_consultar_cursos_capacitacion_all_modalities_and_errors() -> None:
    """Verifies unfiltered listing, modality filtering, empty intersection, and error paths."""
    all_courses = consultar_cursos_capacitacion()
    assert all_courses["estado"] == "ok"
    assert all_courses["simulado"] is True
    assert all_courses["total_cursos"] == 4
    assert [c["codigo_curso"] for c in all_courses["cursos"]] == list(
        CODIGOS_CURSO_DISPONIBLES
    )

    virtual_only = consultar_cursos_capacitacion(modalidad="Virtual")
    assert virtual_only["estado"] == "ok"
    assert {c["codigo_curso"] for c in virtual_only["cursos"]} == {
        "CUR-WEB-01",
        "CUR-DIG-03",
        "CUR-ADM-04",
    }

    presencial_web = consultar_cursos_capacitacion(
        area="Tecnología", modalidad="Presencial"
    )
    assert presencial_web["estado"] == "ok"
    assert presencial_web["total_cursos"] == 0
    assert presencial_web["cursos"] == []
    assert "mensaje" in presencial_web

    bad_area = consultar_cursos_capacitacion(area="Astronáutica")
    assert bad_area["estado"] == "error"
    assert bad_area["codigo_error"] == "AREA_NO_RECONOCIDA"
    assert bad_area["areas_soportadas"] == list(AREAS_SOPORTADAS)

    bad_mod = consultar_cursos_capacitacion(modalidad="Telepática")
    assert bad_mod["estado"] == "error"
    assert bad_mod["codigo_error"] == "MODALIDAD_NO_VALIDA"
    assert bad_mod["modalidades_disponibles"] == list(MODALIDADES_DISPONIBLES)

    oversized_area = consultar_cursos_capacitacion(area="a" * (MAX_INPUT_LEN + 1))
    assert oversized_area["estado"] == "error"
    assert oversized_area["codigo_error"] == "AREA_INVALIDA"

    oversized_mod = consultar_cursos_capacitacion(modalidad="m" * (MAX_INPUT_LEN + 1))
    assert oversized_mod["estado"] == "error"
    assert oversized_mod["codigo_error"] == "MODALIDAD_INVALIDA"


@pytest.mark.parametrize(
    ("alias", "expected_label", "expected_min_months"),
    [
        ("Relación de Dependencia", "Relación de Dependencia", 6),
        ("asalariado", "Relación de Dependencia", 6),
        ("Trabajador Temporario", "Trabajador Temporario", 3),
        ("eventual", "Trabajador Temporario", 3),
        ("Construcción", "Construcción", 8),
        ("industria de la construcción", "Construcción", 8),
    ],
)
def test_consultar_requisitos_seguro_desempleo_regimes(
    alias: str,
    expected_label: str,
    expected_min_months: int,
) -> None:
    """Verifies all 3 unemployment insurance regimes and Spanish aliases."""
    res = consultar_requisitos_seguro_desempleo(modalidad_laboral=alias)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["total_regimenes"] == 1
    reg = res["regimenes"][0]
    assert reg["modalidad_laboral"] == expected_label
    assert reg["aportes_minimos_meses"] == expected_min_months
    assert reg["requisitos_elegibilidad"]
    assert reg["documentacion_requerida"]


def test_consultar_requisitos_seguro_desempleo_all_and_errors() -> None:
    """Verifies listing all 3 labor regimes and invalid filter errors."""
    all_reg = consultar_requisitos_seguro_desempleo()
    assert all_reg["estado"] == "ok"
    assert all_reg["total_regimenes"] == 3
    assert [r["modalidad_laboral"] for r in all_reg["regimenes"]] == list(
        MODALIDADES_LABORALES_SOPORTADAS
    )

    unknown = consultar_requisitos_seguro_desempleo("Monotributo Espacial")
    assert unknown["estado"] == "error"
    assert unknown["codigo_error"] == "MODALIDAD_LABORAL_NO_RECONOCIDA"
    assert unknown["modalidades_laborales_soportadas"] == list(
        MODALIDADES_LABORALES_SOPORTADAS
    )

    oversized = consultar_requisitos_seguro_desempleo("x" * (MAX_INPUT_LEN + 1))
    assert oversized["estado"] == "error"
    assert oversized["codigo_error"] == "MODALIDAD_LABORAL_INVALIDA"


def test_tool_docstrings_advertise_exact_canonical_values_eval_01() -> None:
    """Kaizen EVAL-01: Tool docstrings advertise exact canonical argument values used in evalset."""
    cursos_doc = consultar_cursos_capacitacion.__doc__ or ""
    for area in AREAS_SOPORTADAS:
        assert f'"{area}"' in cursos_doc
    for mod in MODALIDADES_DISPONIBLES:
        assert f'"{mod}"' in cursos_doc

    seguro_doc = consultar_requisitos_seguro_desempleo.__doc__ or ""
    for mod_lab in MODALIDADES_LABORALES_SOPORTADAS:
        assert f'"{mod_lab}"' in seguro_doc

    inscribir_doc = inscribir_curso_capacitacion.__doc__ or ""
    for codigo in CODIGOS_CURSO_DISPONIBLES:
        assert f'"{codigo}"' in inscribir_doc
    for mod in MODALIDADES_DISPONIBLES:
        assert f'"{mod}"' in inscribir_doc
    assert '"CIUDADANO-DEMO"' in inscribir_doc

    estado_doc = consultar_estado_postulacion_laboral.__doc__ or ""
    assert '"EMP-1001"' in estado_doc
    assert '"EMP-1002"' in estado_doc


def test_advertised_labels_round_trip_cleanly_kaizen_rec_01() -> None:
    """Kaizen REC-01: Every advertised label in *_soportadas / *_disponibles MUST round-trip."""
    cursos_all = consultar_cursos_capacitacion()
    for area_label in cursos_all["areas_soportadas"]:
        res_area = consultar_cursos_capacitacion(area=area_label)
        assert res_area["estado"] == "ok", f"Advertised area {area_label!r} failed round-trip"
        assert res_area["total_cursos"] >= 1

    for mod_label in cursos_all["modalidades_disponibles"]:
        res_mod = consultar_cursos_capacitacion(modalidad=mod_label)
        assert res_mod["estado"] == "ok", f"Advertised modalidad {mod_label!r} failed round-trip"
        assert res_mod["total_cursos"] >= 1

    for curso in cursos_all["cursos"]:
        codigo = curso["codigo_curso"]
        for mod in curso["modalidades_disponibles"]:
            res_ins = inscribir_curso_capacitacion(
                codigo_curso=codigo,
                sede_o_modalidad=mod,
                referencia_ciudadano="CIUDADANO-DEMO",
            )
            assert res_ins["estado"] == "confirmado", (
                f"Advertised combo ({codigo!r}, {mod!r}) failed round-trip"
            )
        # Advertised sede_referencia must also round-trip for its own course.
        res_sede = inscribir_curso_capacitacion(
            codigo_curso=codigo,
            sede_o_modalidad=curso["sede_referencia"],
            referencia_ciudadano="CIUDADANO-DEMO",
        )
        assert res_sede["estado"] == "confirmado", (
            f"Advertised sede {curso['sede_referencia']!r} for {codigo!r} failed round-trip"
        )

    seguro_all = consultar_requisitos_seguro_desempleo()
    for mod_lab in seguro_all["modalidades_laborales_soportadas"]:
        res_lab = consultar_requisitos_seguro_desempleo(modalidad_laboral=mod_lab)
        assert res_lab["estado"] == "ok", (
            f"Advertised modalidad_laboral {mod_lab!r} failed round-trip"
        )
        assert res_lab["total_regimenes"] == 1


def test_tool_outputs_are_pure_and_immutable_across_calls() -> None:
    """Mutating returned dicts/lists must never mutate internal immutable catalogs."""
    c1 = consultar_cursos_capacitacion(area="Tecnología")
    c1["cursos"][0]["requisitos_ingreso"].append("requisito falso")
    c1["cursos"][0]["modalidades_disponibles"].append("Telepática")
    c2 = consultar_cursos_capacitacion(area="Tecnología")
    assert "requisito falso" not in c2["cursos"][0]["requisitos_ingreso"]
    assert "Telepática" not in c2["cursos"][0]["modalidades_disponibles"]

    s1 = consultar_requisitos_seguro_desempleo("Relación de Dependencia")
    s1["regimenes"][0]["documentacion_requerida"].append("doc falso")
    s2 = consultar_requisitos_seguro_desempleo("Relación de Dependencia")
    assert "doc falso" not in s2["regimenes"][0]["documentacion_requerida"]

    e1 = consultar_estado_postulacion_laboral("EMP-1004")
    e1["documentos_pendientes"].append("extra falso")
    e2 = consultar_estado_postulacion_laboral("EMP-1004")
    assert "extra falso" not in e2["documentos_pendientes"]


def test_inscribir_curso_capacitacion_deterministic_code() -> None:
    """Verifies deterministic SHA-256 CAP-20261201-XXXX code and distinctness."""
    first = inscribir_curso_capacitacion(
        codigo_curso="CUR-WEB-01",
        sede_o_modalidad="Virtual",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    second = inscribir_curso_capacitacion(
        codigo_curso=" cur-web-01 ",
        sede_o_modalidad="en línea",
        referencia_ciudadano="ciudadano-demo",
    )
    different_mod = inscribir_curso_capacitacion(
        codigo_curso="CUR-WEB-01",
        sede_o_modalidad="Híbrida",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    different_ref = inscribir_curso_capacitacion(
        codigo_curso="CUR-WEB-01",
        sede_o_modalidad="Virtual",
        referencia_ciudadano="CIUDADANO-02",
    )

    assert first["estado"] == "confirmado"
    assert first["simulado"] is True
    assert first["codigo_curso"] == "CUR-WEB-01"
    assert first["nombre_curso"] == "Desarrollo Web Inicial"
    assert first["modalidad"] == "Virtual"
    assert first["referencia_ciudadano"] == "CIUDADANO-DEMO"
    assert re.match(r"^CAP-20261201-[0-9A-F]{4}$", first["codigo_inscripcion"])
    assert first["codigo_inscripcion"] == second["codigo_inscripcion"]
    assert first["codigo_inscripcion"] != different_mod["codigo_inscripcion"]
    assert first["codigo_inscripcion"] != different_ref["codigo_inscripcion"]


def test_inscribir_curso_capacitacion_validation_errors() -> None:
    """Verifies all validation error codes on inscribir_curso_capacitacion."""
    bad_course = inscribir_curso_capacitacion("CUR-XYZ-99", "Virtual", "CIUDADANO-DEMO")
    assert bad_course["estado"] == "error"
    assert bad_course["codigo_error"] == "CURSO_NO_VALIDO"
    assert bad_course["codigos_curso_disponibles"] == list(CODIGOS_CURSO_DISPONIBLES)

    bad_mod = inscribir_curso_capacitacion("CUR-WEB-01", "Satelital", "CIUDADANO-DEMO")
    assert bad_mod["estado"] == "error"
    assert bad_mod["codigo_error"] == "MODALIDAD_NO_VALIDA"

    unsupported_mod = inscribir_curso_capacitacion(
        "CUR-WEB-01", "Presencial", "CIUDADANO-DEMO"
    )
    assert unsupported_mod["estado"] == "error"
    assert unsupported_mod["codigo_error"] == "MODALIDAD_NO_DISPONIBLE_PARA_CURSO"

    wrong_sede = inscribir_curso_capacitacion(
        "CUR-WEB-01", "Escuela Pública de Oficios Sur", "CIUDADANO-DEMO"
    )
    assert wrong_sede["estado"] == "error"
    assert wrong_sede["codigo_error"] == "MODALIDAD_NO_DISPONIBLE_PARA_CURSO"

    empty_ref = inscribir_curso_capacitacion("CUR-WEB-01", "Virtual", "   ")
    assert empty_ref["codigo_error"] == "REFERENCIA_INVALIDA"

    too_long_ref = inscribir_curso_capacitacion(
        "CUR-WEB-01", "Virtual", "CIUDADANO-" + ("X" * 35)
    )
    assert too_long_ref["codigo_error"] == "REFERENCIA_INVALIDA"

    # Rejects arbitrary non-synthetic short record numbers or bare first names (SEC-W2-01-01)
    for non_synthetic in ("CV-123456", "AAA123456", "Postulante"):
        res = inscribir_curso_capacitacion("CUR-WEB-01", "Virtual", non_synthetic)
        assert res["estado"] == "error"
        assert res["codigo_error"] == "REFERENCIA_INVALIDA"


def test_inscribir_curso_invalid_code_error_includes_course_names_and_stop_guidance_eval_01() -> None:
    """Kaizen EVAL-01: CURSO_NO_VALIDO payload includes course names and docstring forbids redundant lookup."""
    bad_course = inscribir_curso_capacitacion("CUR-XYZ-99", "Virtual", "CIUDADANO-DEMO")
    assert bad_course["estado"] == "error"
    assert bad_course["codigo_error"] == "CURSO_NO_VALIDO"
    assert bad_course["codigos_curso_disponibles"] == list(CODIGOS_CURSO_DISPONIBLES)
    for expected_fragment in (
        "CUR-WEB-01 (Desarrollo Web Inicial)",
        "CUR-ELE-02 (Instalaciones Eléctricas Domiciliarias)",
        "CUR-DIG-03 (Atención al Cliente Digital)",
        "CUR-ADM-04 (Administración Contable Básica)",
    ):
        assert expected_fragment in bad_course["mensaje"]

    inscribir_doc = inscribir_curso_capacitacion.__doc__ or ""
    assert "CURSO_NO_VALIDO" in inscribir_doc
    assert "sin invocar" in inscribir_doc.lower()
    assert "consultar_cursos_capacitacion" in inscribir_doc


def test_inscribir_curso_rejects_pii_cbu_iban_tax_ids_and_names() -> None:
    """Verifies active Zero-PII guard using dynamically constructed inputs."""
    # Construct PII-shaped inputs dynamically so zero raw PII literals appear in source files.
    dynamic_pii_inputs = [
        "cv" + "@" + "ejemplo.invalid",
        ".".join(["123", "456", "789"]) + "-00",
        "-".join(["30", "12345678", "9"]),  # Employer CUIT
        "ES" + "91" + "21000418450200051332",  # IBAN
        "".join(["0170", "0992", "2000", "0001", "2345", "67"]),  # 22-digit CBU
        "1234" + "5678A",
        "X" + "1234" + "567B",
        "".join(["555", "123", "456", "78"]),
        "Bearer " + ("tok" * 6),
        "AI" + "za" + ("AbCdEfGhIj1234567890"),
        "Candidato" + " " + "Ejemplo",
    ]
    for candidate in dynamic_pii_inputs:
        res = inscribir_curso_capacitacion(
            codigo_curso="CUR-WEB-01",
            sede_o_modalidad="Virtual",
            referencia_ciudadano=candidate,
        )
        assert res["estado"] == "error", (
            f"Expected PII rejection for candidate len={len(candidate)}"
        )
        assert res["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"
        assert "cbu" in res["mensaje"].lower()

    # Also verify technical PII passed in sede_o_modalidad is blocked.
    pii_in_sede = inscribir_curso_capacitacion(
        codigo_curso="CUR-WEB-01",
        sede_o_modalidad="cv" + "@" + "ejemplo.invalid",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    assert pii_in_sede["estado"] == "error"
    assert pii_in_sede["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"


def test_contiene_pii_real_bounds_scan_length_internally_sec_w2_01_01() -> None:
    """Kaizen SEC-W2-01-01: _contiene_pii_real() bounds slice internally against ReDoS."""
    long_adversarial = ("a" * 5000) + "@"
    start = time.perf_counter()
    assert _contiene_pii_real(long_adversarial) is False
    elapsed = time.perf_counter() - start
    assert elapsed < 0.05, f"_contiene_pii_real took {elapsed:.3f}s on oversized input"

    assert _contiene_pii_real("demo" + "@" + "ejemplo.invalid") is True


@pytest.mark.parametrize(
    ("raw_id", "canonical_id", "expected_status", "expected_pending"),
    [
        ("EMP-1001", "EMP-1001", "Inscripción confirmada en capacitación", 0),
        (" emp-1002 ", "EMP-1002", "Seguro por desempleo aprobado", 0),
        ("EMP-1003", "EMP-1003", "Entrevista de orientación laboral pendiente", 0),
        ("emp-1004", "EMP-1004", "Documentación laboral incompleta", 1),
    ],
)
def test_consultar_estado_postulacion_laboral_synthetic_registry(
    raw_id: str,
    canonical_id: str,
    expected_status: str,
    expected_pending: int,
) -> None:
    """Verifies all 4 synthetic EMP-XXXX labor dossiers and case/whitespace normalization."""
    res = consultar_estado_postulacion_laboral(raw_id)
    assert res["estado"] == "ok"
    assert res["id_expediente"] == canonical_id
    assert res["estado_expediente"] == expected_status
    assert res["tipo_tramite"]
    assert res["sede_referencia"]
    assert res["fecha_registro"]
    assert res["fecha_estimada_actualizacion"]
    assert len(res["documentos_pendientes"]) == expected_pending
    assert res["simulado"] is True
    assert isinstance(res["siguiente_paso"], str) and len(res["siguiente_paso"]) >= 20


def test_consultar_estado_postulacion_laboral_errors() -> None:
    """Verifies EXPEDIENTE_NO_ENCONTRADO and FORMATO_EXPEDIENTE_INVALIDO error paths."""
    not_found = consultar_estado_postulacion_laboral("EMP-9999")
    assert not_found["estado"] == "error"
    assert not_found["codigo_error"] == "EXPEDIENTE_NO_ENCONTRADO"
    assert "EMP-9999" in not_found["mensaje"]

    for malformed in ("", "   ", "1001", "EMP-12", "EMP-12345", "EMP-ABCD", "SAL-1001", "emp_1001"):
        bad = consultar_estado_postulacion_laboral(malformed)
        assert bad["estado"] == "error"
        assert bad["codigo_error"] == "FORMATO_EXPEDIENTE_INVALIDO"
        assert "EMP-XXXX" in bad["mensaje"]


def test_kaizen_pii_before_regex_and_synthetic_ref_allowlist() -> None:
    """Verifies KZ-2026-11-27-04 PII-before-regex precedence and synthetic ref allowlist."""
    pii_email = "ciudadano" + "@" + "ejemplo.invalid"
    pii_dni = "1234" + "5678A"

    for pii_val in (pii_email, pii_dni):
        res_lookup = consultar_estado_postulacion_laboral(pii_val)
        assert res_lookup["estado"] == "error"
        assert res_lookup["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_booking_pii = inscribir_curso_capacitacion("CUR-INEXISTENTE", "Virtual", referencia_ciudadano=pii_email)
    assert res_booking_pii["estado"] == "error"
    assert res_booking_pii["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_non_synth = inscribir_curso_capacitacion("CUR-WEB-01", "Virtual", referencia_ciudadano="AB1234")
    assert res_non_synth["estado"] == "error"
    assert res_non_synth["codigo_error"] == "REFERENCIA_INVALIDA"
