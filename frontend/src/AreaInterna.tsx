import { useCallback, useEffect, useState } from 'react'
import { Link, Navigate, NavLink, Route, Routes, useLocation } from 'react-router'
import { api, ErroApi, type Usuario } from './api'
import Financeiro, { type Aba } from './Financeiro'
import type { Aviso } from './Prazos'

type Props = { token: string; aoEncerrar: (mensagem: string) => void }

const menu: { aba: Aba; titulo: string }[] = [
  { aba: 'resumo', titulo: 'Visão geral' },
  { aba: 'entradas', titulo: 'Entradas' },
  { aba: 'gastos', titulo: 'Gastos' },
  { aba: 'contas', titulo: 'Contas bancárias' },
  { aba: 'cartoes', titulo: 'Cartões' },
  { aba: 'recorrencias', titulo: 'Despesas recorrentes' },
  { aba: 'importacao', titulo: 'Importação' },
  { aba: 'agenda', titulo: 'Agenda' },
  { aba: 'avisos', titulo: 'Avisos de vencimento' },
]

export default function AreaInterna({ token, aoEncerrar }: Props) {
  const { pathname } = useLocation()
  const [usuario, setUsuario] = useState<Usuario | null>(null)
  const [erro, setErro] = useState('')
  const [saindo, setSaindo] = useState(false)
  const [tentativa, setTentativa] = useState(0)
  const [avisos, setAvisos] = useState<Aviso[] | null>(null)
  const [versao, setVersao] = useState(0)
  const totalAvisos = avisos?.length ?? 0
  const atualizarPainel = useCallback(() => setVersao(valor => valor + 1), [])

  useEffect(() => {
    window.scrollTo(0, 0)
  }, [pathname])

  useEffect(() => {
    let ativo = true
    setUsuario(null)
    setErro('')
    api<Usuario>('/me', { headers: { Authorization: `Bearer ${token}` } })
      .then((dados) => { if (ativo) setUsuario(dados) })
      .catch((falha) => {
        if (!ativo) return
        if (falha instanceof ErroApi && falha.status === 401) {
          aoEncerrar('Sua sessão expirou. Entre novamente.')
        } else {
          setErro(falha instanceof Error ? falha.message : 'Não foi possível carregar sua conta.')
        }
      })
    return () => { ativo = false }
  }, [token, aoEncerrar, tentativa])

  useEffect(() => {
    if (!usuario) return
    const controller = new AbortController()
    function carregarAvisos() {
      api<Aviso[]>('/avisos', {
        headers: { Authorization: `Bearer ${token}` }, signal: controller.signal,
      }).then(dados => { if (!controller.signal.aborted) setAvisos(dados) })
        .catch(falha => {
          if (!controller.signal.aborted && falha instanceof ErroApi && falha.status === 401) {
            aoEncerrar('Sua sessão expirou. Entre novamente.')
          }
        })
    }
    carregarAvisos()
    const timer = window.setInterval(carregarAvisos, 60_000)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [token, usuario, versao, aoEncerrar])

  async function sair() {
    setSaindo(true)
    setErro('')
    try {
      await api<void>('/logout', { method: 'POST', headers: { Authorization: `Bearer ${token}` } })
      aoEncerrar('Você saiu da conta.')
    } catch (falha) {
      if (falha instanceof ErroApi && falha.status === 401) {
        aoEncerrar('Sua sessão expirou. Entre novamente.')
      } else {
        setErro(falha instanceof Error ? falha.message : 'Não foi possível sair. Tente novamente.')
      }
    } finally {
      setSaindo(false)
    }
  }

  return (
    <div className="area-interna">
      <header className="cabecalho-painel">
        <div className="largura-painel barra-interna">
          <Link to="/app" className="marca-painel">
            <span className="simbolo-painel" aria-hidden="true"><span /><span /><span /></span>
            Controle de Gasto Pessoal
          </Link>
          {usuario && <div className="sessao-painel">
            <span className="email-usuario">{usuario.email}</span>
            <button className="botao-sair" type="button" onClick={sair} disabled={saindo}>
              {saindo ? 'Saindo…' : 'Sair da conta'}
            </button>
          </div>}
        </div>
        {usuario && <div className="faixa-menu">
          <nav className="largura-painel menu-interno" aria-label="Menu principal">
            {menu.map(({ aba, titulo }) => {
              const exibirContagem = aba === 'avisos' && totalAvisos > 0
              return <NavLink key={aba} to={aba === 'resumo' ? '/app' : `/app/${aba}`} end
                aria-label={exibirContagem ? `${titulo} (${totalAvisos} ativos)` : undefined}>
                {titulo}
                {exibirContagem && <span className="contagem-avisos" aria-hidden="true">{totalAvisos}</span>}
              </NavLink>
            })}
          </nav>
        </div>}
      </header>
      <main className="largura-painel conteudo-interno">
        {erro && <p className="erro" role="alert">{erro}</p>}
        {!usuario ? (
          erro ? <button type="button" className="principal" onClick={() => setTentativa(valor => valor + 1)}>Tentar novamente</button>
            : <p role="status">Verificando sua sessão…</p>
        ) : (
          <Routes>
            {menu.map(({ aba, titulo }) => <Route key={aba}
              {...(aba === 'resumo' ? { index: true } : { path: aba })}
              element={<Financeiro key={aba} aba={aba} titulo={titulo} nome={usuario.nome}
                token={token} avisos={avisos} versao={versao} aoAlterar={atualizarPainel} aoEncerrar={aoEncerrar} />} />)}
            <Route path="*" element={<Navigate to="/app" replace />} />
          </Routes>
        )}
      </main>
    </div>
  )
}
