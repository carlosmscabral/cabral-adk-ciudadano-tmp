"""Exhaustive deterministic unit tests for Spanish consumer-protection tools in `app.tools`."""
from __future__ import annotations

import re

import pytest

from app.tools import (
    CATEGORIAS_CONSUMIDOR_DISPONIBLES,
    MAX_INPUT_LEN,
    TIPOS_CONFLICTO_DISPONIBLES,
    _PII_SCAN_MAX_CHARS,
    _contiene_pii_real,
    consultar_derechos_consumidor,
    consultar_estado_reclamo,
    consultar_requisitos_mediacion,
    registrar_reclamo_consumidor,
)


@pytest.mark.parametrize(
    ("alias", "expected_code", "expected_name"),
    [
        ("Garantía Legal y Reparaciones", "garantia_legal_reparaciones", "Garantía Legal y Reparaciones"),
        ("garantia legal", "garantia_legal_reparaciones", "Garantía Legal y Reparaciones"),
        ("reparaciones", "garantia_legal_reparaciones", "Garantía Legal y Reparaciones"),
        ("Facturación Indebida y Servicios", "facturacion_indebida_servicios", "Facturación Indebida y Servicios"),
        ("facturacion indebida", "facturacion_indebida_servicios", "Facturación Indebida y Servicios"),
        ("cobro indebido", "facturacion_indebida_servicios", "Facturación Indebida y Servicios"),
        ("Telecomunicaciones e Internet", "telecomunicaciones_internet", "Telecomunicaciones e Internet"),
        ("telecomunicaciones", "telecomunicaciones_internet", "Telecomunicaciones e Internet"),
        ("internet", "telecomunicaciones_internet", "Telecomunicaciones e Internet"),
        ("Comercio Electrónico y Retracto", "comercio_electronico_retracto", "Comercio Electrónico y Retracto"),
        ("comercio electronico", "comercio_electronico_retracto", "Comercio Electrónico y Retracto"),
        ("retracto", "comercio_electronico_retracto", "Comercio Electrónico y Retracto"),
        ("compra online", "comercio_electronico_retracto", "Comercio Electrónico y Retracto"),
    ],
)
def test_consultar_derechos_consumidor_aliases(
    alias: str,
    expected_code: str,
    expected_name: str,
) -> None:
    """Verifies all 4 consumer-rights categories and Spanish aliases resolve cleanly."""
    res = consultar_derechos_consumidor(alias)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["filtro_categoria"] == expected_name
    assert res["total_categorias"] == 1
    item = res["categorias"][0]
    assert item["codigo_categoria"] == expected_code
    assert item["categoria"] == expected_name
    assert item["plazo_legal_simulado"]
    assert item["derecho_retracto"]
    assert item["alcance_derechos"]
    assert item["evidencia_recomendada"]
    assert item["canales_reclamo"]
    assert res["categorias_disponibles"] == list(CATEGORIAS_CONSUMIDOR_DISPONIBLES)
    assert "representación judicial vinculante" in res["aviso_alcance"].lower()


def test_consultar_derechos_consumidor_unfiltered_and_errors() -> None:
    """Verifies unfiltered consumer-rights catalog and invalid category errors."""
    all_cats = consultar_derechos_consumidor()
    assert all_cats["estado"] == "ok"
    assert all_cats["simulado"] is True
    assert all_cats["filtro_categoria"] == ""
    assert all_cats["total_categorias"] == 4
    assert [c["categoria"] for c in all_cats["categorias"]] == list(
        CATEGORIAS_CONSUMIDOR_DISPONIBLES
    )

    for bad_cat in ("Alquileres entre Particulares", "Litigio Laboral", "a" * (MAX_INPUT_LEN + 1)):
        err = consultar_derechos_consumidor(bad_cat)
        assert err["estado"] == "error"
        assert err["codigo_error"] == "CATEGORIA_CONSUMIDOR_NO_RECONOCIDA"
        assert err["categorias_disponibles"] == list(CATEGORIAS_CONSUMIDOR_DISPONIBLES)


