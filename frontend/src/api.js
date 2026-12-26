// Every call to the backend goes through this file.

export const getToken = () => localStorage.getItem('token')
export const setToken = (token) => localStorage.setItem('token', token)
export const clearToken = () => localStorage.removeItem('token')

async function request(path, method, body, signal) {
  const headers = { 'Content-Type': 'application/json' }
  if (getToken()) headers.Authorization = `Bearer ${getToken()}`
  const response = await fetch(`/api${path}`, { method, headers, signal, body: body && JSON.stringify(body) })
  if (!response.ok) throw await readError(response)
  return response
}

async function readError(response) {
  const data = await response.json().catch(() => ({}))
  // Our own rules send `message`. FastAPI's form checks send a list called `detail`.
  const field = data.detail?.[0]
  const text = data.message || (field && `${field.loc.at(-1)}: ${field.msg}`) || 'Something went wrong.'
  const error = new Error(text)
  error.status = response.status
  return error
}

export async function api(path, method = 'GET', body) {
  return (await request(path, method, body)).json()
}

// For replies that arrive bit by bit. onEvent runs for each event as it arrives.
export async function stream(path, method, body, onEvent, signal) {
  const response = await request(path, method, body, signal)
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let waiting = '' // a network chunk can end in the middle of an event
  let finished = false
  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    const parts = (waiting + value).split('\n\n')
    waiting = parts.pop()
    for (const part of parts) {
      const event = JSON.parse(part.slice('data: '.length))
      if (event.type === 'done') finished = true
      else onEvent(event)
    }
  }
  if (!finished) throw new Error('The connection dropped. Check your cart and orders before trying again.')
}
