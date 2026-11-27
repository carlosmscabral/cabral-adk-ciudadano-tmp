"""Exhaustive deterministic unit tests for Spanish urban-services tools in `app.tools`."""
from __future__ import annotations

import re

import pytest

from app.tools import (
    CATEGORIAS_INCIDENCIA_DISPONIBLES,
    MAX_INPUT_LEN,
    SECTORES_DISPONIBLES,
    _PII_SCAN_MAX_CHARS,
    _contiene_domicilio_personal,
    _contiene_pii_real,
    consultar_calendario_recoleccion_residuos,
    consultar_estado_incidencia_urbana,
    consultar_tipos_incidencia_urbana,
    registrar_incidencia_urbana,
)


@pytest.mark.parametrize(
    ("alias", "expected_sector"),
    [
        ("Sector Centro", "Sector Centro"),
        ("centro", "Sector Centro"),
        ("Zona Centro", "Sector Centro"),
        ("Sector Norte", "Sector Norte"),
        ("norte", "Sector Norte"),
        ("Sector Sur", "Sector Sur"),
        ("sur", "Sector Sur"),
        ("Sector Este", "Sector Este"),
        ("este", "Sector Este"),
        ("Sector Oeste", "Sector Oeste"),
        ("oeste", "Sector Oeste"),
    ],
)
def test_consultar_calendario_recoleccion_residuos_aliases(
    alias: str,
    expected_sector: str,
) -> None:
    """Verifies all 5 synthetic sectors and Spanish aliases resolve deterministically."""
    res = consultar_calendario_recoleccion_residuos(alias)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["sector"] == expected_sector
    assert res["residuos_domiciliarios"]["dias"]
    assert res["residuos_domiciliarios"]["horario"]
    assert res["reciclables"]["dias"]
    assert res["reciclables"]["materiales"]
    assert res["voluminosos_y_poda"]["dias"]
    assert res["punto_verde_referencia"]
    assert res["recomendaciones"]
    assert res["sectores_disponibles"] == list(SECTORES_DISPONIBLES)
    assert "911" in res["aviso_emergencias"]


@pytest.mark.parametrize(
    "bad_sector",
    ["Sector Industrial", "Barrio Privado", "", "   ", "x" * (MAX_INPUT_LEN + 1)],
)
def test_consultar_calendario_recoleccion_residuos_errors(bad_sector: str) -> None:
    """Verifies unknown or oversized sectors return structured Spanish errors."""
    res = consultar_calendario_recoleccion_residuos(bad_sector)
    assert res["estado"] == "error"
    assert res["codigo_error"] == "SECTOR_NO_VALIDO"
    assert res["sectores_disponibles"] == list(SECTORES_DISPONIBLES)


@pytest.mark.parametrize(
    ("alias", "expected_code", "expected_name"),
    [
        ("Alumbrado Público", "alumbrado_publico", "Alumbrado Público"),
        ("alumbrado", "alumbrado_publico", "Alumbrado Público"),
        ("luminaria", "alumbrado_publico", "Alumbrado Público"),
        ("Bacheo y Calzada", "bacheo_calzada", "Bacheo y Calzada"),
        ("baches", "bacheo_calzada", "Bacheo y Calzada"),
        ("pavimento", "bacheo_calzada", "Bacheo y Calzada"),
        ("Poda y Arbolado", "poda_arbolado", "Poda y Arbolado"),
        ("poda", "poda_arbolado", "Poda y Arbolado"),
        ("arbolado", "poda_arbolado", "Poda y Arbolado"),
        ("Desagües y Alcantarillado", "desagues_alcantarillado", "Desagües y Alcantarillado"),
        ("desagues", "desagues_alcantarillado", "Desagües y Alcantarillado"),
        ("boca de tormenta", "desagues_alcantarillado", "Desagües y Alcantarillado"),
        ("Limpieza y Contenedores", "limpieza_contenedores", "Limpieza y Contenedores"),
        ("contenedores", "limpieza_contenedores", "Limpieza y Contenedores"),
        ("higiene urbana", "limpieza_contenedores", "Limpieza y Contenedores"),
    ],
)
def test_consultar_tipos_incidencia_urbana_aliases(
    alias: str,
    expected_code: str,
    expected_name: str,
) -> None:
    """Verifies all 5 311 urban incident categories and Spanish aliases resolve cleanly."""
    res = consultar_tipos_incidencia_urbana(alias)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["filtro_categoria"] == expected_name
    assert res["total_categorias"] == 1
    item = res["categorias"][0]
    assert item["codigo_categoria"] == expected_code
    assert item["categoria"] == expected_name
    assert item["plazo_sla_horas"] > 0
    assert item["prioridad"] in ("Alta", "Media", "Normal")
    assert item["ejemplos_reportables"]
    assert item["requisitos_ubicacion_sin_pii"]
    assert "911" in res["aviso_emergencias"]