@pytest.mark.parametrize(
    ("alias", "expected_code", "expected_name"),
    [
        ("Garantía Legal y Reparaciones", "garantia_legal_reparaciones", "Garantía Legal y Reparaciones"),
        ("garantia", "garantia_legal_reparaciones", "Garantía Legal y Reparaciones"),
        ("Facturación Indebida y Servicios", "facturacion_indebida_servicios", "Facturación Indebida y Servicios"),
        ("facturacion", "facturacion_indebida_servicios", "Facturación Indebida y Servicios"),
        ("Telecomunicaciones e Internet", "telecomunicaciones_internet", "Telecomunicaciones e Internet"),
        ("internet", "telecomunicaciones_internet", "Telecomunicaciones e Internet"),
        ("Comercio Electrónico y Retracto", "comercio_electronico_retracto", "Comercio Electrónico y Retracto"),
        ("ecommerce", "comercio_electronico_retracto", "Comercio Electrónico y Retracto"),
    ],
)
def test_consultar_requisitos_mediacion_aliases(
    alias: str,
    expected_code: str,
    expected_name: str,
) -> None:
    """Verifies mediation prerequisites, free status, steps, and timelines across all conflict types."""
    res = consultar_requisitos_mediacion(alias)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["codigo_conflicto"] == expected_code
    assert res["tipo_conflicto"] == expected_name
    assert res["mediacion_gratuita"] is True
    assert res["patrocinio_letrado_obligatorio"] is False
    assert "gratuito" in res["costo_ciudadano"].lower()
    assert len(res["pasos_conciliacion"]) >= 4
    assert res["plazo_estimado_notificacion_dias_habiles"] > 0
    assert res["plazo_estimado_audiencia_dias_habiles"] > 0
    assert res["plazo_estimado_resolucion"]
    assert res["documentacion_sin_pii_sugerida"]
    assert res["tipos_conflicto_disponibles"] == list(TIPOS_CONFLICTO_DISPONIBLES)
    assert "representación judicial vinculante" in res["aviso_alcance"].lower()


@pytest.mark.parametrize(
    "bad_conflict",
    ["Juicio Penal", "Conflicto Vecinal", "", "   ", "x" * (MAX_INPUT_LEN + 1)],
)
def test_consultar_requisitos_mediacion_errors(bad_conflict: str) -> None:
    """Verifies unsupported or oversized conflict types return structured Spanish errors."""
    res = consultar_requisitos_mediacion(bad_conflict)
    assert res["estado"] == "error"
    assert res["codigo_error"] == "TIPO_CONFLICTO_NO_RECONOCIDO"
    assert res["tipos_conflicto_disponibles"] == list(TIPOS_CONFLICTO_DISPONIBLES)


def test_rec_01_advertised_labels_round_trip_cleanly() -> None:
    """Kaizen REC-01: every advertised label in *_disponibles must round-trip cleanly."""
    all_cats = consultar_derechos_consumidor()
    for advertised_category in all_cats["categorias_disponibles"]:
        res_cat = consultar_derechos_consumidor(advertised_category)
        assert res_cat["estado"] == "ok", f"Category failed round-trip: {advertised_category!r}"
        assert res_cat["filtro_categoria"] == advertised_category

        res_reg = registrar_reclamo_consumidor(
            categoria=advertised_category,
            rubro_comercio="Comercio Demostrativo",
            resumen_sintetico="Incumplimiento simulado de condiciones informadas al consumidor",
            referencia_ciudadano="CIUDADANO-DEMO",
        )
        assert res_reg["estado"] == "registrado"
        assert res_reg["categoria"] == advertised_category

    med_sample = consultar_requisitos_mediacion(all_cats["categorias_disponibles"][0])
    for advertised_conflict in med_sample["tipos_conflicto_disponibles"]:
        res_med = consultar_requisitos_mediacion(advertised_conflict)
        assert res_med["estado"] == "ok", f"Conflict type failed round-trip: {advertised_conflict!r}"
        assert res_med["tipo_conflicto"] == advertised_conflict


