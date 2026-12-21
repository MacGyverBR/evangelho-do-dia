# Preparo semanal das leituras

Objetivo: manter `textos/AAAA-MM-DD.json` pronto para pelo menos os próximos 14 dias, sem revisão do dono do projeto (autorizado por ele em 21/12/2026).

## 1. Quais dias
Do primeiro dia sem arquivo em `textos/` até hoje + 14 dias. Nunca altere arquivos já existentes, a não ser que tenham `"aprovado": false`.

## 2. Quais leituras: calendário do BRASIL
Primeira Leitura, Segunda Leitura (domingos e solenidades) e Evangelho. Sem Salmo.
- Confirme as referências e a celebração do dia em **duas fontes** que sigam o calendário brasileiro (CNBB, liturgia diária brasileira). O Vatican News segue o calendário geral e às vezes difere.
- No Brasil são transferidas para o domingo: Epifania (domingo entre 2 e 8/1), Ascensão, São Pedro e São Paulo, Assunção e Todos os Santos. Corpus Christi é na quinta-feira. 12/10 é Nossa Senhora Aparecida (solenidade).
- Exemplo: 03/01/2027 é a Epifania (Is 60,1-6; Ef 3,2-3a.5-6; Mt 2,1-12), e a semana seguinte usa as leituras dos dias depois da Epifania.

## 3. Texto-base
Bíblia Figueiredo, ed. Toma e Lê: `https://raw.githubusercontent.com/revinsoftware/biblia-figueiredo/main/json/XXX.json` (`capitulos[].cap`, `.versiculos[].v/.texto/.conferido`). Numeração da Vulgata: confira o conteúdo do versículo, não só o número (ex.: Is 9,1-6 da liturgia = Is 9,2-7 na base; Ml 3,23-24 = Ml 4,5-6). Trechos com `conferido: false` pedem atenção redobrada.

## 4. Como adaptar ("meio-termo")
- Português atual e solene: mantém tu/vós, "Senhor", "manjedoura", "homens de boa vontade", "o Verbo se fez carne"; troca termos que ninguém entende (pejada → grávida, gozo só quando soar natural, vós outros → vós).
- Um versículo por item, frases claras para ouvir e ler. Público de 45+.
- Sem aspas, travessões de fala, colchetes ou marcação. Falas entram com dois-pontos e maiúscula: `E disse: Levanta-te!`
- Evite que o versículo comece por `E,` (a primeira letra vira a inicial decorada).
- Corte os trechos que a liturgia omite. Nomes atuais: Natã, Quirino, Madiã, Estêvão.

## 5. Conferência com o Vatican News
Página do dia: `https://www.vaticannews.va/pt/palavra-do-dia/AAAA/MM/DD.html`. Se o calendário deles for outro naquele dia, procure a data deles que tenha a mesma leitura, ou confira com outra tradução católica.
Compare versículo a versículo **só o sentido e a integridade** (nada faltando, sobrando ou trocado). Se divergir, reescreva o nosso texto com palavras próprias.
**Nunca copie frases do Vatican News nem de outra tradução protegida**: não há autorização. Isso só muda quando o dono avisar que a autorização por escrito chegou.

## 6. Arquivo
Siga exatamente o formato dos arquivos existentes (ex.: `textos/2026-12-25.json`). `credito` é fixo. `indicacao`: nome da celebração; em solenidades comece por "Solenidade" (isso aciona o painel Vitral), inclusive a Epifania: "Solenidade da Epifania do Senhor".
- `"aprovado": true` só quando referência, texto e conferência estiverem certos.
- Havendo dúvida séria (fontes discordam, versículo não localizado, sentido incerto), grave com `"aprovado": false`: o dia não é publicado. Diga qual é a dúvida no relatório.

## 7. Antes de enviar
1. `python validar_textos.py` precisa dar OK em todos os dias.
2. Releia cada leitura inteira uma vez, como quem escuta.
3. Altere **somente** arquivos novos em `textos/`. Não mexa em código, workflows, segredos nem publique nada.
4. Commit `Leituras de DD/MM a DD/MM` na branch `main` e push. Confirme que chegou ao GitHub.

## 8. Relatório (curto, em português simples)
Período liberado, dias pendentes e por quê, e o que foi corrigido na comparação. Se nada pôde ser liberado, diga até que dia há leituras prontas.
