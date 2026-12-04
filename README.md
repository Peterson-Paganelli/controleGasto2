# Controle de Gasto Pessoal (CGP)

## Cadastros financeiros

Após entrar, a **Visão geral** mostra o saldo mensal e os gráficos. O menu superior
abre páginas próprias para **Entradas**, **Gastos**, **Contas bancárias**, **Cartões**,
**Despesas recorrentes**, **Importação**, **Agenda** e **Avisos de vencimento**.
Cada página de cadastro tem um formulário e a lista dos registros salvos. Nos gastos, também é
possível editar e excluir (com confirmação).

- Entradas: descrição, valor e data; conta e cartão são opcionais.
- Gastos: descrição, valor, data e categoria; vencimento, conta e cartão são opcionais.
- Contas: banco, agência e número. A mesma agência/número não se repete para o mesmo usuário.
- Cartões: nome, fechamento entre 1 e 31 e conta opcional. O fechamento é informativo.

As APIs `GET/POST /entradas`, `GET/POST /contas` e `GET/POST /cartoes` exigem
o token do login. O CRUD `/gastos` inclui os novos campos. Conta e cartão vinculados
devem pertencer ao usuário autenticado; essa regra também é garantida no banco.
A migration `003_lancamentos_contas_cartoes.sql` é aplicada automaticamente,
preservando gastos existentes com categoria **Outros**.

Os testes de backend estão em `backend/tests/test_financeiro.py`; os fluxos de
interface, em `frontend/e2e/financeiro.spec.mjs` (360 px e desktop).
Use os comandos de testes abaixo, com um banco separado terminado em `_test`.
Para executar os E2E, inicie `docker compose -f compose.testes.yaml up --build -d`
e execute `pnpm test:e2e` em `frontend/`. O navegador Chromium do Playwright deve
estar instalado (`pnpm exec playwright install chromium`).

## Como iniciar

1. Instale o Docker Desktop e deixe-o aberto.
2. Na pasta do projeto, execute:

   ```sh
   docker compose up --build
   ```

Abra o frontend em <http://localhost:5173>. A API fica em <http://localhost:8000> e sua documentação em <http://localhost:8000/docs>. Para conferir se o backend responde, abra <http://localhost:8000/health>; a resposta esperada é `{"status":"ok"}`.

Para parar os serviços, pressione `Ctrl+C` e execute `docker compose down`. Os dados do PostgreSQL continuam salvos no volume `postgres_data`.

## Organização

- `frontend/`: interface React e TypeScript.
- `backend/app/`: API FastAPI.
- `compose.yaml`: inicialização dos três serviços.
- `.env.example`: valores que podem ser personalizados em um arquivo `.env`. Os padrões do Compose são apenas para desenvolvimento local; `.env` não entra no Git.

As mudanças em `frontend/src/` e `backend/app/` são recarregadas automaticamente. Ao alterar dependências ou arquivos de configuração, execute `docker compose up --build` novamente.

A API se conecta ao PostgreSQL e aplica as migrations automaticamente na inicialização.
`/health` verifica também a conexão com o banco e retorna HTTP 503 se ele estiver indisponível.

## Banco de dados

- `dados_pessoal`: ID, nome, CPF, telefone, e-mail e hash da senha. CPF, telefone e e-mail são únicos.
- `tabela_gastos`: ID, usuário, valor, data e descrição. A chave estrangeira vincula o gasto ao usuário.
- `schema_migrations`: registra as migrations já aplicadas.
- `sessoes`: sessões ativas, criadas no login e removidas no logout (migration `002_sessoes.sql`).
- `p_criacaodeconta`: cadastra o usuário, normaliza o e-mail e gera o hash bcrypt com `pgcrypto`.
- `validador_senhaeemail`: retorna `true` ou `false` ao verificar as credenciais.
- `p_adicaotabelagastos`: adiciona um gasto.
- `p_excluirtabelagastos`: exclui um gasto somente quando o ID do usuário corresponde ao dono.

Os valores usam `numeric(14, 2)` e devem ser positivos. Os campos são obrigatórios;
o CPF deve ter 11 dígitos, sem pontuação. As senhas devem ter entre 1 e 72 bytes
(limite do bcrypt; caracteres acentuados podem ocupar mais de um byte).

Para aplicar a estrutura, inclusive em um volume PostgreSQL existente:

```sh
docker compose up -d --build db backend
```

A migration é executada em uma transação e registrada uma única vez. Reiniciar a API
não recria as tabelas nem apaga dados. Para mudanças futuras, adicione outro arquivo
SQL numerado em `backend/migrations/`, sem editar migrations já aplicadas.

