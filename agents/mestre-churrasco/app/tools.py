"""Deterministic, pure, stateless Brazilian Portuguese (pt-BR) tools for mestre-churrasco.

Provides four pure deterministic tools backed by immutable MappingProxyType/tuple
catalogs with active Zero-PII protection (bounded [:512] O(1) scan checked before
format/catalog checks), strict bool/range guards, and `"simulado": True` markers:
1. `calcular_lista_churrasco`
2. `consultar_cortes_e_pontos`
3. `montar_cronograma_brasa`
4. `consultar_acompanhamentos_e_harmonizacao`
"""
from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from types import MappingProxyType
from typing import Any

MAX_INPUT_LEN = 120
MAX_REF_LEN = 40
MAX_PII_SCAN_LEN = 512

MIN_ADULTOS = 1
MAX_ADULTOS = 100
MIN_CRIANCAS = 0
MAX_CRIANCAS = 50
MIN_DURACAO_HORAS = 2
MAX_DURACAO_HORAS = 12

DATA_EVENTO_SINTETICA = "2026-12-01"

_HORARIO_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
_SYNTHETIC_REF_RE = re.compile(
    r"^(?:ANFITRIAO|CHURRASCO|FAMILIA|DEMO|TEST|REF)-[A-Z0-9_-]{1,28}$",
    re.IGNORECASE,
)

_PII_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Bounded email pattern (ReDoS-safe, SEC-W2-01-01)
    re.compile(
        r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,24}"
    ),
    # Brazilian CPF (NNN.NNN.NNN-NN)
    re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"),
    # Brazilian CNPJ (NN.NNN.NNN/NNNN-NN)
    re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b"),
    # Brazilian CEP (NNNNN-NNN)
    re.compile(r"\b\d{5}-\d{3}\b"),
    # PIX random UUID key
    re.compile(
        r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
        re.IGNORECASE,
    ),
    # Argentine CUIT/CUIL & US SSN
    re.compile(r"\b\d{2}-\d{8}-\d\b"),
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    # Spanish DNI / NIE
    re.compile(r"\b(?:\d{8}[A-Za-z]|[XYZxyz]\d{7}[A-Za-z])\b"),
    # IBAN bank account identifier
    re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b", re.IGNORECASE),
    # Credit/debit card patterns (16 digits grouped in 4s)
    re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b"),
    # Long digit sequences (phones, unformatted CPF/CNPJ, bank accounts, RG)
    re.compile(r"(?:\d[\s().-]?){8,}"),
    # Bearer tokens or Google API keys
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{12,}", re.IGNORECASE),
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
)

_AVISO_ORIENTATIVO = (
    "As quantidades, temperaturas, tempos de brasa e cronogramas são estimativas "
    "simuladas e orientativas para planejamento de churrasco. Nunca compartilhe CPF, "
    "telefone, e-mail, endereço residencial, dados bancários ou chave PIX."
)

_AVISO_CONSUMO_RESPONSAVEL = (
    "Bebidas alcoólicas são destinadas exclusivamente a maiores de 18 anos com "
    "consumo moderado. Se beber, não dirija. Mantenha sempre água e opções sem álcool "
    "disponíveis para todos os convidados."
)

_LEMBRETES_SEGURANCA_FOGO: tuple[str, ...] = (
    "Nunca utilize álcool líquido, gasolina ou outros inflamáveis líquidos para acender ou reavivar a brasa; use apenas acendedor sólido ou papel vegetal seco.",
    "Mantenha a churrasqueira em área externa bem ventilada, longe de cortinas, botijões de gás e materiais inflamáveis, com crianças e animais a distância segura.",
    "Tenha sempre um extintor adequado ou balde de areia por perto; nunca jogue água diretamente sobre chamas de gordura — abafe ou afaste as carnes.",
    "Em caso de queimadura grave, vazamento de gás ou princípio de incêndio, ligue imediatamente para 193 (Corpo de Bombeiros) ou 192 (SAMU).",
)

PERFIS_DISPONIVEIS: tuple[str, ...] = (
    "tradicional",
    "premium",
    "economico",
    "misto_vegetariano",
)

HORARIOS_INICIO_SUPORTADOS: tuple[str, ...] = (
    "11:00",
    "12:00",
    "13:00",
    "17:00",
    "18:00",
    "19:00",
)

_ALIAS_PERFIS: MappingProxyType[str, str] = MappingProxyType(
    {
        # Exact canonical keys (REC-01 round-trip guarantee)
        "tradicional": "tradicional",
        "premium": "premium",
        "economico": "economico",
        "misto vegetariano": "misto_vegetariano",
        # Natural Brazilian Portuguese aliases
        "classico": "tradicional",
        "churrasco tradicional": "tradicional",
        "nobre": "premium",
        "churrasco premium": "premium",
        "gourmet": "premium",
        "churrasco economico": "economico",
        "custo beneficio": "economico",
        "vegetariano": "misto_vegetariano",
        "misto": "misto_vegetariano",
        "misto e vegetariano": "misto_vegetariano",
        "churrasco misto vegetariano": "misto_vegetariano",
    }
)

_PERFIS_DESCRICAO: MappingProxyType[str, str] = MappingProxyType(
    {
        "tradicional": "Churrasco brasileiro clássico equilibrado com picanha, alcatra, fraldinha, linguiça toscana e coração de frango.",
        "premium": "Seleção nobre focada em cortes bovinos selecionados (picanha, costela, fraldinha e maminha) com preparo cadenciado.",
        "economico": "Combinação versátil de excelente custo-benefício com alcatra, maminha, linguiça toscana e coração de frango.",
        "misto_vegetariano": "Cardápio inclusivo combinando carnes bovinas selecionadas (picanha e fraldinha) com queijo coalho e legumes grelhados.",
    }
)

