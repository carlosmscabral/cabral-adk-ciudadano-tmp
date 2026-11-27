"""Exhaustive deterministic unit tests for Spanish housing & cadastre tools in `app.tools`."""
from __future__ import annotations

import re

import pytest

from app.tools import (
    MAX_INPUT_LEN,
    MODALIDADES_VIVIENDA_DISPONIBLES,
    TIPOS_CERTIFICADO_DISPONIBLES,
    TIPOS_OBRA_DISPONIBLES,
    ZONAS_CATASTRALES_DISPONIBLES,
    _contiene_pii_real,
    _resolver_modalidad_vivienda,
    _resolver_tipo_certificado,
    _resolver_tipo_obra,
    _resolver_zona_catastral,
    consultar_estado_solicitud_vivienda,
    consultar_programas_vivienda,
    consultar_requisitos_permiso_obra,
    solicitar_certificado_catastral,
)


@pytest.mark.parametrize(
    ("alias", "expected_code", "expected_modalidad"),
    [
        ("Primera Vivienda Social", "primera_vivienda_social", "Primera Vivienda Social"),
        ("primera vivienda", "primera_vivienda_social", "Primera Vivienda Social"),
        ("vivienda social", "primera_vivienda_social", "Primera Vivienda Social"),
        ("Subsidio de Alquiler Joven", "subsidio_alquiler_joven", "Subsidio de Alquiler Joven"),
        ("alquiler joven", "subsidio_alquiler_joven", "Subsidio de Alquiler Joven"),
        ("subsidio alquiler", "subsidio_alquiler_joven", "Subsidio de Alquiler Joven"),
        ("Mejoramiento Habitacional", "mejoramiento_habitacional", "Mejoramiento Habitacional"),
        ("mejoramiento", "mejoramiento_habitacional", "Mejoramiento Habitacional"),
        ("Regularización Dominial", "regularizacion_dominial", "Regularización Dominial"),
        ("regularizacion", "regularizacion_dominial", "Regularización Dominial"),
        ("escrituración social", "regularizacion_dominial", "Regularización Dominial"),
    ],
)
def test_consultar_programas_vivienda_aliases(
    alias: str,
    expected_code: str,
    expected_modalidad: str,
) -> None:
    """Verifies all 4 housing programs and Spanish aliases resolve deterministically."""
    res = consultar_programas_vivienda(modalidad=alias)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["filtro_modalidad"] == expected_modalidad
    assert res["total_programas"] == 1
    programa = res["programas"][0]
    assert programa["codigo_programa"] == expected_code
    assert programa["modalidad"] == expected_modalidad
    assert programa["tope_financiamiento_o_subsidio_usd"] > 0
    assert programa["requisitos_elegibilidad"]
    assert programa["pasos_postulacion"]
    assert "domicilios reales" in res["aviso_privacidad"].lower()


def test_consultar_programas_vivienda_unfiltered_and_errors() -> None:
    """Verifies unfiltered program catalog and invalid/oversized modality errors."""
    all_progs = consultar_programas_vivienda()
    assert all_progs["estado"] == "ok"
    assert all_progs["simulado"] is True
    assert all_progs["total_programas"] == 4
    assert [p["modalidad"] for p in all_progs["programas"]] == list(
        MODALIDADES_VIVIENDA_DISPONIBLES
    )

    for bad_mod in ("Hipoteca Privada", "x" * (MAX_INPUT_LEN + 1)):
        err = consultar_programas_vivienda(bad_mod)
        assert err["estado"] == "error"
        assert err["codigo_error"] == "MODALIDAD_VIVIENDA_NO_RECONOCIDA"
        assert err["modalidades_disponibles"] == list(MODALIDADES_VIVIENDA_DISPONIBLES)


@pytest.mark.parametrize(
    ("alias", "expected_code", "expected_tipo", "expected_prof"),
    [
        ("Obra Menor", "obra_menor", "Obra Menor", False),
        ("reforma menor", "obra_menor", "Obra Menor", False),
        ("Ampliación Residencial", "ampliacion_residencial", "Ampliación Residencial", True),
        ("ampliacion", "ampliacion_residencial", "Ampliación Residencial", True),
        ("Demolición Parcial", "demolicion_parcial", "Demolición Parcial", True),
        ("demolicion", "demolicion_parcial", "Demolición Parcial", True),
        (
            "Habilitación de Obra Nueva",
            "habilitacion_obra_nueva",
            "Habilitación de Obra Nueva",
            True,
        ),
        ("obra nueva", "habilitacion_obra_nueva", "Habilitación de Obra Nueva", True),
    ],
)
def test_consultar_requisitos_permiso_obra_aliases(
    alias: str,
    expected_code: str,
    expected_tipo: str,
    expected_prof: bool,
) -> None:
    """Verifies all 4 building permit types and Spanish aliases."""
    res = consultar_requisitos_permiso_obra(alias)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["codigo_tipo_obra"] == expected_code
    assert res["tipo_obra"] == expected_tipo
    assert res["requiere_profesional_matriculado"] is expected_prof
    assert res["planos_requeridos"]
    assert res["tasa_municipal_simulada_usd"] > 0
    assert res["plazo_aprobacion_dias_habiles"] > 0
    assert res["pasos_tramite"]


