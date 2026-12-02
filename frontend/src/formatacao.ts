export const dinheiro = (valor: string) =>
  Number(valor).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' })

export const dataFormatada = (valor: string) => valor.split('-').reverse().join('/')

export const mesAtual = () => new Intl.DateTimeFormat('sv-SE', {
  year: 'numeric', month: '2-digit', timeZone: 'America/Sao_Paulo',
}).format(new Date())
