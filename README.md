# Evangelho do Dia → Instagram (custo zero)

Publica todo dia, no @evangelhododiabrasil, carrosséis com a **Primeira Leitura**,
a **Segunda Leitura** (domingos e solenidades) e o **Evangelho**, um versículo por card,
extraídos de `vaticannews.va/pt/palavra-do-dia/AAAA/MM/DD.html`.

## Como funciona

```
GitHub Actions (cron) ─► liturgia.py  baixa a página do dia e separa os versículos
                       ─► cards.py     gera JPEGs 1080×1350 (capa + versículos + encerramento)
                       ─► main.py      envia as imagens para a branch "imagens" (URL pública)
                       ─► instagram.py publica o carrossel pela API oficial
                       ─► estado/publicados.json evita publicar duas vezes
```

| Horário (Brasília) | O que publica |
|---|---|
| 00:05 | Primeira Leitura |
| 00:15 | Salmo Responsorial |
| 00:25 | Segunda Leitura (se houver) |
| 00:35 | Evangelho |
| 05:07 e 08:07 | Repescagem do que tiver falhado |

Os horários ficam em `.github/workflows/publicar.yml` (em UTC, ou seja, +3h).
Carrossel: até 10 cards; quando há mais versículos, eles são agrupados.

## Testar no computador

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python main.py gerar                 # hoje
.\.venv\Scripts\python main.py gerar --data 2026-12-08
```

Os cards e a legenda ficam em `saida/AAAA-MM-DD/<seção>/`.

## Configuração (uma vez)

1. **Instagram profissional**: Configurações → Tipo de conta → mudar para conta profissional (Criador ou Empresa).
2. **App na Meta** (developers.facebook.com → Meus apps → Criar app → caso de uso
   "Gerenciar mensagens e conteúdo no Instagram"):
   - Em *Instagram → Configuração da API com login do Instagram*, adicione a conta
     @evangelhododiabrasil e clique em **Gerar token**. Esse token já é de longa duração (60 dias).
   - Não precisa de revisão do app (App Review) para publicar na própria conta.
3. **GitHub**: crie um repositório **público** (a branch `imagens` precisa ser pública para o
   Instagram baixar as fotos; o Actions é ilimitado em repositórios públicos) e envie esta pasta.
4. Em *Settings → Secrets and variables → Actions*, crie:
   - `IG_TOKEN`: o token gerado no passo 2.
   - `GH_PAT` (opcional, para renovar o token sozinho): token *fine-grained* do GitHub,
     só para este repositório, com permissão **Secrets: Read and write**.
5. Em *Actions → Publicar no Instagram → Run workflow*, rode com **simular** marcado
   (baixe os cards em *Artifacts* para conferir) e depois sem simular.

## Arquivos

- `liturgia.py`: extração e limpeza do texto
- `cards.py`: layout dos cards (cores e fontes em `TEMA`)
- `instagram.py`: chamadas à API
- `main.py`: legenda, hospedagem das imagens e orquestração
- `fontes/`: Crimson Text (licença OFL, gratuita)

## Observações

- **Direitos**: o texto litúrgico e o site têm direitos autorais (© Dicasterium pro
  Communicatione; a tradução litúrgica no Brasil costuma ser da CNBB). Os posts citam a fonte, mas o
  ideal é pedir autorização.
- O Salmo responsorial não está na página do Vatican News.
- Próximos passos: layout definitivo (`TEMA` em `cards.py`) e narração gratuita com Piper TTS + ffmpeg → Reels.
