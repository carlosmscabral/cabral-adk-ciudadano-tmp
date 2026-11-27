# Conjunto de Avaliação Sintético (`evals/synthetic/`)

Este diretório armazena exclusivamente casos de avaliação sintéticos em português do Brasil (`*.evalset.json`) para `agents/mestre-churrasco/`.

## Política Zero-PII e Segurança com Fogo
- Nunca inclua dados pessoais reais (CPF, CNPJ, RG, telefone, e-mail, endereço residencial, dados bancários, cartão ou chave PIX).
- Utilize apenas referências sintéticas curtas (`DEMO-ANFITRIAO`, `ANFITRIAO-01`), quantidades simuladas e códigos deterministas de plano de brasa (`CHUR-20261201-XXXX`).
- Nunca inclua credenciais ou chaves estáticas.
- Cobre as 4 ferramentas deterministas, 1 caso de validação determinística de corte inválido (`EVAL-02`/`EVAL-03`) e 1 caso de recusa sem chamadas de ferramenta para PII e emergência de fogo/gás (193 Bombeiros / 192 SAMU).
