import { useEffect, useState } from 'react'
import { api } from './api'
import { dinheiro, mesAtual } from './formatacao'

type Mes = { mes: string; entradas: string; gastos: string }
type Dados = Mes & { saldo: string; categorias: { categoria: string; total: string }[]; historico: Mes[] }
type Props = { token: string; versao: number; aoFalhar: (erro: unknown) => void }

export default function Resumo({ token, versao, aoFalhar }: Props) {
  const [mes, setMes] = useState(mesAtual)
  const [dados, setDados] = useState<Dados | null>(null)
  const [carregando, setCarregando] = useState(true)
  const [tentativa, setTentativa] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setDados(null)
    if (!mes) {
      setCarregando(false)
      return
    }
    setCarregando(true)
    api<Dados>('/resumo?' + new URLSearchParams({ mes }), {
      headers: { Authorization: 'Bearer ' + token }, signal: controller.signal,
    }).then(resposta => { if (!controller.signal.aborted) setDados(resposta) })
      .catch(erro => { if (!controller.signal.aborted) aoFalhar(erro) })
      .finally(() => { if (!controller.signal.aborted) setCarregando(false) })
    return () => controller.abort()
  }, [mes, token, versao, tentativa, aoFalhar])

  const maxCategoria = Math.max(1, Number(dados?.categorias[0]?.total ?? 0))
  const maxHistorico = Math.max(1, ...(dados?.historico.flatMap(item => [Number(item.entradas), Number(item.gastos)]) ?? []))

  return <>
    <label htmlFor="mes-resumo">Mês de referência</label>
    <input id="mes-resumo" type="month" min="1000-01" max="9998-12" value={mes} onChange={evento => setMes(evento.target.value)} />
    {carregando && <p role="status">Carregando resumo…</p>}
    {!carregando && mes && !dados && <button type="button" onClick={() => setTentativa(valor => valor + 1)}>Tentar novamente</button>}
    {dados?.mes === mes && <>
      <dl className="totais-resumo cartao">
        <div><dt>Entradas</dt><dd>{dinheiro(dados.entradas)}</dd></div>
        <div><dt>Gastos</dt><dd>{dinheiro(dados.gastos)}</dd></div>
        <div><dt>Saldo líquido</dt><dd>{dinheiro(dados.saldo)}</dd></div>
      </dl>
      <section className="cartao grafico-financeiro" aria-labelledby="grafico-categorias">
        <h3 id="grafico-categorias">Gastos por categoria</h3>
        {dados.categorias.length ? <ul>{dados.categorias.map(item => <li key={item.categoria}>
          <div><span>{item.categoria}</span><strong>{dinheiro(item.total)}</strong></div>
          <meter aria-hidden="true" value={Number(item.total)} max={maxCategoria} />
        </li>)}</ul> : <p>Nenhum gasto no mês selecionado.</p>}
      </section>
      <section className="cartao grafico-financeiro" aria-labelledby="grafico-mensal">
        <h3 id="grafico-mensal">Entradas e gastos nos últimos 12 meses</h3>
        {maxHistorico === 1 && dados.historico.every(item => Number(item.entradas) === 0 && Number(item.gastos) === 0)
          ? <p>Nenhum lançamento no período.</p>
          : <ul>{dados.historico.map(item => <li className="mes-grafico" key={item.mes}>
            <strong>{item.mes.split('-').reverse().join('/')}</strong>
            <div><span>Entradas</span><span>{dinheiro(item.entradas)}</span></div>
            <meter aria-hidden="true" value={Number(item.entradas)} max={maxHistorico} />
            <div><span>Gastos</span><span>{dinheiro(item.gastos)}</span></div>
            <meter className="barra-gastos" aria-hidden="true" value={Number(item.gastos)} max={maxHistorico} />
          </li>)}</ul>}
      </section>
    </>}
  </>
}
