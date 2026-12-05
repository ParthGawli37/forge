// A tiny OpenAI-compatible model server for the end-to-end journey: no key, no network.
// It lists one model and answers every chat completion with a fixed, recognisable reply.
import { createServer } from 'node:http'

const PORT = Number(process.env.FAKE_MODEL_PORT ?? 4599)

createServer((req, res) => {
  const send = (status, body) => {
    res.writeHead(status, { 'content-type': 'application/json' })
    res.end(JSON.stringify(body))
  }
  if (req.method === 'GET' && req.url === '/health') return send(200, { ok: true })
  if (req.method === 'GET' && req.url === '/v1/models') return send(200, { data: [{ id: 'fake-qa-model' }] })
  if (req.method === 'POST' && req.url === '/v1/chat/completions') {
    let raw = ''
    req.on('data', (chunk) => (raw += chunk))
    req.on('end', () => {
      const body = JSON.parse(raw || '{}')
      const last = body.messages?.at(-1)?.content ?? ''
      send(200, {
        model: body.model,
        choices: [{ message: { role: 'assistant', content: `Fake model reply to: ${last}` }, finish_reason: 'stop' }],
        usage: { prompt_tokens: 10, completion_tokens: 5 },
      })
    })
    return
  }
  send(404, { error: { message: 'not found' } })
}).listen(PORT, '127.0.0.1')