@pytest.mark.parametrize(
    "bad_tipo",
    ["", "   ", "Construcción de Rascacielos", "Puente Colgante", "x" * (MAX_INPUT_LEN + 1)],
)
def test_consultar_requisitos_permiso_obra_errors(bad_tipo: str) -> None:
    """Verifies unsupported or empty building permit types return structured Spanish errors."""
    res = consultar_requisitos_permiso_obra(bad_tipo)
    assert res["estado"] == "error"
    assert res["codigo_error"] == "TIPO_OBRA_NO_RECONOCIDO"
    assert res["tipos_obra_disponibles"] == list(TIPOS_OBRA_DISPONIBLES)


def test_kaizen_rec_01_advertised_labels_round_trip_cleanly() -> None:
    """Kaizen REC-01: every advertised label in *_disponibles MUST round-trip through lookup."""
    all_progs = consultar_programas_vivienda()
    for modalidad in all_progs["modalidades_disponibles"]:
        assert _resolver_modalidad_vivienda(modalidad) is not None
        rt = consultar_programas_vivienda(modalidad)
        assert rt["estado"] == "ok", f"Round-trip failed for modalidad={modalidad!r}"
        assert rt["filtro_modalidad"] == modalidad

    err_obra = consultar_requisitos_permiso_obra("desconocida")
    for tipo_obra in err_obra["tipos_obra_disponibles"]:
        assert _resolver_tipo_obra(tipo_obra) is not None
        rt = consultar_requisitos_permiso_obra(tipo_obra)
        assert rt["estado"] == "ok", f"Round-trip failed for tipo_obra={tipo_obra!r}"
        assert rt["tipo_obra"] == tipo_obra

    err_zona = solicitar_certificado_catastral("Zona Inexistente", "Valuación Fiscal")
    err_cert = solicitar_certificado_catastral("Zona Catastral Centro", "Certificado Inexistente")
    for zona in err_zona["zonas_disponibles"]:
        assert _resolver_zona_catastral(zona) == zona
        for tipo_cert in err_cert["tipos_certificado_disponibles"]:
            assert _resolver_tipo_certificado(tipo_cert) is not None
            rt = solicitar_certificado_catastral(zona, tipo_cert, "CIUDADANO-DEMO")
            assert rt["estado"] == "confirmado", (
                f"Round-trip failed for zona={zona!r}, tipo_cert={tipo_cert!r}"
            )
            assert rt["zona_catastral"] == zona
            assert rt["tipo_certificado"] == tipo_cert


def test_kaizen_eval_01_tool_docstrings_list_canonical_values() -> None:
    """Kaizen EVAL-01: tool docstrings list exact canonical argument values while aliases still parse."""
    doc_prog = consultar_programas_vivienda.__doc__ or ""
    for canonical in MODALIDADES_VIVIENDA_DISPONIBLES:
        assert f'"{canonical}"' in doc_prog
    assert '""' in doc_prog
    assert consultar_programas_vivienda("alquiler joven") == consultar_programas_vivienda(
        "Subsidio de Alquiler Joven"
    )

    doc_obra = consultar_requisitos_permiso_obra.__doc__ or ""
    for canonical in TIPOS_OBRA_DISPONIBLES:
        assert f'"{canonical}"' in doc_obra
    assert consultar_requisitos_permiso_obra("reforma menor") == consultar_requisitos_permiso_obra(
        "Obra Menor"
    )

    doc_cert = solicitar_certificado_catastral.__doc__ or ""
    for canonical in ZONAS_CATASTRALES_DISPONIBLES:
        assert f'"{canonical}"' in doc_cert
    for canonical in TIPOS_CERTIFICADO_DISPONIBLES:
        assert f'"{canonical}"' in doc_cert
    assert solicitar_certificado_catastral("norte", "valuacion", "CIUDADANO-DEMO") == (
        solicitar_certificado_catastral(
            "Zona Catastral Norte", "Valuación Fiscal", "CIUDADANO-DEMO"
        )
    )


