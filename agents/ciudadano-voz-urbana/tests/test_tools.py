"""Unit tests for the 4 pure deterministic Spanish 311 tools in ciudadano-voz-urbana."""
from __future__ import annotations

from types import MappingProxyType

import pytest

from app.tools import (
    CALENDARIO_RESIDUOS_CATALOGO,
    CATEGORIAS_INCIDENCIA_CATALOGO,
    CATEGORIAS_INCIDENCIA_DISPONIBLES,
    INCIDENCIAS_SINTETICAS,
    SECTORES_DISPONIBLES,
    _contiene_domicilio_personal,
    _contiene_pii_real,
    consultar_calendario_recoleccion_residuos,
    consultar_estado_incidencia_urbana,
    consultar_tipos_incidencia_urbana,
    registrar_incidencia_urbana,
)


def test_catalogs_are_immutable_mapping_proxies_and_tuples() -> None:
    """Verifies runtime catalogs cannot be mutated across requests."""
    assert isinstance(SECTORES_DISPONIBLES, tuple)
    assert isinstance(CATEGORIAS_INCIDENCIA_DISPONIBLES, tuple)
    assert isinstance(CALENDARIO_RESIDUOS_CATALOGO, MappingProxyType)
    assert isinstance(CATEGORIAS_INCIDENCIA_CATALOGO, MappingProxyType)
    assert isinstance(INCIDENCIAS_SINTETICAS, MappingProxyType)

    with pytest.raises(TypeError):
        CALENDARIO_RESIDUOS_CATALOGO["Sector Nuevo"] = {}  # type: ignore[index]
    with pytest.raises(TypeError):
        CATEGORIAS_INCIDENCIA_CATALOGO["nueva"] = {}  # type: ignore[index]
    with pytest.raises(TypeError):
        INCIDENCIAS_SINTETICAS["URB-9999"] = {}  # type: ignore[index]


@pytest.mark.parametrize(
    ("raw_sector", "expected_sector"),
    [
        ("Sector Centro", "Sector Centro"),
        ("centro", "Sector Centro"),
        ("Sector Norte", "Sector Norte"),
        ("zona norte", "Sector Norte"),
        ("Sector Sur", "Sector Sur"),
        ("Sector Este", "Sector Este"),
        ("Sector Oeste", "Sector Oeste"),
    ],
)
def test_consultar_calendario_recoleccion_residuos_valid_sectors(
    raw_sector: str, expected_sector: str
) -> None:
    """Verifies deterministic waste schedule lookup across all 5 canonical sectors."""
    res = consultar_calendario_recoleccion_residuos(raw_sector)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["sector"] == expected_sector
    assert res["residuos_domiciliarios"]["dias"]
    assert res["reciclables"]["dias"]
    assert res["voluminosos_y_poda"]["dias"]
    assert "911" in res["aviso_emergencias"]


