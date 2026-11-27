# Política de segurança

## Relatando uma vulnerabilidade

**Não abra uma issue pública.** Use o recurso [Report a vulnerability](../../security/advisories/new) do GitHub (aba *Security* do repositório), que mantém o relato privado até a correção.

Inclua, se possível:
- descrição do problema e impacto;
- passos para reproduzir;
- versão ou commit afetado.

A resposta inicial deve sair em até 7 dias.

## Escopo

Interessam principalmente: bypass de autenticação ou de CSRF no painel, acesso a buscas e dados de outros usuários, XSS, vazamento de `SESSION_STRING`, `BOT_TOKEN` ou dados de login, e injeção de SQL.

## Boas práticas para quem hospeda

- Defina `SESSION_SECRET` com pelo menos 32 caracteres aleatórios.
- Sirva o painel só por HTTPS.
- Nunca exponha o `.env`, o banco (`data/`) ou a `SESSION_STRING`. Se a sessão vazar, encerre-a em *Configurações > Dispositivos* no Telegram e gere outra.
- Mantenha as dependências atualizadas (`requirements.txt`).