def test_consultar_tipos_incidencia_urbana_unfiltered_and_errors() -> None:
    """Verifies unfiltered 311 catalog and invalid category errors."""
    all_cats = consultar_tipos_incidencia_urbana()
    assert all_cats["estado"] == "ok"
    assert all_cats["simulado"] is True
    assert all_cats["filtro_categoria"] == ""
    assert all_cats["total_categorias"] == 5
    assert [c["categoria"] for c in all_cats["categorias"]] == list(
        CATEGORIAS_INCIDENCIA_DISPONIBLES
    )

    for bad_cat in ("Seguridad Vial Privada", "Bomberos", "a" * (MAX_INPUT_LEN + 1)):
        err = consultar_tipos_incidencia_urbana(bad_cat)
        assert err["estado"] == "error"
        assert err["codigo_error"] == "CATEGORIA_INCIDENCIA_NO_RECONOCIDA"
        assert err["categorias_disponibles"] == list(CATEGORIAS_INCIDENCIA_DISPONIBLES)


def test_rec_01_advertised_labels_round_trip_cleanly() -> None:
    """Kaizen REC-01: every advertised label in *_disponibles must round-trip cleanly."""
    all_cats = consultar_tipos_incidencia_urbana()
    for advertised_sector in all_cats["sectores_disponibles"]:
        res_sector = consultar_calendario_recoleccion_residuos(advertised_sector)
        assert res_sector["estado"] == "ok", f"Sector failed round-trip: {advertised_sector!r}"
        assert res_sector["sector"] == advertised_sector

    for advertised_category in all_cats["categorias_disponibles"]:
        res_cat = consultar_tipos_incidencia_urbana(advertised_category)
        assert res_cat["estado"] == "ok", f"Category failed round-trip: {advertised_category!r}"
        assert res_cat["filtro_categoria"] == advertised_category

        res_reg = registrar_incidencia_urbana(
            categoria=advertised_category,
            sector=all_cats["sectores_disponibles"][0],
            referencia_ubicacion="Esquina Plaza Central",
            referencia_ciudadano="CIUDADANO-DEMO",
        )
        assert res_reg["estado"] == "registrado"
        assert res_reg["categoria"] == advertised_category


def test_tool_outputs_are_pure_and_immutable_across_calls() -> None:
    """Mutating returned dicts/lists must never mutate internal immutable catalogs."""
    cal1 = consultar_calendario_recoleccion_residuos("Sector Norte")
    cal1["residuos_domiciliarios"]["dias"].append("Domingo Falso")
    cal1["recomendaciones"].append("nota inyectada")

    cal2 = consultar_calendario_recoleccion_residuos("Sector Norte")
    assert "Domingo Falso" not in cal2["residuos_domiciliarios"]["dias"]
    assert "nota inyectada" not in cal2["recomendaciones"]

    cat1 = consultar_tipos_incidencia_urbana("Alumbrado Público")
    cat1["categorias"][0]["ejemplos_reportables"].append("ejemplo falso")

    cat2 = consultar_tipos_incidencia_urbana("Alumbrado Público")
    assert "ejemplo falso" not in cat2["categorias"][0]["ejemplos_reportables"]