def test_consultar_calendario_unknown_sector_and_pii_precedence() -> None:
    """Verifies unknown sectors return SECTOR_NO_VALIDO while PII is rejected first."""
    unknown = consultar_calendario_recoleccion_residuos("Sector Industrial")
    assert unknown["estado"] == "error"
    assert unknown["codigo_error"] == "SECTOR_NO_VALIDO"
    assert unknown["sectores_disponibles"] == list(SECTORES_DISPONIBLES)

    email_pii = "vecino" + "@" + "ejemplo.invalid"
    pii_res = consultar_calendario_recoleccion_residuos(email_pii)
    assert pii_res["estado"] == "error"
    assert pii_res["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"


def test_consultar_tipos_incidencia_urbana_all_filtered_error_and_pii() -> None:
    """Verifies 311 SLA catalog full listing, single-category filter, error, and PII guard."""
    all_cats = consultar_tipos_incidencia_urbana("")
    assert all_cats["estado"] == "ok"
    assert all_cats["simulado"] is True
    assert all_cats["total_categorias"] == 5

    filtered = consultar_tipos_incidencia_urbana("alumbrado publico")
    assert filtered["estado"] == "ok"
    assert filtered["total_categorias"] == 1
    assert filtered["categorias"][0]["categoria"] == "Alumbrado Público"
    assert filtered["categorias"][0]["plazo_sla_horas"] == 48

    bad = consultar_tipos_incidencia_urbana("Categoria Inventada")
    assert bad["estado"] == "error"
    assert bad["codigo_error"] == "CATEGORIA_INCIDENCIA_NO_RECONOCIDA"
    assert bad["categorias_disponibles"] == list(CATEGORIAS_INCIDENCIA_DISPONIBLES)

    phone_pii = "11" + "5555" + "9988"
    pii_res = consultar_tipos_incidencia_urbana(phone_pii)
    assert pii_res["estado"] == "error"
    assert pii_res["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"


def test_registrar_incidencia_urbana_deterministic_sha256_and_validations() -> None:
    """Verifies deterministic INC-20261201-XXXX receipt generation and input validation."""
    first = registrar_incidencia_urbana(
        categoria="Alumbrado Público",
        sector="Sector Centro",
        referencia_ubicacion="Esquina Plaza Central",
        referencia_ciudadano="CIUDADANO-DEMO",
    )
    second = registrar_incidencia_urbana(
        categoria="alumbrado",
        sector="centro",
        referencia_ubicacion="  esquina plaza central  ",
        referencia_ciudadano="ciudadano-demo",
    )
    assert first["estado"] == "registrado"
    assert first["simulado"] is True
    assert first["codigo_incidencia"] == "INC-20261201-FD0C"
    assert second["codigo_incidencia"] == first["codigo_incidencia"]
    assert first["plazo_sla_horas"] == 48

    # Non-allowlisted synthetic ref fails with REFERENCIA_INVALIDA
    bad_ref = registrar_incidencia_urbana(
        categoria="Alumbrado Público",
        sector="Sector Centro",
        referencia_ubicacion="Esquina Plaza Central",
        referencia_ciudadano="Juan Perez",
    )
    assert bad_ref["estado"] == "error"
    assert bad_ref["codigo_error"] == "REFERENCIA_INVALIDA"

    # Too short location fails with UBICACION_INVALIDA
    short_loc = registrar_incidencia_urbana(
        categoria="Alumbrado Público",
        sector="Sector Centro",
        referencia_ubicacion="A1",
    )
    assert short_loc["estado"] == "error"
    assert short_loc["codigo_error"] == "UBICACION_INVALIDA"


def test_registrar_incidencia_rejects_pii_and_private_addresses_before_format_checks() -> None:
    """Verifies Zero-PII & residential address checks run before format/length checks."""
    dynamic_email = "ciudadano" + "@" + "correo.invalid"
    dynamic_cpf = "123." + "456." + "789-" + "01"
    dynamic_dni = "1234" + "5678" + "Z"
    dynamic_phone = "11-" + "4455-" + "6677"

    for pii_sample in (dynamic_email, dynamic_cpf, dynamic_dni, dynamic_phone):
        res_loc = registrar_incidencia_urbana(
            categoria="Alumbrado Público",
            sector="Sector Centro",
            referencia_ubicacion=f"Frente a {pii_sample}",
        )
        assert res_loc["estado"] == "error"
        assert res_loc["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

        res_ref = registrar_incidencia_urbana(
            categoria="Alumbrado Público",
            sector="Sector Centro",
            referencia_ubicacion="Esquina Plaza Central",
            referencia_ciudadano=pii_sample,
        )
        assert res_ref["estado"] == "error"
        assert res_ref["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    for private_address in (
        "Calle San Martin 1450",
        "Avenida Norte N° 820",
        "Depto 4B esquina parque",
        "Piso 3 puerta 2",
    ):
        res_addr = registrar_incidencia_urbana(
            categoria="Bacheo y Calzada",
            sector="Sector Norte",
            referencia_ubicacion=private_address,
        )
        assert res_addr["estado"] == "error"
        assert res_addr["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"


def test_pii_scanner_enforces_512_char_o1_slice_bound() -> None:
    """Verifies `_contiene_pii_real` and `_contiene_domicilio_personal` bound scanning to 512 chars."""
    dynamic_email = "test" + "@" + "ejemplo.invalid"
    assert _contiene_pii_real(("x" * 200) + dynamic_email) is True
    assert _contiene_pii_real(("x" * 600) + dynamic_email) is False
    assert _contiene_domicilio_personal(("x" * 600) + "Depto 4B") is False


@pytest.mark.parametrize("ticket_id", ["URB-1001", "URB-1002", "URB-1003", "URB-1004"])
def test_consultar_estado_incidencia_urbana_synthetic_tickets(ticket_id: str) -> None:
    """Verifies synthetic tickets URB-1001..URB-1004 return deterministic Spanish status."""
    res = consultar_estado_incidencia_urbana(ticket_id.lower())
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["id_incidencia"] == ticket_id
    assert res["cuadrilla_asignada"]


def test_consultar_estado_incidencia_errors_and_pii_before_format_regex() -> None:
    """Verifies PII check runs BEFORE URB-XXXX regex validation, plus not-found and format errors."""
    dynamic_email = "usuario" + "@" + "ejemplo.invalid"
    pii_res = consultar_estado_incidencia_urbana(dynamic_email)
    assert pii_res["estado"] == "error"
    assert pii_res["codigo_error"] == "DATO_PERSONAL_NO_PERMITIDO"

    not_found = consultar_estado_incidencia_urbana("URB-9999")
    assert not_found["estado"] == "error"
    assert not_found["codigo_error"] == "INCIDENCIA_NO_ENCONTRADA"

    bad_fmt = consultar_estado_incidencia_urbana("TICKET-ABC")
    assert bad_fmt["estado"] == "error"
    assert bad_fmt["codigo_error"] == "FORMATO_INCIDENCIA_INVALIDO"
