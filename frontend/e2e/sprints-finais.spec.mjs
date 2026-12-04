import { expect, test } from '@playwright/test'

test('recorrência, importação, saldo, agenda e preferência de avisos', async ({ page }, testInfo) => {
  const numero = (Date.now() + (testInfo.project.name === 'desktop' ? 1 : 0)).toString().slice(-11)
  const email = 'sprints' + numero + '@e2e.example.com'
  const senha = 'Senha-de-teste-123'
  const cadastro = await page.request.post('/api/cadastro', { data: {
    nome: 'Pessoa Sprints', cpf: numero, telefone: numero, email, senha,
  } })
  expect(cadastro.status()).toBe(201)
  await page.goto('/login')
  await page.getByLabel('E-mail').fill(email)
  await page.getByLabel('Senha', { exact: true }).fill(senha)
  await page.getByRole('button', { name: 'Entrar na conta' }).click()
  const area = page.getByRole('main')
  const menu = page.getByRole('navigation', { name: 'Menu principal' })
  const abrir = nome => menu.getByRole('link', { name: nome, exact: true }).click()

  await abrir('Despesas recorrentes')
  await area.getByLabel('Descrição', { exact: true }).fill('Aluguel')
  await area.getByLabel('Valor (R$)').fill('100.00')
  await area.getByLabel('Primeiro vencimento').fill('2096-01-31')
  await area.getByLabel('Categoria').fill('Moradia')
  await area.getByRole('button', { name: 'Salvar cadastro' }).click()
  await expect(area.getByText('Primeiro vencimento em 31/01/2096')).toBeVisible()

  await abrir('Importação')
  await area.getByLabel('Arquivo CSV ou OFX').setInputFiles({
    name: 'gastos.csv', mimeType: 'text/csv',
    buffer: Buffer.from('data,descricao,valor\n2096-01-20,Teste de importacao,20.25\n'),
  })
  await area.getByRole('button', { name: 'Importar gastos' }).click()
  await expect(area.getByText('Importados 1. Duplicados 0. Ignorados 0.')).toBeVisible()

  await abrir('Visão geral')
  await area.getByLabel('Mês de referência').fill('2096-01')
  await expect(area.getByText('Saldo líquido')).toBeVisible()
  await expect(area.getByText(/-R\$\s*120,25/)).toBeVisible()
  await expect(area.getByRole('region', { name: 'Gastos por categoria' }).getByText('Moradia')).toBeVisible()
  await expect(area.getByRole('region', { name: /últimos 12 meses/ })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize().width)
  await page.screenshot({ path: testInfo.outputPath('resumo.png'), fullPage: true })

  await abrir('Agenda')
  await area.getByLabel('Mês de vencimento').fill('2096-02')
  await expect(area.getByText('29/02/2096 · Aluguel')).toBeVisible()

  await abrir('Avisos de vencimento')
  const dias = area.getByLabel('Antecedência dos avisos (dias)')
  await expect(dias).toHaveValue('3')
  await dias.fill('2')
  await area.getByRole('button', { name: 'Salvar preferência' }).click()
  expect(await dias.evaluate(input => input.validity.rangeUnderflow)).toBe(true)
  await dias.fill('7')
  await area.getByRole('button', { name: 'Salvar preferência' }).click()
  await expect(area.getByText('Preferência salva.')).toBeVisible()
  await abrir('Agenda')
  await abrir('Avisos de vencimento')
  await expect(dias).toHaveValue('7')
})
