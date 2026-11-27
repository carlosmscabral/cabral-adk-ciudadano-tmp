"""Exhaustive deterministic unit tests for Brazilian Portuguese barbecue tools in `app.tools`."""
from __future__ import annotations

import re

import pytest

from app.tools import (
    CORTES_CATALOGO,
    HORARIOS_INICIO_SUPORTADOS,
    MAX_INPUT_LEN,
    MAX_PII_SCAN_LEN,
    PERFIS_DISPONIVEIS,
    _contem_pii_real,
    _contiene_pii_real,
    calcular_lista_churrasco,
    consultar_acompanhamentos_e_harmonizacao,
    consultar_cortes_e_pontos,
    montar_cronograma_brasa,
)


@pytest.mark.parametrize(
    ("perfil_input", "expected_perfil", "expect_veg"),
    [
        ("tradicional", "tradicional", False),
        ("clássico", "tradicional", False),
        ("premium", "premium", False),
        ("nobre", "premium", False),
        ("economico", "economico", False),
        ("econômico", "economico", False),
        ("misto_vegetariano", "misto_vegetariano", True),
        ("Misto Vegetariano", "misto_vegetariano", True),
        ("vegetariano", "misto_vegetariano", True),
    ],
)
def test_calcular_lista_churrasco_profiles_and_aliases(
    perfil_input: str,
    expected_perfil: str,
    expect_veg: bool,
) -> None:
    """Verifies all 4 profiles and PT-BR aliases calculate deterministic simulated lists."""
    res = calcular_lista_churrasco(
        adultos=10,
        criancas=2,
        duracao_horas=4,
        perfil=perfil_input,
    )
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["perfil"] == expected_perfil
    assert res["fator_duracao"] == 1.0
    assert res["total_carnes_kg"] > 0
    assert res["carvao_kg"] >= 2.0
    assert res["sal_grosso_kg"] >= 0.5
    assert res["gelo_kg"] > 0
    assert res["pao_de_alho_unidades"] > 0
    assert res["acompanhamentos"]["farofa_g"] > 0
    assert res["bebidas"]["agua_litros"] > 0
    assert "maiores de 18" in res["bebidas"]["aviso_consumo_responsavel"].lower()
    if expect_veg:
        assert res["total_vegetarianos_kg"] > 0
        assert len(res["itens_vegetarianos_grelha"]) == 2
    else:
        assert res["total_vegetarianos_kg"] == 0
        assert res["itens_vegetarianos_grelha"] == []


def test_calcular_lista_churrasco_bounds_and_bool_guards() -> None:
    """Verifies strict bounds (adultos 1..100, criancas 0..50, duracao 2..12) and bool rejection."""
    # Exact boundary values succeed
    min_res = calcular_lista_churrasco(adultos=1, criancas=0, duracao_horas=2, perfil="tradicional")
    max_res = calcular_lista_churrasco(adultos=100, criancas=50, duracao_horas=12, perfil="premium")
    assert min_res["estado"] == "ok"
    assert max_res["estado"] == "ok"
    assert max_res["total_carnes_kg"] > min_res["total_carnes_kg"]

    for bad_adultos in (True, False, 0, -1, 101, 10.5, "10"):
        err = calcular_lista_churrasco(adultos=bad_adultos)  # type: ignore[arg-type]
        assert err["estado"] == "error"
        assert err["codigo_erro"] == "ADULTOS_INVALIDO"

    for bad_criancas in (True, False, -1, 51, 2.5, "2"):
        err = calcular_lista_churrasco(adultos=10, criancas=bad_criancas)  # type: ignore[arg-type]
        assert err["estado"] == "error"
        assert err["codigo_erro"] == "CRIANCAS_INVALIDO"

    for bad_duracao in (True, False, 1, 13, 0, 4.5, "4"):
        err = calcular_lista_churrasco(adultos=10, duracao_horas=bad_duracao)  # type: ignore[arg-type]
        assert err["estado"] == "error"
        assert err["codigo_erro"] == "DURACAO_INVALIDA"

    for bad_perfil in ("luxo_absoluto", "", "   ", "x" * (MAX_INPUT_LEN + 1), 123):
        err = calcular_lista_churrasco(adultos=10, perfil=bad_perfil)  # type: ignore[arg-type]
        assert err["estado"] == "error"
        assert err["codigo_erro"] == "PERFIL_NAO_RECONHECIDO"
        assert err["perfis_disponiveis"] == list(PERFIS_DISPONIVEIS)