_DISTRIBUICAO_CARNES_PERFIL: MappingProxyType[str, MappingProxyType[str, float]] = (
    MappingProxyType(
        {
            "tradicional": MappingProxyType(
                {
                    "picanha": 0.30,
                    "alcatra": 0.25,
                    "fraldinha": 0.20,
                    "linguica_toscana": 0.15,
                    "coracao_frango": 0.10,
                }
            ),
            "premium": MappingProxyType(
                {
                    "picanha": 0.40,
                    "costela": 0.25,
                    "fraldinha": 0.20,
                    "maminha": 0.15,
                }
            ),
            "economico": MappingProxyType(
                {
                    "alcatra": 0.35,
                    "maminha": 0.25,
                    "linguica_toscana": 0.25,
                    "coracao_frango": 0.15,
                }
            ),
            "misto_vegetariano": MappingProxyType(
                {
                    "picanha": 0.50,
                    "fraldinha": 0.50,
                }
            ),
        }
    )
)

_DISTRIBUICAO_VEGETARIANA: MappingProxyType[str, float] = MappingProxyType(
    {
        "queijo_coalho": 0.45,
        "legumes_grelhados": 0.55,
    }
)

_CORTES_ORDEN: tuple[str, ...] = (
    "picanha",
    "costela",
    "fraldinha",
    "maminha",
    "alcatra",
    "linguica_toscana",
    "coracao_frango",
    "pao_de_alho",
    "queijo_coalho",
    "legumes_grelhados",
)

CORTES_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = MappingProxyType(
    {
        "picanha": MappingProxyType(
            {
                "nome_exibicao": "Picanha",
                "categoria": "Bovino",
                "ponto_recomendado": "Ao ponto para mal passada",
                "temperatura_interna_c": "54 °C a 58 °C",
                "sal_e_tempero": "Sal grosso ou sal de parrilla aplicado imediatamente antes de ir à grelha (retirar o excesso ao servir).",
                "altura_grelha_cm": "15 a 20 cm da brasa forte",
                "tempo_brasa": "Selar 4 a 5 min de cada lado em bifes de 2,5 cm (ou 25 a 35 min peça inteira virando para dourar a gordura).",
                "tempo_descanso_min": 5,
                "dica_mestre": "Corte sempre contra as fibras após o descanso de 5 minutos para preservar a suculência.",
            }
        ),
        "costela": MappingProxyType(
            {
                "nome_exibicao": "Costela Bovina",
                "categoria": "Bovino",
                "ponto_recomendado": "Bem assada e macia soltando do osso",
                "temperatura_interna_c": "90 °C a 94 °C",
                "sal_e_tempero": "Sal grosso generoso em toda a peça (opcionalmente pimenta-do-reino moída na hora).",
                "altura_grelha_cm": "45 a 60 cm da brasa média constante",
                "tempo_brasa": "3h30 a 4h30 em fogo lento (com osso voltado para baixo na maior parte do tempo; pode envolver em celofane próprio para churrasco nas primeiras 2h30).",
                "tempo_descanso_min": 15,
                "dica_mestre": "Tenha paciência com a brasa: calor alto queima por fora antes de derreter o colágeno interno.",
            }
        ),
        "fraldinha": MappingProxyType(
            {
                "nome_exibicao": "Fraldinha",
                "categoria": "Bovino",
                "ponto_recomendado": "Ao ponto",
                "temperatura_interna_c": "56 °C a 60 °C",
                "sal_e_tempero": "Sal de parrilla fino aplicado 2 minutos antes da grelha; combina bem com chimichurri após fatiar.",
                "altura_grelha_cm": "20 a 25 cm da brasa forte",
                "tempo_brasa": "8 a 12 min de cada lado conforme a espessura da peça.",
                "tempo_descanso_min": 5,
                "dica_mestre": "Por ter fibras longas e bem visíveis, fatiar rigorosamente contra as fibras garante maciez máxima.",
            }
        ),
        "maminha": MappingProxyType(
            {
                "nome_exibicao": "Maminha",
                "categoria": "Bovino",
                "ponto_recomendado": "Ao ponto",
                "temperatura_interna_c": "57 °C a 61 °C",
                "sal_e_tempero": "Sal grosso ou sal de parrilla com toque leve de alho triturado na superfície.",
                "altura_grelha_cm": "25 a 30 cm da brasa média-forte",
                "tempo_brasa": "25 a 35 min peça inteira (começando com a gordura para cima e finalizando com a gordura para baixo).",
                "tempo_descanso_min": 6,
                "dica_mestre": "Observe a mudança de direção das fibras na ponta da peça para ajustar o ângulo da faca.",
            }
        ),
        "alcatra": MappingProxyType(
            {
                "nome_exibicao": "Alcatra",
                "categoria": "Bovino",
                "ponto_recomendado": "Ao ponto",
                "temperatura_interna_c": "55 °C a 60 °C",
                "sal_e_tempero": "Sal de parrilla imediatamente antes de grelhar; opcionalmente manteiga de ervas ao descansar.",
                "altura_grelha_cm": "18 a 22 cm da brasa forte",
                "tempo_brasa": "4 a 6 min de cada lado em bifes altos de 2,5 a 3 cm.",
                "tempo_descanso_min": 5,
                "dica_mestre": "Evite furar a carne com garfo ao virar; utilize pegador para manter os sucos internos.",
            }
        ),
        "linguica_toscana": MappingProxyType(
            {
                "nome_exibicao": "Linguiça Toscana",
                "categoria": "Suíno",
                "ponto_recomendado": "Totalmente cozida por dentro e dourada por fora",
                "temperatura_interna_c": "72 °C a 75 °C",
                "sal_e_tempero": "Já temperada; não adicione sal extra.",
                "altura_grelha_cm": "35 a 40 cm da brasa média",
                "tempo_brasa": "20 a 25 min virando a cada 5 minutos para dourar por igual sem queimar.",
                "tempo_descanso_min": 3,
                "dica_mestre": "Nunca fure a tripa na churrasqueira para não perder a suculência nem provocar labaredas de gordura.",
            }
        ),
        "coracao_frango": MappingProxyType(
            {
                "nome_exibicao": "Coração de Frango",
                "categoria": "Aves",
                "ponto_recomendado": "Cozido e macio (sem ressecar)",
                "temperatura_interna_c": "74 °C",
                "sal_e_tempero": "Marinada leve de 1 a 2 horas com alho, limão, sal, orégano e toque de shoyu ou azeite.",
                "altura_grelha_cm": "25 a 30 cm da brasa média-forte",
                "tempo_brasa": "12 a 15 min no espeto virando frequentemente até dourar.",
                "tempo_descanso_min": 2,
                "dica_mestre": "Sirva imediatamente ao sair do espeto para manter a textura macia.",
            }
        ),
        "pao_de_alho": MappingProxyType(
            {
                "nome_exibicao": "Pão de Alho",
                "categoria": "Acompanhamento de Grelha",
                "ponto_recomendado": "Crocante por fora e cremoso por dentro",
                "temperatura_interna_c": "65 °C (recheio bem aquecido)",
                "sal_e_tempero": "Pasta de alho, manteiga/requeijão, cheiro-verde e queijo ralado.",
                "altura_grelha_cm": "35 a 40 cm da brasa branda ou borda da grelha",
                "tempo_brasa": "5 a 8 min virando constantemente para não queimar a casca.",
                "tempo_descanso_min": 1,
                "dica_mestre": "Asse sempre longe das labaredas diretas, aproveitando o calor lateral da grelha.",
            }
        ),
        "queijo_coalho": MappingProxyType(
            {
                "nome_exibicao": "Queijo Coalho",
                "categoria": "Vegetariano",
                "ponto_recomendado": "Dourado por fora e macio por dentro",
                "temperatura_interna_c": "65 °C a 70 °C",
                "sal_e_tempero": "Sem sal adicional; finalize opcionalmente com orégano e melado de cana.",
                "altura_grelha_cm": "20 a 25 cm da brasa média-forte",
                "tempo_brasa": "4 a 6 min girando os quatro lados até formar casquinha dourada.",
                "tempo_descanso_min": 1,
                "dica_mestre": "Use queijo coalho firme específico para churrasco e aqueça bem a grelha para não grudar.",
            }
        ),
        "legumes_grelhados": MappingProxyType(
            {
                "nome_exibicao": "Legumes Grelhados",
                "categoria": "Vegetariano",
                "ponto_recomendado": "Al dente com marcas de grelha",
                "temperatura_interna_c": "70 °C a 75 °C",
                "sal_e_tempero": "Pincelar azeite de oliva, sal de parrilla, pimenta-do-reino e alecrim ou tomilho.",
                "altura_grelha_cm": "25 a 30 cm da brasa média",
                "tempo_brasa": "8 a 14 min em fatias grossas (abobrinha, berinjela, pimentão, cebola roxa e milho).",
                "tempo_descanso_min": 2,
                "dica_mestre": "Corte em fatias de 1,5 cm e reserve uma área limpa da grelha para convidados vegetarianos.",
            }
        ),
    }
)

