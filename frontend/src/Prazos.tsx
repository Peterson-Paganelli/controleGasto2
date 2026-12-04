import { useEffect, useState, type FormEvent } from 'react'
import { api } from './api'
import { dataFormatada, dinheiro, mesAtual } from './formatacao'

export type Aviso = { id: number; descricao: string; vencimento: string; valor: string }
type Pendente = Omit<Aviso, 'id'> & {
  id: number | null
  recorrencia_id: number | null
  categoria: string
}
type Props = { token: string; aoFalhar: (erro: unknown) => void }
type Preferencia = { antecedencia_dias: number }

export function Agenda({ token, versao, aoFalhar }: Props & { versao: number }) {
  const [mes, setMes] = useState(mesAtual)
  const [agenda, setAgenda] = useState<Pendente[] | null>(null)
  const [carregando, setCarregando] = useState(true)
  const [tentativa, setTentativa] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setAgenda(null)
    setCarregando(Boolean(mes))
    if (!mes) return
    api<Pendente[]>('/agenda?' + new URLSearchParams({ mes }), {
      headers: { Authorization: 'Bearer ' + token }, signal: controller.signal,
    }).then(dados => { if (!controller.signal.aborted) setAgenda(dados) })
      .catch(erro => { if (!controller.signal.aborted) aoFalhar(erro) })
      .finally(() => { if (!controller.signal.aborted) setCarregando(false) })
    return () => controller.abort()
  }, [mes, token, versao, aoFalhar, tentativa])

  return <>
    <div className="filtro-periodo">
      <label htmlFor="mes-agenda">Mês de vencimento</label>
      <input id="mes-agenda" type="month" min="1000-01" max="9998-12" value={mes} onChange={evento => setMes(evento.target.value)} />
    </div>
    {carregando && <p role="status">Carregando agenda…</p>}
    {!carregando && mes && !agenda && <button type="button" className="acao-secundaria"
      onClick={() => setTentativa(v => v + 1)}>Tentar novamente</button>}
    {agenda?.length === 0 && <p className="cartao estado-vazio">Nenhum vencimento no mês selecionado.</p>}
    {Boolean(agenda?.length) && <ul className="lista-financeira">
      {agenda?.map(item => <li key={item.id ?? ('previsto-' + item.recorrencia_id)}>
        <strong>{dataFormatada(item.vencimento)} · {item.descricao}</strong>
        <p>{item.categoria} · {dinheiro(item.valor)}{item.recorrencia_id ? ' · Recorrente' : ''}</p>
      </li>)}
    </ul>}
  </>
}

export function Avisos({ token, aoFalhar, avisos }: Props & { avisos: Aviso[] | null }) {
  const [antecedencia, setAntecedencia] = useState<number | null>(null)
  const [salvando, setSalvando] = useState(false)
  const [salvo, setSalvo] = useState(false)
  const [tentativa, setTentativa] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    api<Preferencia>('/preferencias/avisos', {
      headers: { Authorization: 'Bearer ' + token }, signal: controller.signal,
    }).then(dados => { if (!controller.signal.aborted) setAntecedencia(dados.antecedencia_dias) })
      .catch(erro => { if (!controller.signal.aborted) aoFalhar(erro) })
    return () => controller.abort()
  }, [token, aoFalhar, tentativa])

  async function salvar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    const dias = Number(new FormData(evento.currentTarget).get('dias'))
    setSalvando(true)
    setSalvo(false)
    try {
      const dados = await api<Preferencia>('/preferencias/avisos', {
        method: 'PUT', headers: { Authorization: 'Bearer ' + token },
        body: JSON.stringify({ antecedencia_dias: dias }),
      })
      setAntecedencia(dados.antecedencia_dias)
      setSalvo(true)
    } catch (erro) {
      aoFalhar(erro)
    } finally {
      setSalvando(false)
    }
  }

  return <>
    {antecedencia === null
      ? <button type="button" className="acao-secundaria" onClick={() => setTentativa(v => v + 1)}>Carregar preferência</button>
      : <form className="cartao" onSubmit={salvar} key={antecedencia}>
        <label htmlFor="dias-aviso">Antecedência dos avisos (dias)</label>
        <input id="dias-aviso" name="dias" type="number" min="3" step="1" defaultValue={antecedencia} disabled={salvando}
          aria-describedby="dica-antecedencia" required onChange={() => setSalvo(false)} />
        <small id="dica-antecedencia">Use um número inteiro de pelo menos 3 dias.</small>
        <button type="submit" className="principal" disabled={salvando}>Salvar preferência</button>
        {salvo && <p className="sucesso" role="status">Preferência salva.</p>}
      </form>}
    {avisos?.length === 0 && <p className="estado-vazio">Nenhum aviso de vencimento.</p>}
    {Boolean(avisos?.length) && <ul className="lista-financeira" aria-label="Avisos ativos">
      {avisos?.map(item => <li key={item.id}>
        <strong>{item.descricao} · {dinheiro(item.valor)}</strong>
        <p>Vence em {dataFormatada(item.vencimento)}</p>
      </li>)}
    </ul>}
  </>
}
