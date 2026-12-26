import { useEffect, useState } from 'react'
import { api, stream } from './api'
import { describeResult } from './steps'

// The conversation, kept for this browser tab so a page refresh doesn't lose it.
export function useChat(refreshCart) {
  const [messages, setMessages] = useState(() => JSON.parse(sessionStorage.getItem('chat') || '[]'))
  const [busy, setBusy] = useState(false)

  useEffect(() => { sessionStorage.setItem('chat', JSON.stringify(messages)) }, [messages])

  // Genie's reply is always the last message, and it grows as events arrive.
  function updateReply(change) {
    setMessages((list) => [...list.slice(0, -1), { ...list.at(-1), ...change(list.at(-1)) }])
  }

  function handleEvent(event) {
    if (event.type === 'tool_call') {
      updateReply((reply) => ({ steps: [...reply.steps, { name: event.name, args: event.arguments }] }))
    } else if (event.type === 'tool_result') {
      updateReply((reply) => ({
        steps: [...reply.steps.slice(0, -1), { ...reply.steps.at(-1), ...describeResult(event) }],
      }))
      refreshCart()
    } else if (event.type === 'error') {
      updateReply(() => ({ error: event.message }))
    } else if (event.type === 'undo') { // a model broke off halfway, and another one starts over
      updateReply((reply) => ({ text: reply.text.slice(0, -event.text.length) }))
    } else if (event.type === 'options') {
      updateReply(() => ({ options: event }))
    } else if (event.type === 'contact') {
      updateReply(() => ({ contact: event }))
    } else if (event.type === 'order') {
      updateReply(() => ({ orderId: event.order_id }))
    } else if (event.type === 'confirm') {
      updateReply(() => ({ question: event.text, dishes: event.dishes }))
    } else {
      updateReply((reply) => ({ text: reply.text + event.text }))
    }
  }

  // dishId is set when the user taps Choose, so exactly that dish is added.
  async function send(text, dishId) {
    if (busy) return
    setBusy(true)
    setMessages((list) => [...list, { role: 'user', text }, { role: 'genie', text: '', steps: [] }])
    try {
      await stream('/chat', 'POST', { message: text, dish_id: dishId }, handleEvent)
    } catch (error) {
      handleEvent({ type: 'error', message: error.message })
    }
    setBusy(false)
    refreshCart()
  }

  async function startAgain() {
    await api('/chat', 'DELETE')
    setMessages([])
  }

  return { messages, busy, send, startAgain }
}