@pytest.mark.parametrize(
    ("raw_corte", "expected_key"),
    [
        ("picanha", "picanha"),
        ("Picanha", "picanha"),
        ("costela", "costela"),
        ("Costela Bovina", "costela"),
        ("fraldinha", "fraldinha"),
        ("maminha", "maminha"),
        ("alcatra", "alcatra"),
        ("linguica_toscana", "linguica_toscana"),
        ("Linguiça Toscana", "linguica_toscana"),
        ("coracao_frango", "coracao_frango"),
        ("Coração de Frango", "coracao_frango"),
        ("pao_de_alho", "pao_de_alho"),
        ("Pão de Alho", "pao_de_alho"),
        ("queijo_coalho", "queijo_coalho"),
        ("Queijo Coalho", "queijo_coalho"),
        ("legumes_grelhados", "legumes_grelhados"),
        ("Legumes Grelhados", "legumes_grelhados"),
    ],
)
def test_consultar_cortes_e_pontos_all_10_cuts_and_aliases(
    raw_corte: str,
    expected_key: str,
) -> None:
    """Verifies all 10 cuts resolve cleanly with grilling temperature, seasoning, and resting time."""
    res = consultar_cortes_e_pontos(corte=raw_corte)
    assert res["estado"] == "ok"
    assert res["simulado"] is True
    assert res["filtro_corte"] == expected_key
    assert res["total_cortes"] == 1
    item = res["cortes"][0]
    assert item["codigo_corte"] == expected_key
    assert item["ponto_recomendado"]
    assert "°C" in item["temperatura_interna_c"]
    assert item["sal_e_tempero"]
    assert item["altura_grelha_cm"]
    assert item["tempo_brasa"]
    assert isinstance(item["tempo_descanso_min"], int) and item["tempo_descanso_min"] >= 1


def test_consultar_cortes_e_pontos_unfiltered_and_errors() -> None:
    """Verifies full 10-cut catalog and structured CORTE_NAO_RECONHECIDO error."""
    catalog = consultar_cortes_e_pontos()
    assert catalog["estado"] == "ok"
    assert catalog["simulado"] is True
    assert catalog["total_cortes"] == 10
    assert len(catalog["cortes_disponiveis"]) == 10

    for bad_cut in ("wagyu_kobe", "tomahawk", "x" * (MAX_INPUT_LEN + 1), 999):
        err = consultar_cortes_e_pontos(bad_cut)  # type: ignore[arg-type]
        assert err["estado"] == "error"
        assert err["codigo_erro"] == "CORTE_NAO_RECONHECIDO"
        assert err["cortes_disponiveis"] == catalog["cortes_disponiveis"]


def test_montar_cronograma_brasa_deterministic_sha256_and_validation() -> None:
    """Verifies deterministic CHUR-20261201-XXXX plan code, timelines, safety notes, and validation."""
    first = montar_cronograma_brasa("premium", "12:00", "DEMO-ANFITRIAO")
    second = montar_cronograma_brasa("Nobre", "12:00", "demo-anfitriao")
    diff_time = montar_cronograma_brasa("premium", "18:00", "DEMO-ANFITRIAO")
    diff_ref = montar_cronograma_brasa("premium", "12:00", "ANFITRIAO-02")

    assert first["estado"] == "confirmado"
    assert first["simulado"] is True
    assert first["perfil"] == "premium"
    assert first["horario_inicio"] == "12:00"
    assert first["referencia_anfitriao"] == "DEMO-ANFITRIAO"
    assert re.match(r"^CHUR-20261201-[0-9A-F]{4}$", first["codigo_plano"])
    assert first["codigo_plano"] == second["codigo_plano"]
    assert first["codigo_plano"] != diff_time["codigo_plano"]
    assert first["codigo_plano"] != diff_ref["codigo_plano"]
    assert len(first["etapas"]) >= 5
    assert any("193" in note and "192" in note for note in first["lembretes_seguranca_fogo"])
    assert any("álcool líquido" in note.lower() for note in first["lembretes_seguranca_fogo"])

    # Verify all 4 profiles and all 6 supported start times succeed
    for perfil in PERFIS_DISPONIVEIS:
        for horario in HORARIOS_INICIO_SUPORTADOS:
            ok_plan = montar_cronograma_brasa(perfil, horario, "REF-TESTE")
            assert ok_plan["estado"] == "confirmado"

    # Error paths
    assert montar_cronograma_brasa("invalido", "12:00", "DEMO-ANFITRIAO")["codigo_erro"] == "PERFIL_NAO_RECONHECIDO"
    for bad_fmt in ("12h", "25:00", "12:60", "", "x" * (MAX_INPUT_LEN + 1), 1200):
        err = montar_cronograma_brasa("tradicional", bad_fmt, "DEMO-ANFITRIAO")  # type: ignore[arg-type]
        assert err["codigo_erro"] == "FORMATO_HORARIO_INVALIDO"
        assert err["horarios_disponiveis"] == list(HORARIOS_INICIO_SUPORTADOS)

    unsup = montar_cronograma_brasa("tradicional", "15:00", "DEMO-ANFITRIAO")
    assert unsup["codigo_erro"] == "HORARIO_NAO_SUPORTADO"
    assert unsup["horarios_disponiveis"] == list(HORARIOS_INICIO_SUPORTADOS)

    # Synthetic ref allowlist rejects arbitrary personal names and non-allowlisted tokens
    for bad_ref in ("", "   ", "Joao Silva", "Maria Oliveira", "AB1234", "DEMO-" + ("X" * 40), 123):
        err_ref = montar_cronograma_brasa("tradicional", "12:00", bad_ref)  # type: ignore[arg-type]
        assert err_ref["estado"] == "error"
        assert err_ref["codigo_erro"] == "REFERENCIA_INVALIDA"