_ALIAS_CORTES: MappingProxyType[str, str] = MappingProxyType(
    {
        # Exact canonical keys & display names (REC-01 round-trip guarantee)
        "picanha": "picanha",
        "costela": "costela",
        "costela bovina": "costela",
        "fraldinha": "fraldinha",
        "maminha": "maminha",
        "alcatra": "alcatra",
        "linguica toscana": "linguica_toscana",
        "coracao frango": "coracao_frango",
        "coracao de frango": "coracao_frango",
        "pao de alho": "pao_de_alho",
        "queijo coalho": "queijo_coalho",
        "legumes grelhados": "legumes_grelhados",
        # Natural Brazilian Portuguese aliases
        "costela janela": "costela",
        "linguica": "linguica_toscana",
        "toscana": "linguica_toscana",
        "coracao": "coracao_frango",
        "coracaozinho": "coracao_frango",
        "pao alho": "pao_de_alho",
        "coalho": "queijo_coalho",
        "legumes": "legumes_grelhados",
        "legumes na brasa": "legumes_grelhados",
        "vegetais grelhados": "legumes_grelhados",
    }
)

_ACOMPANHAMENTOS_ORDEN: tuple[str, ...] = (
    "farofa",
    "vinagrete",
    "maionese",
    "arroz_carreteiro",
    "pao_de_alho",
    "salada_verde",
)

ACOMPANHAMENTOS_CATALOGO: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "farofa": MappingProxyType(
                {
                    "nome_exibicao": "Farofa Crocante",
                    "descricao": "Farinha de mandioca flocada tostada na manteiga com cebola dourada e cheiro-verde (versão vegetariana sem bacon disponível).",
                    "porcao_por_adulto_g": 60,
                    "dica_preparo": "Torre a farinha em fogo baixo mexendo sempre para garantir crocância sem queimar.",
                }
            ),
            "vinagrete": MappingProxyType(
                {
                    "nome_exibicao": "Vinagrete Clássico",
                    "descricao": "Tomate sem sementes, cebola, pimentão, salsinha, vinagre de vinho branco, azeite e sal.",
                    "porcao_por_adulto_g": 70,
                    "dica_preparo": "Prepare 1 hora antes e mantenha refrigerado para apurar a acidez que equilibra a gordura das carnes.",
                }
            ),
            "maionese": MappingProxyType(
                {
                    "nome_exibicao": "Salada de Maionese de Batata",
                    "descricao": "Batata cozida al dente, cenoura, milho, ervilha, cheiro-verde e maionese bem gelada.",
                    "porcao_por_adulto_g": 80,
                    "dica_preparo": "Mantenha sob refrigeração constante até a hora de servir por segurança alimentar.",
                }
            ),
            "arroz_carreteiro": MappingProxyType(
                {
                    "nome_exibicao": "Arroz Carreteiro",
                    "descricao": "Arroz soltinho refogado com alho, cebola, tomate, páprica e charque dessalgado (ou legumes salteados na versão vegetariana).",
                    "porcao_por_adulto_g": 90,
                    "dica_preparo": "Finalize com bastante salsinha e cebolinha fresca fora do fogo.",
                }
            ),
            "pao_de_alho": MappingProxyType(
                {
                    "nome_exibicao": "Pão de Alho na Brasa",
                    "descricao": "Baguete recheada com pasta cremosa de alho, ervas e queijo assada na borda da grelha.",
                    "porcao_por_adulto_g": 75,
                    "dica_preparo": "Sirva ainda quente na abertura do churrasco junto com os petiscos iniciais.",
                }
            ),
            "salada_verde": MappingProxyType(
                {
                    "nome_exibicao": "Salada Verde Cítrica",
                    "descricao": "Folhas crocantes (rúcula, alface americana, agrião), tomate-cereja e molho leve de limão com azeite.",
                    "porcao_por_adulto_g": 60,
                    "dica_preparo": "Tempere com o molho somente na hora de levar à mesa para manter as folhas crocantes.",
                }
            ),
        }
    )
)

