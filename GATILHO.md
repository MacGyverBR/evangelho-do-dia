# Gatilho externo (cron-job.org)

O agendador do GitHub atrasa ou não dispara. O cron-job.org, gratuito, chama o GitHub na hora certa.

## 1. Chave do GitHub
GitHub → Settings → Developer settings → Fine-grained tokens → Generate new token
- Repository access: **Only select repositories** → `evangelho-do-dia`
- Permissions → Repository → **Actions: Read and write** (nenhuma outra)
- Validade: até 1 ano. Anote a data: quando vencer, os posts param.

A chave fica guardada no cron-job.org. Com essa permissão ela só mexe nas automações deste repositório.

## 2. Tarefa no cron-job.org (Create cronjob)
- URL: `https://api.github.com/repos/MacGyverBR/evangelho-do-dia/actions/workflows/publicar.yml/dispatches`
- Horário: todo dia, **00:05**, fuso **America/Sao_Paulo**
- Request method: **POST**
- Headers:
  - `Authorization`: `Bearer SUA_CHAVE`
  - `Accept`: `application/vnd.github+json`
  - `Content-Type`: `application/json`
- Request body (com `"true"` só simula; troque para `"false"` para publicar):

```json
{"ref":"main","inputs":{"secao":"agenda","simular":"true"}}
```

- Ative o aviso por e-mail em caso de falha.

Crie uma segunda tarefa igual às **05:07**: é a repescagem, que publica só o que tiver faltado.

## 3. Teste
Use **Test run**. Uma resposta 2xx significa que o GitHub aceitou; a execução aparece na aba Actions.