O backup e os cadastros de exemplo do ZIP não são importados. As rotinas estão
disponíveis no banco. Os endpoints de cadastro (`POST /cadastro`) e login (`POST /login`) já estão implementados;
As telas de cadastro e login estão integradas. O CRUD de gastos, inicialmente usado
para testar isolamento (S1-06), agora tem interface com categoria e vencimento opcional.
As rotinas usam `dados_pessoal`. Tabelas de versões anteriores, como `users` e
`alembic_version`, são preservadas caso existam no volume, mas não são sincronizadas
com a nova estrutura.

Exemplo para executar com `docker compose exec db psql -U cgp -d cgp`
(ajuste usuário e banco se personalizou o `.env`):

```sql
BEGIN;
CALL p_criacaodeconta('Usuário de teste', '12345678901', '47900000001',
                     'teste@example.com', 'senha-de-teste');
SELECT validador_senhaeemail('TESTE@EXAMPLE.COM', 'senha-de-teste');
SELECT id_dadopessoal, nome, email FROM dados_pessoal;
-- Use o ID retornado na chamada abaixo.
-- CALL p_adicaotabelagastos(1, 19.90, CURRENT_DATE, 'Almoço');
ROLLBACK;
```

## Cadastro (S1-03)

`POST /cadastro` recebe JSON com `nome`, `cpf`, `telefone`, `email` e `senha`, gera
o hash pelo componente `gerar_hash` de S1-04 (bcrypt com custo 12) e salva o usuário.

Validações: nome obrigatório; CPF com 11 dígitos (pontos e traço são removidos);
telefone com 10 a 13 dígitos; e-mail válido (normalizado em minúsculas); senha com
no mínimo 8 caracteres e no máximo 72 bytes.

Respostas:

- `201` com `{"id", "nome", "email"}` (nunca a senha nem o hash);
- `422` para dados inválidos;
- `409` para e-mail, CPF ou telefone já cadastrados.

Os erros vêm no formato `{"detail": [{"campo": "email", "mensagem": "E-mail já cadastrado."}]}`.

```sh
curl -X POST http://localhost:8000/cadastro -H "Content-Type: application/json" \
  -d '{"nome":"Maria","cpf":"12345678901","telefone":"47900000001","email":"maria@example.com","senha":"senha-de-teste"}'
```

## Senhas com BCrypt (S1-04)

`backend/app/senhas.py` oferece `gerar_hash(senha)`, `verificar_senha(senha, hash)` e
`custo_do_hash(hash)`. O cálculo usa o pgcrypto do PostgreSQL, o mesmo das procedures
`p_criacaodeconta` e `validador_senhaeemail`, com custo 12 por padrão. Custo abaixo de 10
é recusado, e senhas devem ter de 1 a 72 bytes. O banco também impede gravar senha em
texto puro: a coluna `dados_pessoal.senha` só aceita hashes BCrypt.

## Login e rotas protegidas (S1-05)

`POST /login` recebe `email` e `senha` em JSON, verifica a senha pelo componente
BCrypt e retorna `{"access_token": "...", "token_type": "bearer"}`.
E-mail ou senha incorretos retornam `401` com a mensagem `E-mail ou senha inválidos.`.

O token JWT vale por 30 minutos. Envie `Authorization: Bearer <access_token>`
para acessar `GET /me`, que retorna apenas `id`, `nome` e `email` do usuário autenticado.
Token ausente, inválido, expirado ou de usuário removido retorna `401`.
Para proteger novas rotas, use `Depends(usuario_autenticado)` de `app.auth`.

```sh
curl -X POST http://localhost:8000/login -H "Content-Type: application/json" \
  -d '{"email":"maria@example.com","senha":"senha-de-teste"}'
curl http://localhost:8000/me -H "Authorization: Bearer <access_token>"
```

Configure `JWT_SECRET` no `.env` com uma chave aleatória de pelo menos 32 bytes
para manter os tokens após reiniciar e compartilhar a chave entre instâncias.
Você pode gerar uma com `python -c "import secrets; print(secrets.token_hex(32))"`.
Sem essa variável, a API gera uma chave temporária a cada inicialização.

## Isolamento de dados por usuário (S1-06)

`/gastos` é o recurso usado nesta sprint para aplicar a identidade autenticada às
consultas e operações financeiras. Todas as rotas exigem `Authorization: Bearer <access_token>`;
sem token válido a resposta é `401`.