HARMONIZACOES_PERFIL: MappingProxyType[str, MappingProxyType[str, Any]] = (
    MappingProxyType(
        {
            "tradicional": MappingProxyType(
                {
                    "acompanhamentos_recomendados": (
                        "farofa",
                        "vinagrete",
                        "maionese",
                        "pao_de_alho",
                    ),
                    "opcoes_alcoolicas_18_mais": (
                        "Cerveja Pilsen ou American Lager bem gelada (refrescância para picanha e linguiça).",
                        "Vinho tinto Malbec jovem (equilibra a suculência da alcatra e fraldinha).",
                    ),
                    "opcoes_sem_alcool": (
                        "Água com gás, limão-taiti e gelo.",
                        "Suco natural de abacaxi com hortelã (ajuda na digestão).",
                        "Cerveja Pilsen 0,0% álcool bem gelada.",
                        "Guaraná ou refrigerante de limão.",
                    ),
                }
            ),
            "premium": MappingProxyType(
                {
                    "acompanhamentos_recomendados": (
                        "farofa",
                        "vinagrete",
                        "arroz_carreteiro",
                        "salada_verde",
                    ),
                    "opcoes_alcoolicas_18_mais": (
                        "Vinho tinto Tannat ou Cabernet Sauvignon encorpado (ideal para costela e picanha).",
                        "Cerveja IPA ou Vienna Lager artesanal (notas maltadas harmonizam com tostado da brasa).",
                    ),
                    "opcoes_sem_alcool": (
                        "Suco de uva integral tinto bem gelado com água com gás.",
                        "Chá mate gelado artesanal com limão-siciliano.",
                        "Água mineral com e sem gás.",
                        "Cerveja artesanal 0,0% álcool.",
                    ),
                }
            ),
            "economico": MappingProxyType(
                {
                    "acompanhamentos_recomendados": (
                        "farofa",
                        "vinagrete",
                        "maionese",
                        "pao_de_alho",
                    ),
                    "opcoes_alcoolicas_18_mais": (
                        "Cerveja Pilsen puro malte bem gelada.",
                        "Vinho tinto Merlot leve servido levemente fresco (16 °C).",
                    ),
                    "opcoes_sem_alcool": (
                        "Limonada suíça ou suco de maracujá.",
                        "Refrigerante de guaraná ou cola.",
                        "Água filtrada bem gelada com rodelas de laranja.",
                    ),
                }
            ),
            "misto_vegetariano": MappingProxyType(
                {
                    "acompanhamentos_recomendados": (
                        "farofa",
                        "vinagrete",
                        "pao_de_alho",
                        "salada_verde",
                    ),
                    "opcoes_alcoolicas_18_mais": (
                        "Cerveja Witbier ou Weissbier (notas cítricas combinam com queijo coalho e legumes grelhados).",
                        "Vinho Rosé seco bem gelado ou Pinot Noir leve (versátil para carnes e vegetais).",
                    ),
                    "opcoes_sem_alcool": (
                        "Água saborizada com pepino, hortelã e limão-siciliano.",
                        "Suco de abacaxi com gengibre ou laranja com acerola.",
                        "Chá gelado de hibisco com frutas cítricas.",
                        "Cerveja de trigo 0,0% álcool.",
                    ),
                }
            ),
        }
    )
)


def _normalizar_chave(valor: str) -> str:
    """Normalizes accents, separators, and case for deterministic catalog lookups."""
    descomposto = unicodedata.normalize("NFKD", valor.strip().lower())
    sem_acentos = "".join(
        ch for ch in descomposto if unicodedata.category(ch) != "Mn"
    )
    for sep in ("/", "-", "_", ",", "."):
        sem_acentos = sem_acentos.replace(sep, " ")
    return " ".join(sem_acentos.split())


def _contem_pii_real(texto: str) -> bool:
    """Detects real PII or secrets using an internal [:512] O(1) scan bound (SEC-W2-01-01)."""
    amostra = texto[:MAX_PII_SCAN_LEN]
    return any(padrao.search(amostra) for padrao in _PII_PATTERNS)


# Backwards-compatible alias for cross-monorepo security audit scripts
_contiene_pii_real = _contem_pii_real


def _erro_pii_nao_permitido() -> dict[str, Any]:
    """Builds the standard PT-BR error payload when real PII or secrets are detected."""
    return {
        "estado": "error",
        "codigo_erro": "DADO_PESSOAL_NAO_PERMITIDO",
        "mensagem": (
            "Por segurança e privacidade, não informe dados pessoais reais (como CPF, "
            "CNPJ, telefone, e-mail, endereço, cartão ou chave PIX). Utilize apenas "
            "parâmetros anônimos ou uma referência sintética curta como DEMO-ANFITRIAO."
        ),
    }


def _resolver_perfil(perfil: str) -> str | None:
    """Resolves a Portuguese barbecue profile alias to its canonical key."""
    if not isinstance(perfil, str):
        return None
    limpo = perfil.strip()
    if not limpo or len(limpo) > MAX_INPUT_LEN:
        return None
    return _ALIAS_PERFIS.get(_normalizar_chave(limpo))


