import { readFile, writeFile } from 'node:fs/promises'

// Display metadata only. Do not change judge inputs or evaluation identities.
const index = JSON.parse(await readFile(new URL('../../../../lab/data/problem_index.json', import.meta.url), 'utf8'))
const urls = JSON.parse(await readFile(new URL('../../../../../MCIBench-test/metadata/question_urls.json', import.meta.url), 'utf8'))
const titles = Object.fromEntries(index.map(problem => {
  const slug = urls[problem.qid]?.replace(/\/$/, '').split('/').pop()
  const en = slug ? slug.replaceAll('-', ' ').replace(/\b\w/g, letter => letter.toUpperCase())
    .replace(/\b(Ii|Iii|Iv|Vi|Vii|Viii|Ix)\b/g, numeral => numeral.toUpperCase()) : `Problem ${problem.qid}`
  return [problem.qid, { en, zh: problem.title }]
}))
await writeFile(new URL('../src/problem-titles.json', import.meta.url), JSON.stringify(titles, null, 2) + '\n')
console.log(`Updated ${index.length} bilingual display titles from local catalog and URL slugs`)