- `GET /gastos`: lista os gastos do usuário autenticado.
- `POST /gastos`: cria um gasto (`valor`, `data` e `descricao`). O dono é sempre o usuário do token.
- `GET /gastos/{id}`: visualiza um gasto.
- `PUT /gastos/{id}`: altera um gasto.
- `DELETE /gastos/{id}`: exclui um gasto (`204`).

O `valor` é um número positivo com no máximo 2 casas decimais e é devolvido como texto
(`"19.90"`). A `data` usa o formato `AAAA-MM-DD`.

O isolamento é feito nas próprias consultas SQL, que sempre filtram por
`id_dadospessoal` do usuário do token. Se o usuário A tentar acessar, alterar ou excluir
um registro do usuário B, a API responde `404` (a mesma resposta de um registro inexistente),
sem revelar que o registro existe. O dono nunca é lido do corpo nem da URL.

Para novos recursos com dados por usuário, adicione as rotas ao router (ou use
`Depends(usuario_autenticado)`) e filtre toda consulta pelo ID do usuário autenticado.

`tests/test_gastos_isolamento.py` valida o isolamento com dois usuários, usando banco e
autenticação reais (execute pelo comando de testes abaixo, no banco `cgp_test`).

## Formulários de cadastro e login (S1-07)

Em `http://localhost:5173`, use **Criar conta** para cadastrar nome, CPF, telefone,
e-mail e senha. Após o cadastro, a tela pede o login e mantém o e-mail preenchido.
Ao entrar, a interface consulta `/me` com o token e mostra o nome e o e-mail da conta.
O botão **Sair da conta** encerra a sessão na API e retorna ao login.

Os campos obrigatórios, e-mail, CPF, telefone e tamanho da senha são validados.
Erros de cadastro, credenciais e conexão aparecem na tela, sem mostrar respostas
internas, senha, hash ou token. O token fica apenas na memória: recarregar a página
exige um novo login.

As chamadas usam `/api`, encaminhado pelo proxy do Vite para o backend. No Docker,
`API_URL` já aponta para `http://backend:8000`. Fora do Docker, o padrão é
`http://localhost:8000`; rode o frontend com `pnpm install` e `pnpm dev` dentro de
`frontend/` (ou os comandos equivalentes do npm).
Para conferir o frontend, execute `pnpm test` e `pnpm build` nessa pasta.
Os testes da comunicação com a API usam respostas simuladas.

## Área interna e logout (S1-08)

O frontend tem as rotas públicas `/login` e `/cadastro`. O menu da área interna
abre a visão geral em `/app` e as demais páginas em rotas como `/app/gastos`.
Visitantes são direcionados ao login. Antes de exibir os dados, a interface confirma a sessão em `/me`.

`POST /logout`, com `Authorization: Bearer <access_token>`, remove a sessão do
banco e retorna `204`, sem corpo. O token dessa sessão passa a ser rejeitado com
`401`, mesmo que ainda não tenha expirado. Outros logins da mesma conta continuam
válidos. Cada token contém um identificador de sessão (`jti`).

Após sair, abrir `/app` ou usar o botão Voltar não libera a área interna.
O token continua apenas na memória; recarregar a página exige novo login.
Se a API falhar durante o logout, a interface informa o erro e permite tentar
novamente, sem indicar que a sessão foi encerrada.

## Responsividade (S1-09)

As telas de cadastro, login e área interna funcionam de 360 px (celular) até desktop:

- **Celular (até 480 px):** uma coluna, botões na largura toda e margens menores.
- **Tablet (768 px ou mais):** mais espaço interno nos cartões.
- No **desktop**, o menu superior permanece visível e os formulários de cadastro ficam ao lado dos registros.
- Campos, botões e o link do menu têm no mínimo 44 px de altura para facilitar o toque.
- Nomes e e-mails longos quebram linha em vez de estourar a tela, e não há rolagem horizontal.
- Os tamanhos usam `rem`, então o layout também se mantém com o texto ampliado no navegador.

Para conferir manualmente, abra `http://localhost:5173`, pressione F12 e ative o modo de
dispositivo (Ctrl+Shift+M). Teste as três telas em 360 px, 768 px e em tela cheia: não deve
aparecer barra de rolagem horizontal, e todos os campos e botões devem estar visíveis.
Repita ampliando o texto do navegador (Ctrl e +) até 200%.

## Testes de autenticação e segurança (S1-10)

`backend/tests/test_integracao_seguranca.py` testa a API de verdade (TestClient) com o
PostgreSQL de teste, sem simular banco nem senhas. Cobertura por critério do card:

| Critério | Onde é testado |
| --- | --- |
| Cadastro duplicado é rejeitado | `test_cadastro_duplicado_e_rejeitado` (e-mail, CPF e telefone, com `409`) |
| Senha incorreta é rejeitada | `test_senha_incorreta_e_rejeitada_sem_revelar_se_o_email_existe` |
| BCrypt | `test_senha_e_gravada_somente_como_hash_bcrypt_com_custo_minimo` e `test_senhas.py` |
| Acesso sem autenticação | `test_toda_rota_exige_autenticacao_exceto_as_publicas` |
| Acesso a dados de outro usuário | `test_acesso_aos_dados_de_outro_usuario_e_rejeitado` e `test_gastos_isolamento.py` |

Também verificam: tokens adulterados, assinados com outra chave, com algoritmo `none` ou de
outra sessão; sessão expirada e usuário removido; logout; senha de 73 bytes não aceita por
truncamento do bcrypt; textos com SQL tratados como dados; e respostas e erros que nunca
repetem a senha nem o hash.

`test_toda_rota_exige_autenticacao_exceto_as_publicas` percorre todas as rotas da API,
incluindo routers aninhados e seus prefixos, com `iter_route_contexts`. Se você
criar uma rota nova sem `Depends(usuario_autenticado)`, ele falha. Rotas públicas de
propósito precisam ser listadas em `ROTAS_PUBLICAS` no próprio teste.

Para executar todos os testes do backend (inclui os desta seção):

```sh
docker compose run --rm -e POSTGRES_DB=cgp_test backend python -m unittest discover -s tests -v
```

Ainda não existe e, portanto, não é testado: limite de tentativas de login (proteção contra
força bruta) e renovação de token.

## Testes do banco

Os testes usam um banco separado com nome terminado em `_test` e removem os
cadastros e gastos criados ao fim de cada teste. Com os serviços iniciados e os valores
padrão de desenvolvimento:

```sh
docker compose exec db createdb -U cgp cgp_test
docker compose run --rm -e POSTGRES_DB=cgp_test backend python -m unittest discover -s tests -v
```

Crie `cgp_test` apenas na primeira execução. Os testes verificam reaplicação das
migrations, cadastro (banco e endpoint), hash BCrypt e validação de senha, unicidade, chave estrangeira,
valores monetários, exclusão por dono e saúde da conexão.
Os testes HTTP de login usam banco simulado e podem rodar sem PostgreSQL:
`python -m unittest discover -s tests -p test_login.py -v` (dentro de `backend/`,
com as dependências de `requirements.txt` instaladas).

## Entrega das sprints 2 a 4

| Cartão | Entrega e validação |
| --- | --- |
| S2-05 | Cadastro e consulta de despesas recorrentes. O lançamento mantém a regra de origem, o valor e a categoria. O vencimento usa o último dia quando o mês é mais curto. |
| S2-06 | Integração de entradas, gastos, contas, cartões e recorrências com validação de vínculos, isolamento e autenticação. |
| S3-01 | Importação de CSV e OFX até 5 MiB, com validação do lote antes de gravar e deduplicação por usuário. |
| S3-02 | Saldo mensal pela data do lançamento, com totais monetários exatos e atualização após mudanças. |
| S3-03 | Gráficos de gastos por categoria e de entradas e gastos em 12 meses, com estados vazios e erros. |
| S3-04 | Consultas autenticadas contra uma base de 10 mil gastos por usuário. |
| S3-05 | Medição da importação de arquivos CSV e OFX no limite de tamanho. |
| S3-06 | Fluxo de importação, saldo e gráficos validado em 360 px e desktop. |
| S4-01 | Agenda mensal pela data de vencimento, incluindo projeções das recorrências. |
| S4-02 | Avisos no aplicativo, processados a cada minuto e exibidos na área autenticada. |
| S4-03 | Antecedência salva por usuário, em dias inteiros, com padrão e mínimo de 3 dias. |
| S4-04 | Monitor de disponibilidade com amostragem a cada minuto e meta mensal de 95%. |
| S4-05 | Teste de carga de consultas simultâneas com 100 sessões autenticadas. |
| S4-06 | Backup automático a cada 24 horas e restauração conferida em banco de teste. |
| S4-07 | Testes de ajuste de antecedência, virada de ano, reprogramação, isolamento e idempotência. |
| S4-08 | Regressão das quatro sprints e instruções de execução e operação. |