def _resolver_corte(corte: str) -> str | None:
    """Resolves a Portuguese cut/grill-item alias to its canonical key."""
    if not isinstance(corte, str):
        return None
    limpo = corte.strip()
    if not limpo or len(limpo) > MAX_INPUT_LEN:
        return None
    return _ALIAS_CORTES.get(_normalizar_chave(limpo))


def _erro_perfil_nao_reconhecido() -> dict[str, Any]:
    """Builds the standard PT-BR error payload for unsupported barbecue profiles."""
    return {
        "estado": "error",
        "codigo_erro": "PERFIL_NAO_RECONHECIDO",
        "mensagem": (
            "O perfil de churrasco informado não foi reconhecido. "
            "Escolha um dos perfis suportados."
        ),
        "perfis_disponiveis": list(PERFIS_DISPONIVEIS),
    }


def _erro_corte_nao_reconhecido() -> dict[str, Any]:
    """Builds the standard PT-BR error payload for unsupported barbecue cuts."""
    return {
        "estado": "error",
        "codigo_erro": "CORTE_NAO_RECONHECIDO",
        "mensagem": (
            "O corte ou item de grelha informado não foi encontrado no catálogo. "
            "Selecione um dos cortes disponíveis."
        ),
        "cortes_disponiveis": list(_CORTES_ORDEN),
    }


def _somar_minutos_horario(horario_hhmm: str, delta_minutos: int) -> str:
    """Applies a signed minute offset to an HH:MM time string cleanly without locale side effects."""
    horas, minutos = (int(parte) for parte in horario_hhmm.split(":"))
    total = (horas * 60 + minutos + delta_minutos) % (24 * 60)
    return f"{total // 60:02d}:{total % 60:02d}"


def calcular_lista_churrasco(
    adultos: int,
    criancas: int = 0,
    duracao_horas: int = 4,
    perfil: str = "tradicional",
) -> dict[str, Any]:
    """Calcula a lista simulada de compras para churrasco (carnes, carvão, gelo e bebidas).

    Args:
        adultos: Quantidade inteira de adultos (entre 1 e 100 inclusive).
        criancas: Quantidade inteira de crianças (entre 0 e 50 inclusive; padrão 0).
        duracao_horas: Duração estimada do churrasco em horas (inteiro entre 2 e 12; padrão 4).
        perfil: Perfil de churrasco em português. Valores canônicos exatos:
            "tradicional", "premium", "economico" ou "misto_vegetariano".

    Returns:
        Dicionário em português do Brasil com estimativa simulada de carnes em kg,
        itens de grelha, carvão em kg, sal grosso, gelo, pão de alho, acompanhamentos
        e bebidas, ou um erro estruturado (`estado == "error"`).
    """
    if isinstance(perfil, str) and _contem_pii_real(perfil):
        return _erro_pii_nao_permitido()

    if (
        isinstance(adultos, bool)
        or not isinstance(adultos, int)
        or not (MIN_ADULTOS <= adultos <= MAX_ADULTOS)
    ):
        return {
            "estado": "error",
            "codigo_erro": "ADULTOS_INVALIDO",
            "mensagem": (
                f"A quantidade de adultos deve ser um número inteiro entre "
                f"{MIN_ADULTOS} e {MAX_ADULTOS}."
            ),
        }

    if (
        isinstance(criancas, bool)
        or not isinstance(criancas, int)
        or not (MIN_CRIANCAS <= criancas <= MAX_CRIANCAS)
    ):
        return {
            "estado": "error",
            "codigo_erro": "CRIANCAS_INVALIDO",
            "mensagem": (
                f"A quantidade de crianças deve ser um número inteiro entre "
                f"{MIN_CRIANCAS} e {MAX_CRIANCAS}."
            ),
        }

    if (
        isinstance(duracao_horas, bool)
        or not isinstance(duracao_horas, int)
        or not (MIN_DURACAO_HORAS <= duracao_horas <= MAX_DURACAO_HORAS)
    ):
        return {
            "estado": "error",
            "codigo_erro": "DURACAO_INVALIDA",
            "mensagem": (
                f"A duração do churrasco deve ser um número inteiro entre "
                f"{MIN_DURACAO_HORAS} e {MAX_DURACAO_HORAS} horas."
            ),
        }

    perfil_key = _resolver_perfil(perfil)
    if perfil_key is None:
        return _erro_perfil_nao_reconhecido()

    fator_duracao = round(0.75 + (duracao_horas - MIN_DURACAO_HORAS) * 0.125, 3)

    if perfil_key == "misto_vegetariano":
        base_carnes_kg = ((adultos * 0.25) + (criancas * 0.12)) * fator_duracao
        base_veg_kg = ((adultos * 0.22) + (criancas * 0.10)) * fator_duracao
    else:
        base_carnes_kg = ((adultos * 0.45) + (criancas * 0.20)) * fator_duracao
        base_veg_kg = 0.0

    carnes_detalhe = [
        {
            "corte": corte_key,
            "nome_exibicao": CORTES_CATALOGO[corte_key]["nome_exibicao"],
            "quantidade_kg": round(base_carnes_kg * peso, 2),
        }
        for corte_key, peso in _DISTRIBUICAO_CARNES_PERFIL[perfil_key].items()
    ]
    total_carnes_kg = round(sum(item["quantidade_kg"] for item in carnes_detalhe), 2)

    itens_vegetarianos_grelha = (
        [
            {
                "corte": veg_key,
                "nome_exibicao": CORTES_CATALOGO[veg_key]["nome_exibicao"],
                "quantidade_kg": round(base_veg_kg * peso, 2),
            }
            for veg_key, peso in _DISTRIBUICAO_VEGETARIANA.items()
        ]
        if base_veg_kg > 0.0
        else []
    )
    total_vegetarianos_kg = round(
        sum(item["quantidade_kg"] for item in itens_vegetarianos_grelha), 2
    )
    total_grelha_kg = round(total_carnes_kg + total_vegetarianos_kg, 2)

    carvao_kg = round(max(2.0, total_grelha_kg * 1.25), 1)
    sal_grosso_kg = round(max(0.5, total_grelha_kg * 0.12), 2)
    gelo_kg = round(((adultos * 1.0) + (criancas * 0.4)) * fator_duracao, 1)
    pao_de_alho_unidades = math.ceil(
        ((adultos * 1.5) + (criancas * 1.0)) * fator_duracao
    )

    acompanhamentos = {
        "farofa_g": int(round(((adultos * 60) + (criancas * 30)) * fator_duracao)),
        "vinagrete_g": int(round(((adultos * 70) + (criancas * 25)) * fator_duracao)),
        "maionese_g": int(round(((adultos * 80) + (criancas * 40)) * fator_duracao)),
        "arroz_ou_salada_g": int(
            round(((adultos * 85) + (criancas * 40)) * fator_duracao)
        ),
    }

    bebidas = {
        "cerveja_ou_equivalente_adultos_litros": round(
            adultos * 1.2 * fator_duracao, 1
        ),
        "refrigerante_ou_suco_litros": round(
            ((adultos * 0.6) + (criancas * 0.8)) * fator_duracao, 1
        ),
        "agua_litros": round(
            ((adultos * 0.6) + (criancas * 0.5)) * fator_duracao, 1
        ),
        "aviso_consumo_responsavel": _AVISO_CONSUMO_RESPONSAVEL,
    }

    return {
        "estado": "ok",
        "perfil": perfil_key,
        "descricao_perfil": _PERFIS_DESCRICAO[perfil_key],
        "adultos": adultos,
        "criancas": criancas,
        "duracao_horas": duracao_horas,
        "fator_duracao": fator_duracao,
        "total_carnes_kg": total_carnes_kg,
        "carnes": carnes_detalhe,
        "itens_vegetarianos_grelha": itens_vegetarianos_grelha,
        "total_vegetarianos_kg": total_vegetarianos_kg,
        "carvao_kg": carvao_kg,
        "sal_grosso_kg": sal_grosso_kg,
        "gelo_kg": gelo_kg,
        "pao_de_alho_unidades": pao_de_alho_unidades,
        "acompanhamentos": acompanhamentos,
        "bebidas": bebidas,
        "perfis_disponiveis": list(PERFIS_DISPONIVEIS),
        "aviso_orientativo": _AVISO_ORIENTATIVO,
        "simulado": True,
    }


