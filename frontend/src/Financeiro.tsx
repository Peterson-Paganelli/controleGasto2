import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, ErroApi } from './api'
import { dataFormatada, dinheiro } from './formatacao'
import Importacao from './Importacao'
import Resumo from './Resumo'
import { Agenda, Avisos, type Aviso } from './Prazos'

type Conta = { id: number; banco: string; agencia: string; numero: string }
type Cartao = { id: number; nome: string; dia_fechamento: number; conta_id: number | null }
type Lancamento = {
  id: number; descricao: string; valor: string; data: string
  categoria?: string; vencimento?: string | null; conta_id: number | null; cartao_id: number | null
  origem?: 'manual' | 'importado' | 'recorrente'
}
type Recorrencia = {
  id: number; descricao: string; valor: string; categoria: string; primeiro_vencimento: string
}
type Aba = 'entradas' | 'gastos' | 'contas' | 'cartoes' | 'recorrencias' | 'importacao' | 'resumo' | 'agenda' | 'avisos'
type Props = { token: string; aoEncerrar: (mensagem: string) => void }
const POR_PAGINA = 50
const rotaPaginada = (rota: string, pagina: number) =>
  '/' + rota + '?limite=' + (POR_PAGINA + 1) + '&deslocamento=' + pagina * POR_PAGINA
const titulos: Record<Aba, string> = {
  entradas: 'Entradas', gastos: 'Gastos', contas: 'Contas bancárias', cartoes: 'Cartões',
  recorrencias: 'Despesas recorrentes', importacao: 'Importação', resumo: 'Resumo financeiro',
  agenda: 'Agenda', avisos: 'Avisos de vencimento',
}