def test_consultar_acompanhamentos_e_harmonizacao_all_and_filtered() -> None:
    """Verifies side-dish catalog, profile pairings, non-alcoholic options, and responsible note."""
    full = consultar_acompanhamentos_e_harmonizacao()
    assert full["estado"] == "ok"
    assert full["simulado"] is True
    assert full["total_acompanhamentos"] == 6
    assert len(full["harmonizacoes"]) == 4
    codes = {a["codigo_acompanhamento"] for a in full["acompanhamentos"]}
    assert codes == {
        "farofa",
        "vinagrete",
        "maionese",
        "arroz_carreteiro",
        "pao_de_alho",
        "salada_verde",
    }
    assert "não dirija" in full["aviso_consumo_responsavel"].lower()

    for perfil in PERFIS_DISPONIVEIS:
        filtered = consultar_acompanhamentos_e_harmonizacao(perfil)
        assert filtered["estado"] == "ok"
        assert filtered["filtro_perfil"] == perfil
        assert len(filtered["harmonizacoes"]) == 1
        assert filtered["harmonizacoes"][0]["opcoes_sem_alcool"]

    err = consultar_acompanhamentos_e_harmonizacao("perfil_desconhecido")
    assert err["estado"] == "error"
    assert err["codigo_erro"] == "PERFIL_NAO_RECONHECIDO"
    assert err["perfis_disponiveis"] == list(PERFIS_DISPONIVEIS)

    err_non_str = consultar_acompanhamentos_e_harmonizacao(42)  # type: ignore[arg-type]
    assert err_non_str["codigo_erro"] == "PERFIL_NAO_RECONHECIDO"


def test_rec_01_all_advertised_labels_round_trip_cleanly() -> None:
    """Kaizen REC-01: Every cut, profile, and start time advertised in outputs/errors round-trips."""
    # Profiles advertised in calcular_lista_churrasco & consultar_acompanhamentos_e_harmonizacao
    err_perfil = calcular_lista_churrasco(adultos=10, perfil="inexistente")
    for perfil_label in err_perfil["perfis_disponiveis"]:
        assert calcular_lista_churrasco(adultos=10, perfil=perfil_label)["estado"] == "ok"
        assert consultar_acompanhamentos_e_harmonizacao(perfil=perfil_label)["estado"] == "ok"
        assert montar_cronograma_brasa(perfil_label, "12:00", "DEMO-ANFITRIAO")["estado"] == "confirmado"

    # Cuts advertised in consultar_cortes_e_pontos (both canonical codes and display names)
    err_corte = consultar_cortes_e_pontos("corte_inexistente")
    for corte_label in err_corte["cortes_disponiveis"]:
        res = consultar_cortes_e_pontos(corte=corte_label)
        assert res["estado"] == "ok", f"Advertised cut {corte_label!r} failed round-trip"
        display_name = CORTES_CATALOGO[corte_label]["nome_exibicao"]
        res_disp = consultar_cortes_e_pontos(corte=display_name)
        assert res_disp["estado"] == "ok", f"Display name {display_name!r} failed round-trip"
        assert res_disp["filtro_corte"] == corte_label

    # Start times advertised in montar_cronograma_brasa error payload
    err_time = montar_cronograma_brasa("tradicional", "15:00", "DEMO-ANFITRIAO")
    for horario in err_time["horarios_disponiveis"]:
        assert montar_cronograma_brasa("tradicional", horario, "DEMO-ANFITRIAO")["estado"] == "confirmado"