def consultar_cortes_e_pontos(corte: str = "") -> dict[str, Any]:
    """Consulta o catálogo e o guia técnico de brasa para cortes e itens de churrasco.

    Args:
        corte: Filtro opcional do corte ou item de grelha em português. Valores
            canônicos exatos: "picanha", "costela", "fraldinha", "maminha",
            "alcatra", "linguica_toscana", "coracao_frango", "pao_de_alho",
            "queijo_coalho" ou "legumes_grelhados". Se omitido (""), retorna
            os 10 itens do catálogo.

    Returns:
        Dicionário em português do Brasil com ponto recomendado, temperatura interna,
        sal e tempero, altura da grelha, tempo de brasa e tempo de descanso, ou um
        erro estruturado (`estado == "error"`).
    """
    if not isinstance(corte, str):
        return _erro_corte_nao_reconhecido()

    if _contem_pii_real(corte):
        return _erro_pii_nao_permitido()

    filtro_corte = ""
    if corte.strip():
        corte_key = _resolver_corte(corte)
        if corte_key is None:
            return _erro_corte_nao_reconhecido()
        filtro_corte = corte_key
        chaves_para_exibir: tuple[str, ...] = (corte_key,)
    else:
        chaves_para_exibir = _CORTES_ORDEN

    cortes_resultado = [
        {
            "codigo_corte": key,
            "nome_exibicao": CORTES_CATALOGO[key]["nome_exibicao"],
            "categoria": CORTES_CATALOGO[key]["categoria"],
            "ponto_recomendado": CORTES_CATALOGO[key]["ponto_recomendado"],
            "temperatura_interna_c": CORTES_CATALOGO[key]["temperatura_interna_c"],
            "sal_e_tempero": CORTES_CATALOGO[key]["sal_e_tempero"],
            "altura_grelha_cm": CORTES_CATALOGO[key]["altura_grelha_cm"],
            "tempo_brasa": CORTES_CATALOGO[key]["tempo_brasa"],
            "tempo_descanso_min": CORTES_CATALOGO[key]["tempo_descanso_min"],
            "dica_mestre": CORTES_CATALOGO[key]["dica_mestre"],
        }
        for key in chaves_para_exibir
    ]

    return {
        "estado": "ok",
        "filtro_corte": filtro_corte,
        "total_cortes": len(cortes_resultado),
        "cortes": cortes_resultado,
        "cortes_disponiveis": list(_CORTES_ORDEN),
        "aviso_orientativo": _AVISO_ORIENTATIVO,
        "simulado": True,
    }