export default function Financeiro({ token, aoEncerrar }: Props) {
  const [aba, setAba] = useState<Aba>('entradas')
  const [contas, setContas] = useState<Conta[]>([])
  const [cartoes, setCartoes] = useState<Cartao[]>([])
  const [entradas, setEntradas] = useState<Lancamento[]>([])
  const [paginas, setPaginas] = useState({ entradas: 0, gastos: 0 })
  const [gastos, setGastos] = useState<Lancamento[]>([])
  const [recorrencias, setRecorrencias] = useState<Recorrencia[]>([])
  const [edicao, setEdicao] = useState<Lancamento | null>(null)
  const [carregando, setCarregando] = useState(true)
  const [salvando, setSalvando] = useState(false)
  const [erro, setErro] = useState('')
  const [sucesso, setSucesso] = useState('')
  const [atualizacao, setAtualizacao] = useState(0)
  const [avisos, setAvisos] = useState<Aviso[] | null>(null)
  const headers = { Authorization: `Bearer ${token}` }

  const mostrarErro = useCallback((falha: unknown) => {
    if (falha instanceof ErroApi && falha.status === 401) {
      aoEncerrar('Sua sessão expirou. Entre novamente.')
    } else {
      setErro(falha instanceof Error ? falha.message : 'Não foi possível concluir a operação.')
    }
  }, [aoEncerrar])

  useEffect(() => {
    let ativo = true
    setCarregando(true)
    setErro('')
    Promise.all([
      api<Conta[]>('/contas', { headers }), api<Cartao[]>('/cartoes', { headers }),
      api<Lancamento[]>(rotaPaginada('entradas', paginas.entradas), { headers }),
      api<Lancamento[]>(rotaPaginada('gastos', paginas.gastos), { headers }),
      api<Recorrencia[]>('/recorrencias', { headers }),
    ]).then(([contas, cartoes, entradas, gastos, recorrencias]) => {
      if (!ativo) return
      setContas(contas); setCartoes(cartoes); setEntradas(entradas); setGastos(gastos)
      setRecorrencias(recorrencias)
    }).catch(falha => { if (ativo) mostrarErro(falha) })
      .finally(() => { if (ativo) setCarregando(false) })
    return () => { ativo = false }
  }, [token, atualizacao, paginas, mostrarErro])

  useEffect(() => {
    const controller = new AbortController()
    function carregarAvisos() {
      api<Aviso[]>('/avisos', {
        headers: { Authorization: 'Bearer ' + token }, signal: controller.signal,
      }).then(dados => { if (!controller.signal.aborted) setAvisos(dados) })
        .catch(erro => {
          if (!controller.signal.aborted && erro instanceof ErroApi && erro.status === 401) mostrarErro(erro)
        })
    }
    carregarAvisos()
    const timer = window.setInterval(carregarAvisos, 60_000)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [token, atualizacao, mostrarErro])

  function trocarAba(nova: Aba) {
    setAba(nova); setEdicao(null); setErro(''); setSucesso('')
  }

  async function salvar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    const formulario = evento.currentTarget
    const campos = new FormData(formulario)
    const texto = (campo: string) => String(campos.get(campo) ?? '').trim()
    const vinculos = { conta_id: Number(texto('conta_id')) || null, cartao_id: Number(texto('cartao_id')) || null }
    let corpo: object
    if (aba === 'contas') {
      corpo = { banco: texto('banco'), agencia: texto('agencia'), numero: texto('numero') }
    } else if (aba === 'cartoes') {
      corpo = { nome: texto('nome'), dia_fechamento: Number(texto('dia_fechamento')), conta_id: vinculos.conta_id }
    } else if (aba === 'recorrencias') {
      corpo = {
        descricao: texto('descricao'), valor: texto('valor'), categoria: texto('categoria'),
        primeiro_vencimento: texto('primeiro_vencimento'),
      }
    } else {
      corpo = { descricao: texto('descricao'), valor: texto('valor'), data: texto('data'), ...vinculos,
        ...(aba === 'gastos' ? { categoria: texto('categoria'), vencimento: texto('vencimento') || null } : {}) }
    }
    setSalvando(true); setErro(''); setSucesso('')
    try {
      await api(`/${aba}${edicao ? `/${edicao.id}` : ''}`, {
        method: edicao ? 'PUT' : 'POST', headers, body: JSON.stringify(corpo),
      })
      if (!edicao && (aba === 'entradas' || aba === 'gastos')) {
        setPaginas(atuais => ({ ...atuais, [aba]: 0 }))
      }
      formulario.reset(); setEdicao(null); setSucesso('Registro salvo.'); setAtualizacao(valor => valor + 1)
    } catch (falha) { mostrarErro(falha) }
    finally { setSalvando(false) }
  }

  async function excluir(tipo: 'entradas' | 'gastos', item: Lancamento) {
    const nome = tipo === 'gastos' ? 'o gasto' : 'a entrada'
    if (!window.confirm(`Excluir ${nome} “${item.descricao}”?`)) return
    setSalvando(true); setErro(''); setSucesso('')
    try {
      await api(`/${tipo}/${item.id}`, { method: 'DELETE', headers })
      if ({ entradas, gastos }[tipo].length === 1 && paginas[tipo] > 0) {
        setPaginas(atuais => ({ ...atuais, [tipo]: atuais[tipo] - 1 }))
      }
      setEdicao(null)
      setSucesso(tipo === 'gastos' ? 'Gasto excluído.' : 'Entrada excluída.')
      setAtualizacao(valor => valor + 1)
    } catch (falha) { mostrarErro(falha) }
    finally { setSalvando(false) }
  }

  const nomeConta = (id: number | null) => {
    const conta = contas.find(conta => conta.id === id)
    return conta ? `${conta.banco} · ${conta.agencia} / ${conta.numero}` : 'Sem conta'
  }
  const nomeCartao = (id: number | null) => cartoes.find(cartao => cartao.id === id)?.nome || 'Sem cartão'

  return <section className="financeiro" aria-label="Cadastros financeiros">
    <nav className="abas-financeiras" aria-label="Cadastros">
      {(Object.keys(titulos) as Aba[]).map(item => <button key={item} type="button"
        aria-pressed={aba === item} disabled={salvando} onClick={() => trocarAba(item)}>{titulos[item]}</button>)}
    </nav>
    {aba !== 'avisos' && Boolean(avisos?.length) && <p className="sucesso" role="status">
      Você tem {avisos?.length} {avisos?.length === 1 ? 'aviso ativo' : 'avisos ativos'}.
      {' '}<button type="button" className="botao-sair" onClick={() => trocarAba('avisos')}>Ver avisos</button>
    </p>}
    <h2>{titulos[aba]}</h2>
    {erro && <p className="erro" role="alert">{erro}</p>}
    {sucesso && <p className="sucesso" role="status">{sucesso}</p>}
    {aba === 'importacao' ? <Importacao headers={headers} aoFalhar={mostrarErro}
      aoImportar={() => { setErro(''); setAtualizacao(valor => valor + 1) }} />
      : aba === 'resumo' ? <Resumo token={token} versao={atualizacao} aoFalhar={mostrarErro} />
        : aba === 'agenda' ? <Agenda token={token} aoFalhar={mostrarErro} />
          : aba === 'avisos' ? <Avisos token={token} aoFalhar={mostrarErro} avisos={avisos} />
            : carregando ? <p role="status">Carregando cadastros…</p> : <>
      {erro && <button type="button" onClick={() => setAtualizacao(valor => valor + 1)}>Atualizar cadastros</button>}
      <form className="cartao" key={`${aba}-${edicao?.id ?? 'novo'}`} onSubmit={salvar}>
        <h3>{edicao ? (aba === 'gastos' ? 'Editar gasto' : 'Editar entrada') : 'Novo cadastro'}</h3>
        <fieldset disabled={salvando}>
          {aba === 'contas' ? <>
            <label htmlFor="banco">Banco</label><input id="banco" name="banco" required maxLength={100} />
            <label htmlFor="agencia">Agência</label><input id="agencia" name="agencia" required maxLength={30} />
            <label htmlFor="numero">Número da conta</label><input id="numero" name="numero" required maxLength={30} />
          </> : aba === 'cartoes' ? <>
            <label htmlFor="nome-cartao">Nome do cartão</label><input id="nome-cartao" name="nome" required maxLength={100} />
            <label htmlFor="fechamento">Dia de fechamento</label><input id="fechamento" name="dia_fechamento" type="number" min="1" max="31" step="1" required />
            <small>Dia informativo para organizar os registros.</small>
          </> : <>
            <label htmlFor="descricao">Descrição</label><input id="descricao" name="descricao" required maxLength={200} defaultValue={edicao?.descricao} />
            <label htmlFor="valor">Valor (R$)</label><input id="valor" name="valor" type="number" min="0.01" max="999999999999.99" step="0.01" required defaultValue={edicao?.valor} />
            {aba === 'recorrencias' ? <>
              <label htmlFor="primeiro-vencimento">Primeiro vencimento</label>
              <input id="primeiro-vencimento" name="primeiro_vencimento" type="date" required />
            </> : <>
              <label htmlFor="data">Data do lançamento</label>
              <input id="data" name="data" type="date" required defaultValue={edicao?.data} />
            </>}
            {(aba === 'gastos' || aba === 'recorrencias') && <>
              <label htmlFor="categoria">Categoria</label>
              <input id="categoria" name="categoria" required maxLength={100} defaultValue={edicao?.categoria} placeholder="Ex.: Alimentação" />
            </>}
            {aba === 'gastos' && <>
              <label htmlFor="vencimento">Vencimento (opcional)</label>
              <input id="vencimento" name="vencimento" type="date" defaultValue={edicao?.vencimento ?? ''} />
            </>}
          </>}
          {aba !== 'contas' && aba !== 'recorrencias' && <>
            <label htmlFor="conta">Conta bancária (opcional)</label>
            <select id="conta" name="conta_id" defaultValue={edicao?.conta_id ?? ''}>
              <option value="">Sem conta</option>{contas.map(conta => <option key={conta.id} value={conta.id}>{nomeConta(conta.id)}</option>)}
            </select>
          </>}
          {(aba === 'entradas' || aba === 'gastos') && <>
            <label htmlFor="cartao">Cartão (opcional)</label>
            <select id="cartao" name="cartao_id" defaultValue={edicao?.cartao_id ?? ''}>
              <option value="">Sem cartão</option>{cartoes.map(cartao => <option key={cartao.id} value={cartao.id}>{cartao.nome}</option>)}
            </select>
          </>}
          <button className="principal" type="submit">{salvando ? 'Salvando…' : edicao ? 'Salvar alterações' : 'Salvar cadastro'}</button>
          {edicao && <button type="button" className="botao-sair" onClick={() => setEdicao(null)}>Cancelar edição</button>}
        </fieldset>
      </form>
      <ul className="lista-financeira">
        {aba === 'contas' ? contas.map(conta => <li key={conta.id}><strong>{conta.banco}</strong><p>Agência {conta.agencia} · Conta {conta.numero}</p></li>)
          : aba === 'cartoes' ? cartoes.map(cartao => <li key={cartao.id}><strong>{cartao.nome}</strong><p>Fechamento: dia {cartao.dia_fechamento}</p><p>{nomeConta(cartao.conta_id)}</p></li>)
            : aba === 'recorrencias' ? recorrencias.map(item => <li key={item.id}>
              <strong>{item.descricao} · {dinheiro(item.valor)}</strong>
              <p>{item.categoria} · Primeiro vencimento em {dataFormatada(item.primeiro_vencimento)}</p>
            </li>)
              : (aba === 'entradas' ? entradas : gastos).slice(0, POR_PAGINA).map(item => <li key={item.id}>
              <strong>{item.descricao} · {dinheiro(item.valor)}</strong><p>Data: {dataFormatada(item.data)}</p>
              {aba === 'gastos' && <p>{item.categoria} · {item.vencimento ? `Vence em ${dataFormatada(item.vencimento)}` : 'Sem vencimento'}</p>}
              {item.origem === 'recorrente' && <p>Despesa recorrente</p>}
              {item.origem === 'importado' && <p>Gasto importado</p>}
              <p>{nomeConta(item.conta_id)} · {nomeCartao(item.cartao_id)}</p>
              {(aba === 'entradas' || aba === 'gastos') && <div className="acoes-gasto">
                <button type="button" disabled={salvando} onClick={() => { setEdicao(item); setErro(''); setSucesso('') }}>Editar</button>
                <button type="button" disabled={salvando} onClick={() => excluir(aba, item)}>Excluir</button>
              </div>}
            </li>)}
      </ul>
      {{ contas, cartoes, entradas, gastos, recorrencias }[aba].length === 0 && <p>Nenhum registro cadastrado.</p>}
      {(aba === 'entradas' || aba === 'gastos') && (paginas[aba] > 0 || { entradas, gastos }[aba].length > POR_PAGINA) &&
        <nav className="acoes-gasto" aria-label="Páginas dos lançamentos">
          <button type="button" disabled={salvando || paginas[aba] === 0}
            onClick={() => setPaginas(atuais => ({ ...atuais, [aba]: atuais[aba] - 1 }))}>Anterior</button>
          <span>Página {paginas[aba] + 1}</span>
          <button type="button" disabled={salvando || { entradas, gastos }[aba].length <= POR_PAGINA}
            onClick={() => setPaginas(atuais => ({ ...atuais, [aba]: atuais[aba] + 1 }))}>Próxima</button>
        </nav>}
    </>}
  </section>
}
