import { useState, type FormEvent } from 'react'
import { api } from './api'

type Resultado = { importados: number; duplicados: number; ignorados: number }
type Props = {
  headers: { Authorization: string }
  aoImportar: () => void
  aoFalhar: (erro: unknown) => void
}

export default function Importacao({ headers, aoImportar, aoFalhar }: Props) {
  const [enviando, setEnviando] = useState(false)
  const [resultado, setResultado] = useState<Resultado | null>(null)

  async function importar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    const form = evento.currentTarget
    const arquivo = new FormData(form).get('arquivo')
    if (!(arquivo instanceof File) || !arquivo.name || !/\.(csv|ofx)$/i.test(arquivo.name)) {
      aoFalhar(new Error('Selecione um arquivo CSV ou OFX.'))
      return
    }
    if (arquivo.size > 5 * 1024 * 1024) {
      aoFalhar(new Error('O arquivo deve ter no máximo 5 MB.'))
      return
    }

    setEnviando(true)
    setResultado(null)
    try {
      const resposta = await api<Resultado>('/gastos/importar?' + new URLSearchParams({ arquivo: arquivo.name }), {
        method: 'POST', headers: { ...headers, 'Content-Type': 'application/octet-stream' }, body: arquivo,
      })
      setResultado(resposta)
      form.reset()
      aoImportar()
    } catch (erro) {
      aoFalhar(erro)
    } finally {
      setEnviando(false)
    }
  }

  return <form className="cartao" onSubmit={importar}>
    <label htmlFor="arquivo-gastos">Arquivo CSV ou OFX</label>
    <input id="arquivo-gastos" name="arquivo" type="file" accept=".csv,.ofx" required disabled={enviando}
      aria-describedby="dica-importacao" />
    <small id="dica-importacao">Até 5 MB. O CSV deve incluir as colunas data, descrição e valor.</small>
    <button className="principal" type="submit" disabled={enviando}>{enviando ? 'Importando…' : 'Importar gastos'}</button>
    {resultado && <p className="sucesso" role="status">
      Importados {resultado.importados}. Duplicados {resultado.duplicados}. Ignorados {resultado.ignorados}.
    </p>}
  </form>
}