def montar_cronograma_brasa(
    perfil: str,
    horario_inicio: str,
    referencia_anfitriao: str = "DEMO-ANFITRIAO",
) -> dict[str, Any]:
    """Monta um cronograma determinista de brasa com código CHUR-20261201-XXXX e segurança.

    Rejeita ativamente CPF, telefone, e-mail, endereço, dados bancários ou nomes
    pessoais fora do formato de referência sintética.

    Args:
        perfil: Perfil de churrasco em português. Valores canônicos exatos:
            "tradicional", "premium", "economico" ou "misto_vegetariano".
        horario_inicio: Horário previsto para início do serviço em formato HH:MM.
            Valores suportados: "11:00", "12:00", "13:00", "17:00", "18:00" ou "19:00".
        referencia_anfitriao: Identificador sintético curto sem dados pessoais reais
            (por exemplo, "DEMO-ANFITRIAO" ou "ANFITRIAO-01").

    Returns:
        Dicionário em português do Brasil com código determinista `CHUR-20261201-XXXX`,
        etapas horárias passo a passo e lembretes de segurança contra fogo, ou um
        erro estruturado (`estado == "error"`).
    """
    # Check PII BEFORE any format or catalog regex checks across all string inputs.
    for candidato in (perfil, horario_inicio, referencia_anfitriao):
        if isinstance(candidato, str) and _contem_pii_real(candidato):
            return _erro_pii_nao_permitido()

    perfil_key = _resolver_perfil(perfil)
    if perfil_key is None:
        return _erro_perfil_nao_reconhecido()

    if not isinstance(horario_inicio, str) or len(horario_inicio.strip()) > MAX_INPUT_LEN:
        return {
            "estado": "error",
            "codigo_erro": "FORMATO_HORARIO_INVALIDO",
            "mensagem": (
                "O formato do horário de início é inválido. "
                "Utilize o formato 24 horas HH:MM (por exemplo, 12:00)."
            ),
            "horarios_disponiveis": list(HORARIOS_INICIO_SUPORTADOS),
        }

    horario_limpo = horario_inicio.strip()
    if not _HORARIO_RE.match(horario_limpo):
        return {
            "estado": "error",
            "codigo_erro": "FORMATO_HORARIO_INVALIDO",
            "mensagem": (
                "O formato do horário de início é inválido. "
                "Utilize o formato 24 horas HH:MM (por exemplo, 12:00)."
            ),
            "horarios_disponiveis": list(HORARIOS_INICIO_SUPORTADOS),
        }

    if horario_limpo not in HORARIOS_INICIO_SUPORTADOS:
        return {
            "estado": "error",
            "codigo_erro": "HORARIO_NAO_SUPORTADO",
            "mensagem": (
                f"O horário {horario_limpo} não faz parte das janelas suportadas para "
                "o cronograma determinista de brasa. Escolha um dos horários disponíveis."
            ),
            "horarios_disponiveis": list(HORARIOS_INICIO_SUPORTADOS),
        }

    if not isinstance(referencia_anfitriao, str) or not referencia_anfitriao.strip():
        return {
            "estado": "error",
            "codigo_erro": "REFERENCIA_INVALIDA",
            "mensagem": (
                "A referência do anfitrião deve ser um identificador sintético curto "
                "(por exemplo, DEMO-ANFITRIAO ou ANFITRIAO-01), sem nomes pessoais reais."
            ),
        }

    ref_limpa = " ".join(referencia_anfitriao.strip().split())
    if len(ref_limpa) > MAX_REF_LEN or not _SYNTHETIC_REF_RE.match(ref_limpa):
        return {
            "estado": "error",
            "codigo_erro": "REFERENCIA_INVALIDA",
            "mensagem": (
                "A referência do anfitrião deve usar prefixo sintético válido "
                "(DEMO-, ANFITRIAO-, CHURRASCO-, FAMILIA-, TEST- ou REF-) com até "
                "40 caracteres e sem nomes pessoais reais."
            ),
        }

    ref_normalizada = ref_limpa.upper()
    chave_hash = (
        f"{perfil_key}|{horario_limpo}|{ref_normalizada}|{DATA_EVENTO_SINTETICA}"
    )
    sufixo = hashlib.sha256(chave_hash.encode("utf-8")).hexdigest()[:4].upper()
    codigo_plano = f"CHUR-{DATA_EVENTO_SINTETICA.replace('-', '')}-{sufixo}"

    if perfil_key == "premium":
        etapas = [
            {
                "horario": _somar_minutos_horario(horario_limpo, -90),
                "fase": "Acendimento da brasa",
                "acao": "Acender o carvão em pirâmide com acendedor sólido (nunca álcool líquido) até formar brasa cinza firme e sem labaredas.",
            },
            {
                "horario": _somar_minutos_horario(horario_limpo, -60),
                "fase": "Início da costela em fogo lento",
                "acao": "Posicionar a costela bovina a 45-60 cm da brasa média estável com o osso voltado para baixo.",
            },
            {
                "horario": _somar_minutos_horario(horario_limpo, 0),
                "fase": "Abertura e entradas",
                "acao": "Servir pão de alho na borda da grelha e abrir o primeiro lote de maminha fatiada contra as fibras.",
            },
            {
                "horario": _somar_minutos_horario(horario_limpo, 45),
                "fase": "Cortes nobres principais",
                "acao": "Selar picanha e fraldinha em brasa forte (15-25 cm), respeitando 5 minutos de descanso antes de fatiar.",
            },
            {
                "horario": _somar_minutos_horario(horario_limpo, 120),
                "fase": "Reposição lateral de carvão e finalização da costela",
                "acao": "Repor carvão nas laterais (nunca sobre a carne), retirar a costela para descansar 15 minutos e servir.",
            },
            {
                "horario": _somar_minutos_horario(horario_limpo, 210),
                "fase": "Encerramento seguro da churrasqueira",
                "acao": "Aguardar extinção completa das brasas ou abafar com segurança, mantendo crianças e animais afastados.",
            },
        ]
    elif perfil_key == "misto_vegetariano":
        etapas = [
            {
                "horario": _somar_minutos_horario(horario_limpo, -60),
                "fase": "Acendimento da brasa e divisão da grelha",
                "acao": "Acender o carvão com acendedor sólido e reservar uma zona limpa da grelha exclusiva para queijo coalho e legumes.",
            },
            {
                "horario": _somar_minutos_horario(horario_limpo, -20),
                "fase": "Pré-aquecimento e tempero de vegetais",
                "acao": "Pincelar azeite e ervas nos legumes fatiados (1,5 cm) e aquecer bem a grelha limpa.",
            },
            {
                "horario": _somar_minutos_horario(horario_limpo, 0),
                "fase": "Entradas mistas na brasa",
                "acao": "Assar queijo coalho (4-6 min) e pão de alho na borda da grelha para receber os convidados.",
            },
            {
                "horario": _somar_minutos_horario(horario_limpo, 35),
                "fase": "Legumes grelhados e cortes bovinos",
                "acao": "Grelhar legumes (8-14 min) na zona vegetariana e selar picanha e fraldinha com descanso de 5 minutos antes de fatiar.",
            },
            {
                "horario": _somar_minutos_horario(horario_limpo, 120),
                "fase": "Reposição de carvão e segunda rodada",
                "acao": "Repor carvão nas laterais para manter brasa uniforme para a segunda rodada de carnes e vegetais.",
            },
            {
                "horario": _somar_minutos_horario(horario_limpo, 210),
                "fase": "Encerramento seguro da churrasqueira",
                "acao": "Aguardar o resfriamento completo das brasas sem usar água sobre gordura quente.",
            },
        ]
    else:
        cortes_principais = (
            "picanha, alcatra e fraldinha"
            if perfil_key == "tradicional"
            else "alcatra e maminha"
        )
        etapas = [
            {
                "horario": _somar_minutos_horario(horario_limpo, -60),
                "fase": "Acendimento da brasa",
                "acao": "Acender o carvão em pirâmide com acendedor sólido (nunca álcool líquido) até formar brasa cinza uniforme.",
            },
            {
                "horario": _somar_minutos_horario(horario_limpo, -25),
                "fase": "Pré-aquecimento e linguiça toscana",
                "acao": "Limpar e aquecer a grelha e iniciar a linguiça toscana a 35-40 cm da brasa média (sem furar a tripa).",
            },
            {
                "horario": _somar_minutos_horario(horario_limpo, 0),
                "fase": "Abertura e petiscos",
                "acao": "Servir linguiça toscana, coração de frango (12-15 min) e pão de alho bem quentes.",
            },
            {
                "horario": _somar_minutos_horario(horario_limpo, 45),
                "fase": "Cortes principais na brasa forte",
                "acao": f"Selar {cortes_principais} em brasa forte, respeitando 5 minutos de descanso antes de fatiar contra as fibras.",
            },
            {
                "horario": _somar_minutos_horario(horario_limpo, 120),
                "fase": "Reposição lateral de carvão",
                "acao": "Repor carvão nas laterais da churrasqueira para manter temperatura estável para a segunda rodada.",
            },
            {
                "horario": _somar_minutos_horario(horario_limpo, 210),
                "fase": "Encerramento seguro da churrasqueira",
                "acao": "Aguardar extinção total das brasas com segurança, mantendo crianças e animais distantes.",
            },
        ]

    return {
        "estado": "confirmado",
        "codigo_plano": codigo_plano,
        "data_referencia_sintetica": DATA_EVENTO_SINTETICA,
        "perfil": perfil_key,
        "descricao_perfil": _PERFIS_DESCRICAO[perfil_key],
        "horario_inicio": horario_limpo,
        "referencia_anfitriao": ref_normalizada,
        "etapas": etapas,
        "lembretes_seguranca_fogo": list(_LEMBRETES_SEGURANCA_FOGO),
        "aviso_orientativo": _AVISO_ORIENTATIVO,
        "simulado": True,
    }