As listas de lançamentos são paginadas e ordenadas por data. O CSV aceita cabeçalho com data, descrição
e valor, separador vírgula, ponto e vírgula ou tabulação e datas em AAAA-MM-DD ou DD/MM/AAAA.
O importador pula linhas que correspondam a um gasto manual do mesmo usuário, na mesma data e com o mesmo valor.
No OFX, débitos entram como gastos e créditos são contabilizados como ignorados.
Consulte a [especificação bancária OFX](https://financialdataexchange.org/wp-content/uploads/2025/12/OFX-Banking-Specification-v2.3.pdf).

A data de disparo do aviso é calculada a partir do vencimento no fuso de Brasília. A rotina automática aplica
a preferência aos avisos pendentes, atualiza o agendamento ao mudar o vencimento e evita repetir o aviso
já processado para o mesmo gasto e vencimento. A agenda usa o valor gravado quando já existe um lançamento.

### Testes e desempenho

O Compose de testes usa um banco separado. No exemplo abaixo, a chave é gerada para a execução local.

```sh
export JWT_SECRET_TESTES="$(openssl rand -hex 32)"
docker compose -f compose.testes.yaml up -d --build
docker compose -f compose.testes.yaml exec backend python -m unittest discover -s tests -v
docker compose -f compose.testes.yaml exec backend python -m tests.medir_desempenho --url http://127.0.0.1:8000

cd frontend
npm ci
npx playwright install chromium
npm test
npm run test:e2e
```

Use Node 22.22 ou mais recente. O teste de carga valida conteúdo, isolamento e latência máxima.
Ele cria dados temporários no banco de teste e verifica arquivos de exatamente 5.242.880 bytes.
O navegador usa por padrão `http://127.0.0.1:55173`. Se a porta estiver ocupada, configure
`CGP_TEST_FRONTEND_PORT` no Compose e passe a URL correspondente em `E2E_BASE_URL`.
A porta da API de teste pode ser ajustada com `CGP_TEST_API_PORT`.

### Evidências da validação local

Executado em 1 de dezembro de 2026 no Windows 10, Intel Core i5-11400F,
Python 3.12.16 e PostgreSQL 17.5. Passaram 64 testes no backend, 8 testes da API do
frontend e 6 testes Playwright em 360 px e 1.440 px.

| Validação | Volume | Resultado |
| --- | --- | ---: |
| Consulta integral de gastos | 10.000 registros | 0,2202 s |
| Gastos paginados | 100 sessões simultâneas, 10.000 gastos por usuário | até 0,7384 s |
| Entradas paginadas | 100 sessões simultâneas, 10.000 gastos por usuário | até 0,7388 s |
| Resumo financeiro | 100 sessões simultâneas, 10.000 gastos por usuário | até 1,0192 s |
| Importação CSV | 5 MiB, 28.096 registros | 1,7725 s |
| Importação OFX | 5 MiB, 22.548 registros | 1,3976 s |

### Monitoramento

`docker compose up --build -d` inicia o monitor. Ele consulta `/health` pelo frontend e registra o
resultado em SQLite no volume `monitor_data`. Em implantação, `MONITOR_URL` pode apontar para o
endpoint exposto do ambiente. O relatório divide os minutos disponíveis pelos minutos observados no
fuso de Brasília. Respostas inválidas, manutenção e amostras ausentes contam como indisponibilidade.

```sh
docker compose logs monitor
docker compose exec monitor python /ops/monitor.py --relatorio AAAA-MM --historico
```

### Backup e restauração

O serviço `backup` usa as configurações PostgreSQL do Compose, grava os arquivos `.dump` no volume
`backups` e registra o resultado no log. Após o primeiro backup, aguarda 24 horas desde o último arquivo
válido. Em caso de falha, registra o erro e tenta de novo depois de um minuto.

```sh
docker compose logs backup
docker compose exec backup sh /ops/backup.sh --agora
docker compose exec backup ls -1 /backups
docker compose exec backup createdb cgp_restauracao_test
docker compose exec backup pg_restore --exit-on-error --dbname=cgp_restauracao_test /backups/ARQUIVO.dump
docker compose exec backup psql --dbname=cgp_restauracao_test -c 'SELECT count(*) FROM public.tabela_gastos;'
```

O procedimento de validação simulou um backup vencido, observou a geração automática,
induziu uma falha de conexão e restaurou R$ 123,45 em um banco isolado. O teste do monitor
registrou indisponibilidade e recuperação do ambiente Compose. A aferição da meta de 95%
continua mensalmente após implantação.

As tarefas estão no [quadro Trello](https://trello.com/b/EQFx2d39/controle-de-gasto-pessoal-cgp).