def test_tool_outputs_are_pure_and_immutable_across_calls() -> None:
    """Mutating returned dicts/lists must never mutate internal immutable catalogs."""
    prog1 = consultar_programas_vivienda("Subsidio de Alquiler Joven")
    prog1["programas"][0]["requisitos_elegibilidad"].append("requisito inyectado")
    prog1["modalidades_disponibles"].append("Modalidad Falsa")
    prog2 = consultar_programas_vivienda("Subsidio de Alquiler Joven")
    assert "requisito inyectado" not in prog2["programas"][0]["requisitos_elegibilidad"]
    assert "Modalidad Falsa" not in prog2["modalidades_disponibles"]

    obra1 = consultar_requisitos_permiso_obra("Obra Menor")
    obra1["planos_requeridos"].append("plano inyectado")
    obra2 = consultar_requisitos_permiso_obra("Obra Menor")
    assert "plano inyectado" not in obra2["planos_requeridos"]

    viv1 = consultar_estado_solicitud_vivienda("VIV-1004")
    viv1["documentos_pendientes"].append("documento falso")
    viv2 = consultar_estado_solicitud_vivienda("VIV-1004")
    assert "documento falso" not in viv2["documentos_pendientes"]


def test_solicitar_certificado_catastral_deterministic_code() -> None:
    """Verifies deterministic SHA-256 SOLV-20261201-XXXX code and distinctness."""
    first = solicitar_certificado_catastral(
        zona_catastral="Zona Catastral Norte",
        tipo_certificado="Valuación Fiscal",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    second = solicitar_certificado_catastral(
        zona_catastral="norte",
        tipo_certificado="valuacion",
        referencia_ciudadano="ciudadano-demo",
    )
    different_zone = solicitar_certificado_catastral(
        zona_catastral="Zona Periurbana",
        tipo_certificado="Valuación Fiscal",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    different_type = solicitar_certificado_catastral(
        zona_catastral="Zona Catastral Norte",
        tipo_certificado="Uso de Suelo",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    different_ref = solicitar_certificado_catastral(
        zona_catastral="Zona Catastral Norte",
        tipo_certificado="Valuación Fiscal",
        referencia_ciudadano="CIUDADANO-02",
    )

    assert first["estado"] == "confirmado"
    assert first["simulado"] is True
    assert first["zona_catastral"] == "Zona Catastral Norte"
    assert first["tipo_certificado"] == "Valuación Fiscal"
    assert first["referencia_ciudadano"] == "CIUDADANO-DEMO"
    assert first["fecha_referencia"] == "2026-12-01"
    assert re.match(r"^SOLV-20261201-[0-9A-F]{4}$", first["codigo_solicitud"])
    assert first["codigo_solicitud"] == second["codigo_solicitud"]
    assert first["codigo_solicitud"] != different_zone["codigo_solicitud"]
    assert first["codigo_solicitud"] != different_type["codigo_solicitud"]
    assert first["codigo_solicitud"] != different_ref["codigo_solicitud"]


def test_solicitar_certificado_catastral_validation_errors() -> None:
    """Verifies validation error codes on solicitar_certificado_catastral."""
    res_zona = solicitar_certificado_catastral("Zona Este", "Valuación Fiscal")
    assert res_zona["codigo_error"] == "ZONA_CATASTRAL_NO_VALIDA"
    assert res_zona["zonas_disponibles"] == list(ZONAS_CATASTRALES_DISPONIBLES)

    res_tipo = solicitar_certificado_catastral("Zona Catastral Centro", "Dominio Real")
    assert res_tipo["codigo_error"] == "TIPO_CERTIFICADO_NO_VALIDO"
    assert res_tipo["tipos_certificado_disponibles"] == list(TIPOS_CERTIFICADO_DISPONIBLES)

    res_empty_ref = solicitar_certificado_catastral(
        "Zona Catastral Centro", "Valuación Fiscal", "   "
    )
    assert res_empty_ref["codigo_error"] == "REFERENCIA_INVALIDA"

    res_long_ref = solicitar_certificado_catastral(
        "Zona Catastral Centro",
        "Valuación Fiscal",
        "CIUDADANO-" + ("X" * 35),
    )
    assert res_long_ref["codigo_error"] == "REFERENCIA_INVALIDA"


def test_solicitar_certificado_catastral_rejects_real_addresses_deeds_and_pii() -> None:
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
        " ".join(["Calle", "Rivadavia", "1450"]),
        " ".join(["Avenida", "San", "Martin", "2340"]),
        " ".join(["Escritura", "45891"]),
        " ".join(["Partida", "98210"]),
        " ".join(["Hipoteca", "77412"]),
    ]
    for candidate in dynamic_pii_inputs:
        res_ref = solicitar_certificado_catastral(
            zona_catastral="Zona Catastral Centro",
            tipo_certificado="Valuación Fiscal",
            referencia_ciudadano=candidate,
        )
        assert res_ref["estado"] == "error", f"Expected PII rejection in ref len={len(candidate)}"
        assert res_ref["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    # Real street address or deed passed directly in zona_catastral must also be rejected as PII.
    for addr_candidate in (
        " ".join(["Calle", "Belgrano", "820"]),
        " ".join(["Av.", "Libertador", "3210"]),
        " ".join(["Escritura", "9012"]),
    ):
        res_zone = solicitar_certificado_catastral(
            zona_catastral=addr_candidate,
            tipo_certificado="Valuación Fiscal",
            referencia_ciudadano="CIUDADANO-DEMO",
        )
        assert res_zone["estado"] == "error"
        assert res_zone["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"


def test_kaizen_sec_w2_01_01_pii_helper_bounds_internal_slice() -> None:
    """Kaizen SEC-W2-01-01: _contiene_pii_real bounds scanning internally at 512 chars."""
    # Benign oversized string must return False quickly without catastrophic backtracking.
    assert _contiene_pii_real("a" * 10000) is False
    # PII placed strictly beyond the 512-char internal bound is outside the slice window.
    trailing_email = ("x" * 600) + ("demo" + "@" + "ejemplo.invalid")
    assert _contiene_pii_real(trailing_email) is False
    # PII inside the first 512 chars is detected immediately.
    leading_email = ("demo" + "@" + "ejemplo.invalid") + ("x" * 600)
    assert _contiene_pii_real(leading_email) is True


@pytest.mark.parametrize(
    ("raw_id", "canonical_id", "expected_status", "expected_pending"),
    [
        ("VIV-1001", "VIV-1001", "Evaluación técnica en curso", 0),
        (" viv-1002 ", "VIV-1002", "Preaprobado — Pendiente visita técnica", 0),
        ("VIV-1003", "VIV-1003", "Certificado catastral listo para descarga", 0),
        ("viv-1004", "VIV-1004", "Observado — Falta plano firmado", 1),
    ],
)
def test_consultar_estado_solicitud_vivienda_synthetic_registry(
    raw_id: str,
    canonical_id: str,
    expected_status: str,
    expected_pending: int,
) -> None:
    """Verifies all 4 synthetic VIV-XXXX dossiers and case/whitespace normalization."""
    res = consultar_estado_solicitud_vivienda(raw_id)
    assert res["estado"] == "ok"
    assert res["id_solicitud"] == canonical_id
    assert res["estado_solicitud"] == expected_status
    assert res["zona_catastral"] in ZONAS_CATASTRALES_DISPONIBLES
    assert res["fecha_ingreso"]
    assert res["fecha_estimada_resolucion"]
    assert len(res["documentos_pendientes"]) == expected_pending
    assert res["simulado"] is True
    assert isinstance(res["siguiente_paso"], str) and len(res["siguiente_paso"]) >= 20


def test_consultar_estado_solicitud_vivienda_errors() -> None:
    """Verifies SOLICITUD_NO_ENCONTRADA and FORMATO_SOLICITUD_INVALIDO error paths."""
    not_found = consultar_estado_solicitud_vivienda("VIV-9999")
    assert not_found["estado"] == "error"
    assert not_found["codigo_error"] == "SOLICITUD_NO_ENCONTRADA"
    assert "VIV-9999" in not_found["mensaje"]

    for malformed in ("", "   ", "1001", "VIV-12", "VIV-12345", "VIV-ABCD", "SAL-1001", "viv_1001"):
        bad = consultar_estado_solicitud_vivienda(malformed)
        assert bad["estado"] == "error"
        assert bad["codigo_error"] == "FORMATO_SOLICITUD_INVALIDO"
        assert "VIV-XXXX" in bad["mensaje"]


def test_kaizen_pii_before_regex_and_synthetic_ref_allowlist() -> None:
    """Verifies KZ-2026-11-27-04 PII-before-regex precedence and synthetic ref allowlist."""
    pii_email = "ciudadano" + "@" + "ejemplo.invalid"
    pii_dni = "1234" + "5678A"

    for pii_val in (pii_email, pii_dni):
        res_lookup = consultar_estado_solicitud_vivienda(pii_val)
        assert res_lookup["estado"] == "error"
        assert res_lookup["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_booking_pii = solicitar_certificado_catastral("ZonaInvalida", "Valuación Fiscal", referencia_ciudadano=pii_email)
    assert res_booking_pii["estado"] == "error"
    assert res_booking_pii["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_non_synth = solicitar_certificado_catastral("Zona Catastral Centro", "Valuación Fiscal", referencia_ciudadano="AB1234")
    assert res_non_synth["estado"] == "error"
    assert res_non_synth["codigo_error"] == "REFERENCIA_INVALIDA"