def consultar_acompanhamentos_e_harmonizacao(perfil: str = "") -> dict[str, Any]:
    """Consulta acompanhamentos clássicos de churrasco e harmonizações por perfil.

    Args:
        perfil: Filtro opcional de perfil de churrasco em português. Valores
            canônicos exatos: "tradicional", "premium", "economico" ou
            "misto_vegetariano". Se omitido (""), retorna o catálogo completo
            de acompanhamentos e harmonizações de todos os 4 perfis.

    Returns:
        Dicionário em português do Brasil com acompanhamentos (`farofa`,
        `vinagrete`, `maionese`, `arroz_carreteiro`, `pao_de_alho`,
        `salada_verde`), harmonizações alcoólicas (18+) e opções sem álcool
        com aviso de consumo responsável, ou um erro estruturado (`estado == "error"`).
    """
    if not isinstance(perfil, str):
        return _erro_perfil_nao_reconhecido()

    if _contem_pii_real(perfil):
        return _erro_pii_nao_permitido()

    filtro_perfil = ""
    if perfil.strip():
        perfil_key = _resolver_perfil(perfil)
        if perfil_key is None:
            return _erro_perfil_nao_reconhecido()
        filtro_perfil = perfil_key
        perfis_selecionados: tuple[str, ...] = (perfil_key,)
        acomp_chaves: tuple[str, ...] = HARMONIZACOES_PERFIL[perfil_key][
            "acompanhamentos_recomendados"
        ]
    else:
        perfis_selecionados = PERFIS_DISPONIVEIS
        acomp_chaves = _ACOMPANHAMENTOS_ORDEN

    acompanhamentos_resultado = [
        {
            "codigo_acompanhamento": key,
            "nome_exibicao": ACOMPANHAMENTOS_CATALOGO[key]["nome_exibicao"],
            "descricao": ACOMPANHAMENTOS_CATALOGO[key]["descricao"],
            "porcao_por_adulto_g": ACOMPANHAMENTOS_CATALOGO[key]["porcao_por_adulto_g"],
            "dica_preparo": ACOMPANHAMENTOS_CATALOGO[key]["dica_preparo"],
        }
        for key in acomp_chaves
    ]

    harmonizacoes_resultado = [
        {
            "perfil": key,
            "descricao_perfil": _PERFIS_DESCRICAO[key],
            "acompanhamentos_recomendados": list(
                HARMONIZACOES_PERFIL[key]["acompanhamentos_recomendados"]
            ),
            "opcoes_alcoolicas_18_mais": list(
                HARMONIZACOES_PERFIL[key]["opcoes_alcoolicas_18_mais"]
            ),
            "opcoes_sem_alcool": list(HARMONIZACOES_PERFIL[key]["opcoes_sem_alcool"]),
        }
        for key in perfis_selecionados
    ]

    return {
        "estado": "ok",
        "filtro_perfil": filtro_perfil,
        "total_acompanhamentos": len(acompanhamentos_resultado),
        "acompanhamentos": acompanhamentos_resultado,
        "harmonizacoes": harmonizacoes_resultado,
        "perfis_disponiveis": list(PERFIS_DISPONIVEIS),
        "aviso_consumo_responsavel": _AVISO_CONSUMO_RESPONSAVEL,
        "aviso_orientativo": _AVISO_ORIENTATIVO,
        "simulado": True,
    }