def test_tool_outputs_are_pure_and_immutable_across_calls() -> None:
    """Mutating returned dicts/lists must never mutate internal immutable catalogs."""
    der1 = consultar_derechos_consumidor("Comercio Electrónico y Retracto")
    der1["categorias"][0]["evidencia_recomendada"].append("evidencia inyectada")
    der1["categorias_disponibles"].append("Categoría Falsa")

    der2 = consultar_derechos_consumidor("Comercio Electrónico y Retracto")
    assert "evidencia inyectada" not in der2["categorias"][0]["evidencia_recomendada"]
    assert "Categoría Falsa" not in der2["categorias_disponibles"]

    med1 = consultar_requisitos_mediacion("Telecomunicaciones e Internet")
    med1["pasos_conciliacion"].append("Paso falso")

    med2 = consultar_requisitos_mediacion("Telecomunicaciones e Internet")
    assert "Paso falso" not in med2["pasos_conciliacion"]


def test_registrar_reclamo_consumidor_deterministic_code() -> None:
    """Verifies deterministic SHA-256 REC-20261201-XXXX code and distinctness."""
    first = registrar_reclamo_consumidor(
        categoria="Garantía Legal y Reparaciones",
        rubro_comercio="Tienda de Electrodomésticos",
        resumen_sintetico="Falla técnica en artefacto nuevo dentro del plazo de garantía",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    second = registrar_reclamo_consumidor(
        categoria="garantia legal",
        rubro_comercio="  tienda de electrodomesticos ",
        resumen_sintetico="Falla tecnica en artefacto nuevo dentro del plazo de garantia",
        referencia_ciudadano="ciudadano-demo",
    )
    different_rubro = registrar_reclamo_consumidor(
        categoria="Garantía Legal y Reparaciones",
        rubro_comercio="Comercio de Informática",
        resumen_sintetico="Falla técnica en artefacto nuevo dentro del plazo de garantía",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    different_ref = registrar_reclamo_consumidor(
        categoria="Garantía Legal y Reparaciones",
        rubro_comercio="Tienda de Electrodomésticos",
        resumen_sintetico="Falla técnica en artefacto nuevo dentro del plazo de garantía",
        referencia_ciudadano="CIUDADANO-02",
    )

    assert first["estado"] == "registrado"
    assert first["simulado"] is True
    assert first["categoria"] == "Garantía Legal y Reparaciones"
    assert first["rubro_comercio"] == "Tienda de Electrodomésticos"
    assert first["referencia_ciudadano"] == "CIUDADANO-DEMO"
    assert first["fecha_registro"] == "2026-12-01"
    assert first["mediacion_gratuita"] is True
    assert first["ventana_estimada_audiencia"]
    assert re.match(r"^REC-20261201-[0-9A-F]{4}$", first["codigo_reclamo"])
    assert first["codigo_reclamo"] == second["codigo_reclamo"]
    assert first["codigo_reclamo"] != different_rubro["codigo_reclamo"]
    assert first["codigo_reclamo"] != different_ref["codigo_reclamo"]


def test_registrar_reclamo_consumidor_validation_errors() -> None:
    """Verifies category, merchant sector, synthetic summary, and citizen reference errors."""
    res_cat = registrar_reclamo_consumidor(
        "Alquileres",
        "Tienda de Electrodomésticos",
        "Producto entregado con falla dentro del plazo legal",
    )
    assert res_cat["codigo_error"] == "CATEGORIA_CONSUMIDOR_NO_RECONOCIDA"

    for bad_rubro in ("", "   ", "ab", "R" * (MAX_INPUT_LEN + 1)):
        res_rubro = registrar_reclamo_consumidor(
            "Garantía Legal y Reparaciones",
            bad_rubro,
            "Producto entregado con falla dentro del plazo legal",
        )
        assert res_rubro["codigo_error"] == "RUBRO_COMERCIO_INVALIDO"

    for bad_resumen in ("", "   ", "corto", "S" * (MAX_INPUT_LEN + 1)):
        res_resumen = registrar_reclamo_consumidor(
            "Garantía Legal y Reparaciones",
            "Tienda de Electrodomésticos",
            bad_resumen,
        )
        assert res_resumen["codigo_error"] == "RESUMEN_RECLAMO_INVALIDO"

    res_empty_ref = registrar_reclamo_consumidor(
        "Garantía Legal y Reparaciones",
        "Tienda de Electrodomésticos",
        "Producto entregado con falla dentro del plazo legal",
        "   ",
    )
    assert res_empty_ref["codigo_error"] == "REFERENCIA_INVALIDA"

    res_long_ref = registrar_reclamo_consumidor(
        "Garantía Legal y Reparaciones",
        "Tienda de Electrodomésticos",
        "Producto entregado con falla dentro del plazo legal",
        "CIUDADANO-" + ("X" * 35),
    )
    assert res_long_ref["codigo_error"] == "REFERENCIA_INVALIDA"


def test_registrar_reclamo_consumidor_rejects_pii_cards_and_invoices_across_all_inputs() -> None:
    """Verifies active Zero-PII, credit-card, and real-invoice guard across ALL string inputs."""
    # Construct negative test payloads dynamically so zero raw PII literals appear in source files.
    dynamic_pii_inputs = [
        "ciudadano" + "@" + "ejemplo.invalid",
        ".".join(["123", "456", "789"]) + "-00",
        "1234" + "5678A",
        "X" + "1234" + "567B",
        "-".join(["4532", "1111", "2222", "3333"]),
        "".join(["555", "123", "456", "78"]),
        "Factura " + "Nro " + "987654",
        "Comprobante " + "B-" + "45678",
        "Bearer " + ("tok" * 6),
        "AI" + "za" + ("AbCdEfGhIj1234567890"),
    ]
    for candidate in dynamic_pii_inputs:
        res_cat = registrar_reclamo_consumidor(
            categoria=candidate,
            rubro_comercio="Tienda de Electrodomésticos",
            resumen_sintetico="Falla de fábrica dentro del plazo legal de garantía",
            referencia_ciudadano="CIUDADANO-DEMO",
        )
        assert res_cat["estado"] == "error"
        assert res_cat["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

        res_rubro = registrar_reclamo_consumidor(
            categoria="Garantía Legal y Reparaciones",
            rubro_comercio="Comercio " + candidate,
            resumen_sintetico="Falla de fábrica dentro del plazo legal de garantía",
            referencia_ciudadano="CIUDADANO-DEMO",
        )
        assert res_rubro["estado"] == "error"
        assert res_rubro["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

        res_resumen = registrar_reclamo_consumidor(
            categoria="Garantía Legal y Reparaciones",
            rubro_comercio="Tienda de Electrodomésticos",
            resumen_sintetico="Cargo no reconocido " + candidate,
            referencia_ciudadano="CIUDADANO-DEMO",
        )
        assert res_resumen["estado"] == "error"
        assert res_resumen["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

        res_ref = registrar_reclamo_consumidor(
            categoria="Garantía Legal y Reparaciones",
            rubro_comercio="Tienda de Electrodomésticos",
            resumen_sintetico="Falla de fábrica dentro del plazo legal de garantía",
            referencia_ciudadano=candidate,
        )
        assert res_ref["estado"] == "error"
        assert res_ref["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"


def test_sec_w2_01_01_pii_scanner_bounds_slice_internally() -> None:
    """Kaizen SEC-W2-01-01: _contiene_pii_real bounds input internally to 512 chars."""
    assert _PII_SCAN_MAX_CHARS == 512
    tail_email = "ciudadano" + "@" + "ejemplo.invalid"
    tail_card = "-".join(["4532", "1111", "2222", "3333"])
    # Pattern placed strictly beyond the internal 512-char ReDoS guard slice is ignored.
    assert _contiene_pii_real(("a" * _PII_SCAN_MAX_CHARS) + " " + tail_email) is False
    assert _contiene_pii_real(("a" * 10) + " " + tail_email) is True
    assert _contiene_pii_real(("a" * _PII_SCAN_MAX_CHARS) + " " + tail_card) is False
    assert _contiene_pii_real(("a" * 10) + " " + tail_card) is True


@pytest.mark.parametrize(
    ("raw_id", "canonical_id", "expected_cat", "expected_status"),
    [
        ("CON-1001", "CON-1001", "Garantía Legal y Reparaciones", "Notificado al proveedor"),
        (
            " con-1002 ",
            "CON-1002",
            "Comercio Electrónico y Retracto",
            "Audiencia de conciliación programada",
        ),
        ("CON-1003", "CON-1003", "Telecomunicaciones e Internet", "Acuerdo homologado"),
        (
            "con-1004",
            "CON-1004",
            "Facturación Indebida y Servicios",
            "Requiere comprobante de compra",
        ),
    ],
)
def test_consultar_estado_reclamo_synthetic_registry(
    raw_id: str,
    canonical_id: str,
    expected_cat: str,
    expected_status: str,
) -> None:
    """Verifies all 4 synthetic CON-XXXX cases and case/whitespace normalization."""
    res = consultar_estado_reclamo(raw_id)
    assert res["estado"] == "ok"
    assert res["id_reclamo"] == canonical_id
    assert res["categoria"] == expected_cat
    assert res["estado_reclamo"] == expected_status
    assert res["rubro_comercio"]
    assert res["fecha_apertura"]
    assert res["proxima_instancia"]
    assert res["simulado"] is True
    assert isinstance(res["siguiente_paso"], str) and len(res["siguiente_paso"]) >= 20
    assert "representación judicial vinculante" in res["aviso_alcance"].lower()


def test_consultar_estado_reclamo_errors() -> None:
    """Verifies RECLAMO_NO_ENCONTRADO and FORMATO_RECLAMO_INVALIDO error paths."""
    not_found = consultar_estado_reclamo("CON-9999")
    assert not_found["estado"] == "error"
    assert not_found["codigo_error"] == "RECLAMO_NO_ENCONTRADO"
    assert "CON-9999" in not_found["mensaje"]

    for malformed in ("", "   ", "1001", "CON-12", "CON-12345", "CON-ABCD", "URB-1001", "con_1001"):
        bad = consultar_estado_reclamo(malformed)
        assert bad["estado"] == "error"
        assert bad["codigo_error"] == "FORMATO_RECLAMO_INVALIDO"
        assert "CON-XXXX" in bad["mensaje"]


def test_kaizen_pii_before_regex_and_synthetic_ref_allowlist() -> None:
    """Verifies KZ-2026-11-27-04 PII-before-regex precedence and synthetic ref allowlist."""
    pii_email = "ciudadano" + "@" + "ejemplo.invalid"
    pii_dni = "1234" + "5678A"

    for pii_val in (pii_email, pii_dni):
        res_lookup = consultar_estado_reclamo(pii_val)
        assert res_lookup["estado"] == "error"
        assert res_lookup["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_booking_pii = registrar_reclamo_consumidor("invalida", "rubro", "resumen corto", referencia_ciudadano=pii_email)
    assert res_booking_pii["estado"] == "error"
    assert res_booking_pii["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_non_synth = registrar_reclamo_consumidor("Garantía Legal y Reparaciones", "Electrodomésticos", "Producto con falla en garantía legal vigente", referencia_ciudadano="AB1234")
    assert res_non_synth["estado"] == "error"
    assert res_non_synth["codigo_error"] == "REFERENCIA_INVALIDA"
