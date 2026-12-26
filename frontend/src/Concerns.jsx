import { useEffect, useState } from 'react'
import { api } from './api'
import { emailLink } from './email'
import { when } from './OrderHistory'

const TOPICS = ['Late', 'Cold food', 'Wrong item', 'Missing item', 'Allergy or diet problem', 'Something else']

export default function Concerns({ orderId }) {
  const [orders, setOrders] = useState(null)
  const [reported, setReported] = useState(null) // { support_email, concerns }
  const [notice, setNotice] = useState({}) // { saved: true } or { problem: '…' }

  useEffect(() => {
    Promise.all([api('/orders'), api('/concerns')]).then(([orders, reported]) => {
      setOrders(orders)
      setReported(reported)
    }, (error) => setNotice({ problem: error.message }))
  }, [])

  async function submit(event) {
    event.preventDefault()
    const form = event.target
    const { order, topic, message } = Object.fromEntries(new FormData(form))
    try {
      setReported(await api(`/orders/${order}/concerns`, 'POST', { topic, message }))
      setNotice({ saved: true })
      form.reset()
    } catch (error) {
      setNotice({ problem: error.message })
    }
  }

  const problem = notice.problem && <p className="problem" role="alert">{notice.problem}</p>
  if (!orders) return problem || <p className="quiet">Loading…</p>
  if (orders.length === 0) return <p className="quiet">You can report a concern here once you have placed an order.</p>

  return (
    <>
      <p className="quiet">Tell us what went wrong. We keep it with your order{reported.support_email && ', and you can email it too'}.</p>
      <form className="card" onSubmit={submit}>
        <label>Which order?
          <select name="order" defaultValue={orderId || orders[0].order_id}>
            {orders.map((order) => (
              <option key={order.order_id} value={order.order_id}>{order.restaurant_name}, ₹{order.total}, {when(order.placed_at)}</option>
            ))}
          </select>
        </label>
        <label>What went wrong?
          <select name="topic">{TOPICS.map((topic) => <option key={topic}>{topic}</option>)}</select>
        </label>
        <label>Tell us more<textarea name="message" required maxLength={1000} rows="4" /></label>
        <button className="btn">Save concern</button>
        <p role="status">{notice.saved && 'Saved with your order. You can see it below.'}</p>
        {problem}
      </form>

      {reported.concerns.map((concern) => (
        <article key={concern.order_id + concern.created_at} className="card">
          <h2>{concern.topic}</h2>
          <p>{concern.restaurant_name} · {concern.order_id} · {when(concern.created_at)}</p>
          <p className="words">{concern.message}</p>
          {reported.support_email && <a className="btn" href={emailLink(reported.support_email, concern)}>Email about {concern.restaurant_name}</a>}
        </article>
      ))}
    </>
  )
}