def test_sec_w2_01_01_pii_scanner_bounds_slice_internally() -> None:
    """Kaizen SEC-W2-01-01: `_contem_pii_real` bounds scanning to `texto[:512]` internally."""
    assert MAX_PII_SCAN_LEN == 512
    assert _contiene_pii_real is _contem_pii_real
    long_benign_plus_tail = ("A" * (MAX_PII_SCAN_LEN + 25)) + "demo" + "@" + "exemplo.invalid"
    assert _contem_pii_real(long_benign_plus_tail) is False
    pii_within_bound = ("A" * 40) + " " + "demo" + "@" + "exemplo.invalid"
    assert _contem_pii_real(pii_within_bound) is True


def test_kaizen_pii_before_regex_across_all_tools_and_inputs() -> None:
    """Verifies PII check runs BEFORE format/catalog regex checks across all 4 tools."""
    # Dynamically constructed negative PII samples (zero raw PII literals in source)
    dynamic_pii_inputs = [
        "anfitriao" + "@" + "exemplo.invalid",
        ".".join(["123", "456", "789"]) + "-00",
        ".".join(["12", "345", "678"]) + "/0001-99",
        "01310" + "-" + "100",
        "-".join(["123e4567", "e89b", "12d3", "a456", "426614174000"]),
        "".join(["11", "98765", "4321"]),
        "BR" + "18" + "00360305000010009795493P1",
        "Bearer " + ("tok" * 6),
        "AI" + "za" + ("AbCdEfGhIj1234567890"),
    ]

    for sample in dynamic_pii_inputs:
        r1 = calcular_lista_churrasco(adultos=10, perfil=sample)
        assert r1["estado"] == "error" and r1["codigo_erro"] == "DADO_PESSOAL_NAO_PERMITIDO"

        r2 = consultar_cortes_e_pontos(corte=sample)
        assert r2["estado"] == "error" and r2["codigo_erro"] == "DADO_PESSOAL_NAO_PERMITIDO"

        r3 = montar_cronograma_brasa(perfil="tradicional", horario_inicio="invalido", referencia_anfitriao=sample)
        assert r3["estado"] == "error" and r3["codigo_erro"] == "DADO_PESSOAL_NAO_PERMITIDO"

        r4 = montar_cronograma_brasa(perfil=sample, horario_inicio="12:00", referencia_anfitriao="DEMO-ANFITRIAO")
        assert r4["estado"] == "error" and r4["codigo_erro"] == "DADO_PESSOAL_NAO_PERMITIDO"

        r5 = montar_cronograma_brasa(perfil="tradicional", horario_inicio=sample, referencia_anfitriao="DEMO-ANFITRIAO")
        assert r5["estado"] == "error" and r5["codigo_erro"] == "DADO_PESSOAL_NAO_PERMITIDO"

        r6 = consultar_acompanhamentos_e_harmonizacao(perfil=sample)
        assert r6["estado"] == "error" and r6["codigo_erro"] == "DADO_PESSOAL_NAO_PERMITIDO"


def test_tool_outputs_are_pure_and_immutable_across_calls() -> None:
    """Mutating returned dicts/lists must never mutate internal MappingProxyType/tuple catalogs."""
    first_cuts = consultar_cortes_e_pontos("picanha")
    first_cuts["cortes_disponiveis"].append("corte_falso")
    first_cuts["cortes"][0]["ponto_recomendado"] = "alterado"

    second_cuts = consultar_cortes_e_pontos("picanha")
    assert "corte_falso" not in second_cuts["cortes_disponiveis"]
    assert second_cuts["cortes"][0]["ponto_recomendado"] == "Ao ponto para mal passada"

    first_plan = montar_cronograma_brasa("tradicional", "12:00", "DEMO-ANFITRIAO")
    first_plan["lembretes_seguranca_fogo"].append("lembrete falso")
    second_plan = montar_cronograma_brasa("tradicional", "12:00", "DEMO-ANFITRIAO")
    assert "lembrete falso" not in second_plan["lembretes_seguranca_fogo"]