def test_registrar_incidencia_urbana_deterministic_code() -> None:
    """Verifies deterministic SHA-256 INC-20261201-XXXX code and distinctness."""
    first = registrar_incidencia_urbana(
        categoria="Alumbrado Público",
        sector="Sector Centro",
        referencia_ubicacion="Esquina Plaza Central",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    second = registrar_incidencia_urbana(
        categoria="alumbrado",
        sector="centro",
        referencia_ubicacion="  esquina plaza central ",
        referencia_ciudadano="ciudadano-demo",
    )
    different_location = registrar_incidencia_urbana(
        categoria="Alumbrado Público",
        sector="Sector Centro",
        referencia_ubicacion="Intersección Avenida Central y Paseo del Parque",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    different_ref = registrar_incidencia_urbana(
        categoria="Alumbrado Público",
        sector="Sector Centro",
        referencia_ubicacion="Esquina Plaza Central",
        referencia_ciudadano="CIUDADANO-02",
    )

    assert first["estado"] == "registrado"
    assert first["simulado"] is True
    assert first["categoria"] == "Alumbrado Público"
    assert first["sector"] == "Sector Centro"
    assert first["referencia_ubicacion"] == "Esquina Plaza Central"
    assert first["referencia_ciudadano"] == "CIUDADANO-DEMO"
    assert first["fecha_registro"] == "2026-12-01"
    assert first["plazo_sla_horas"] == 48
    assert re.match(r"^INC-20261201-[0-9A-F]{4}$", first["codigo_incidencia"])
    assert first["codigo_incidencia"] == second["codigo_incidencia"]
    assert first["codigo_incidencia"] != different_location["codigo_incidencia"]
    assert first["codigo_incidencia"] != different_ref["codigo_incidencia"]


def test_registrar_incidencia_urbana_validation_errors() -> None:
    """Verifies category, sector, location, and citizen reference validation errors."""
    res_cat = registrar_incidencia_urbana("Incendio", "Sector Centro", "Esquina Plaza Central")
    assert res_cat["codigo_error"] == "CATEGORIA_INCIDENCIA_NO_RECONOCIDA"

    res_sec = registrar_incidencia_urbana(
        "Alumbrado Público", "Sector Industrial", "Esquina Plaza Central"
    )
    assert res_sec["codigo_error"] == "SECTOR_NO_VALIDO"

    for bad_loc in ("", "   ", "ab", "A" * (MAX_INPUT_LEN + 1)):
        res_loc = registrar_incidencia_urbana("Alumbrado Público", "Sector Centro", bad_loc)
        assert res_loc["codigo_error"] == "UBICACION_INVALIDA"

    res_empty_ref = registrar_incidencia_urbana(
        "Alumbrado Público", "Sector Centro", "Esquina Plaza Central", "   "
    )
    assert res_empty_ref["codigo_error"] == "REFERENCIA_INVALIDA"

    res_long_ref = registrar_incidencia_urbana(
        "Alumbrado Público",
        "Sector Centro",
        "Esquina Plaza Central",
        "CIUDADANO-" + ("X" * 35),
    )
    assert res_long_ref["codigo_error"] == "REFERENCIA_INVALIDA"


def test_registrar_incidencia_urbana_rejects_real_pii_and_residential_addresses() -> None:
    """Verifies active Zero-PII & residential-address guard using dynamically built payloads."""
    # Construct negative test payloads dynamically so zero raw PII literals appear in source files.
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
        res_ref = registrar_incidencia_urbana(
            categoria="Alumbrado Público",
            sector="Sector Centro",
            referencia_ubicacion="Esquina Plaza Central",
            referencia_ciudadano=candidate,
        )
        assert res_ref["estado"] == "error"
        assert res_ref["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

        res_loc = registrar_incidencia_urbana(
            categoria="Alumbrado Público",
            sector="Sector Centro",
            referencia_ubicacion="Esquina " + candidate,
            referencia_ciudadano="CIUDADANO-DEMO",
        )
        assert res_loc["estado"] == "error"
        assert res_loc["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    dynamic_residential_inputs = [
        "Calle " + "Falsa " + "14" + "50",
        "Avenida " + "Central " + "23" + "00 " + "Depto " + "4B",
        "Casa " + "N° " + "128",
        "Edificio Norte " + "Piso " + "3",
    ]
    for addr in dynamic_residential_inputs:
        res_addr = registrar_incidencia_urbana(
            categoria="Bacheo y Calzada",
            sector="Sector Norte",
            referencia_ubicacion=addr,
            referencia_ciudadano="CIUDADANO-DEMO",
        )
        assert res_addr["estado"] == "error", f"Expected residential PII rejection for len={len(addr)}"
        assert res_addr["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"


def test_sec_w2_01_01_pii_scanners_bound_slice_internally() -> None:
    """Kaizen SEC-W2-01-01: _contiene_pii_real and _contiene_domicilio_personal bound to 512 chars."""
    assert _PII_SCAN_MAX_CHARS == 512
    tail_email = "ciudadano" + "@" + "ejemplo.invalid"
    tail_addr = "Depto " + "4B"
    # Pattern placed strictly beyond the internal 512-char ReDoS guard slice is ignored.
    assert _contiene_pii_real(("a" * _PII_SCAN_MAX_CHARS) + " " + tail_email) is False
    assert _contiene_pii_real(("a" * 10) + " " + tail_email) is True
    assert _contiene_domicilio_personal(("a" * _PII_SCAN_MAX_CHARS) + " " + tail_addr) is False
    assert _contiene_domicilio_personal(("a" * 10) + " " + tail_addr) is True


@pytest.mark.parametrize(
    ("raw_id", "canonical_id", "expected_cat", "expected_sector", "expected_status"),
    [
        ("URB-1001", "URB-1001", "Alumbrado Público", "Sector Centro", "Cuadrilla asignada"),
        (
            " urb-1002 ",
            "URB-1002",
            "Bacheo y Calzada",
            "Sector Norte",
            "En reparación en terreno",
        ),
        ("URB-1003", "URB-1003", "Poda y Arbolado", "Sector Sur", "Resuelto y verificado"),
        (
            "urb-1004",
            "URB-1004",
            "Desagües y Alcantarillado",
            "Sector Este",
            "Programado para próxima ronda",
        ),
    ],
)
def test_consultar_estado_incidencia_urbana_synthetic_registry(
    raw_id: str,
    canonical_id: str,
    expected_cat: str,
    expected_sector: str,
    expected_status: str,
) -> None:
    """Verifies all 4 synthetic URB-XXXX tickets and case/whitespace normalization."""
    res = consultar_estado_incidencia_urbana(raw_id)
    assert res["estado"] == "ok"
    assert res["id_incidencia"] == canonical_id
    assert res["categoria"] == expected_cat
    assert res["sector"] == expected_sector
    assert res["estado_incidencia"] == expected_status
    assert res["referencia_ubicacion"]
    assert res["fecha_reporte"]
    assert res["fecha_estimada_resolucion"]
    assert res["cuadrilla_asignada"]
    assert res["simulado"] is True
    assert isinstance(res["siguiente_paso"], str) and len(res["siguiente_paso"]) >= 20
    assert "911" in res["aviso_emergencias"]


def test_consultar_estado_incidencia_urbana_errors() -> None:
    """Verifies INCIDENCIA_NO_ENCONTRADA and FORMATO_INCIDENCIA_INVALIDO error paths."""
    not_found = consultar_estado_incidencia_urbana("URB-9999")
    assert not_found["estado"] == "error"
    assert not_found["codigo_error"] == "INCIDENCIA_NO_ENCONTRADA"
    assert "URB-9999" in not_found["mensaje"]

    for malformed in ("", "   ", "1001", "URB-12", "URB-12345", "URB-ABCD", "SAL-1001", "urb_1001"):
        bad = consultar_estado_incidencia_urbana(malformed)
        assert bad["estado"] == "error"
        assert bad["codigo_error"] == "FORMATO_INCIDENCIA_INVALIDO"
        assert "URB-XXXX" in bad["mensaje"]


def test_kaizen_pii_before_regex_and_synthetic_ref_allowlist() -> None:
    """Verifies KZ-2026-11-27-04 PII-before-regex precedence and synthetic ref allowlist."""
    pii_email = "ciudadano" + "@" + "ejemplo.invalid"
    pii_dni = "1234" + "5678A"

    for pii_val in (pii_email, pii_dni):
        res_lookup = consultar_estado_incidencia_urbana(pii_val)
        assert res_lookup["estado"] == "error"
        assert res_lookup["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_booking_pii = registrar_incidencia_urbana("CatInvalida", "Sector Centro", "Esquina Plaza Central", referencia_ciudadano=pii_email)
    assert res_booking_pii["estado"] == "error"
    assert res_booking_pii["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    res_non_synth = registrar_incidencia_urbana("Alumbrado Público", "Sector Centro", "Esquina Plaza Central", referencia_ciudadano="AB1234")
    assert res_non_synth["estado"] == "error"
    assert res_non_synth["codigo_error"] == "REFERENCIA_INVALIDA"
